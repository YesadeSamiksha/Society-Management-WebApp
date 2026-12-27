from typing import Literal
from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, Response

from app.core.rbac import AuthContext
from app.core.security import assert_resident_flat_access, require_permission
from app.db.client import get_db
from app.db.decimal_utils import round_currency, to_decimal
from app.db.tenant import tenant_query
from app.schemas.payment import PaymentCreateRequest, PaymentReversalRequest
from app.services.payment_service import (
    IdempotencyConflictError,
    record_payment,
    render_and_store_receipt_document,
    reverse_payment,
)

router = APIRouter(prefix="/payments", tags=["payments"])


@router.get("")
async def list_payments(
    search: str | None = None,
    payment_mode: str | None = None,
    entry_type: str | None = None,
    auth: AuthContext = Depends(require_permission("payments:read")),
):
    db = get_db()
    query: dict = tenant_query(auth.society_id)
    if auth.is_resident:
        query["flat_id"] = {"$in": list(auth.flat_ids)}
    if payment_mode:
        query["payment_mode"] = payment_mode
    if entry_type:
        query["entry_type"] = entry_type

    docs = await db.payments.find(query).sort("effective_payment_date", -1).to_list(length=1000)
    flats_by_id = {f["_id"]: f for f in await db.flats.find(tenant_query(auth.society_id)).to_list(length=500)}
    bills_by_id = {b["_id"]: b for b in await db.bills.find(tenant_query(auth.society_id)).to_list(length=2000)}
    residents_by_id = {r["_id"]: r for r in await db.residents.find(tenant_query(auth.society_id)).to_list(length=1000)}

    reversed_ids = {
        d["reverses_payment_id"]
        for d in await db.payments.find(tenant_query(auth.society_id, {"entry_type": "reversal"})).to_list(length=1000)
        if d.get("reverses_payment_id")
    }

    q = search.strip().lower() if search and search.strip() else None
    results = []
    for d in docs:
        flat = flats_by_id.get(d["flat_id"], {})
        bill = bills_by_id.get(d["bill_id"], {})
        res = residents_by_id.get(bill.get("resident_id"), {}) if bill.get("resident_id") else {}
        flat_num = flat.get("flat_number", "")
        res_name = res.get("full_name", "")
        bill_num = bill.get("bill_number", "")

        if q and (
            q not in d["receipt_number"].lower()
            and q not in flat_num.lower()
            and q not in res_name.lower()
            and q not in bill_num.lower()
            and q not in (d.get("reference_number") or "").lower()
        ):
            continue

        is_rev = d["_id"] in reversed_ids
        alloc_status = d.get(
            "allocation_status",
            "unallocated" if d["allocation_mode"] == "UNALLOCATED_HISTORICAL" else "allocated",
        )
        results.append({
            "id": str(d["_id"]),
            "entry_type": d.get("entry_type", "payment"),
            "flat_id": str(d["flat_id"]),
            "flat_number": flat_num,
            "resident_name": res_name,
            "bill_id": str(d["bill_id"]),
            "bill_number": bill_num,
            "effective_payment_date": d["effective_payment_date"].date().isoformat(),
            "recorded_at": d["recorded_at"],
            "amount": str(round_currency(to_decimal(d["amount"]))),
            "payment_mode": d["payment_mode"],
            "reference_number": d.get("reference_number"),
            "remarks": d.get("remarks"),
            "allocation_mode": d["allocation_mode"],
            "allocation_status": alloc_status,
            "policy_version": d["policy_version"],
            "receipt_number": d["receipt_number"],
            "is_reversed": is_rev,
            "reverses_payment_id": str(d["reverses_payment_id"]) if d.get("reverses_payment_id") else None,
            "reason": d.get("reason"),
            "needs_admin_review": d.get("needs_admin_review", False),
            "possible_duplicate": d.get("possible_duplicate", False),
        })
    return results


@router.get("/{payment_id}")
async def get_payment_detail(
    payment_id: str,
    auth: AuthContext = Depends(require_permission("payments:read")),
):
    db = get_db()
    if not ObjectId.is_valid(payment_id):
        raise HTTPException(status_code=404, detail="Payment not found.")
    pay_oid = ObjectId(payment_id)
    d = await db.payments.find_one(tenant_query(auth.society_id, {"_id": pay_oid}))
    if not d:
        raise HTTPException(status_code=404, detail="Payment not found.")
    assert_resident_flat_access(auth, d["flat_id"])

    flat = await db.flats.find_one({"_id": d["flat_id"]}) or {}
    bill = await db.bills.find_one({"_id": d["bill_id"]}) or {}
    res = (
        await db.residents.find_one({"_id": bill["resident_id"]})
        if bill.get("resident_id")
        else None
    ) or {}
    allocs = await db.payment_allocations.find({"payment_id": pay_oid}).to_list(length=20)
    reversal = await db.payments.find_one({"entry_type": "reversal", "reverses_payment_id": pay_oid})

    return {
        "id": str(d["_id"]),
        "entry_type": d.get("entry_type", "payment"),
        "flat_id": str(d["flat_id"]),
        "flat_number": flat.get("flat_number", ""),
        "resident_name": res.get("full_name", ""),
        "bill_id": str(d["bill_id"]),
        "bill_number": bill.get("bill_number", ""),
        "bill_month_label": bill.get("bill_month_label", ""),
        "effective_payment_date": d["effective_payment_date"].date().isoformat(),
        "recorded_at": d["recorded_at"],
        "amount": str(round_currency(to_decimal(d["amount"]))),
        "payment_mode": d["payment_mode"],
        "reference_number": d.get("reference_number"),
        "remarks": d.get("remarks"),
        "allocation_mode": d["allocation_mode"],
        "allocation_status": d.get(
            "allocation_status",
            "unallocated" if d["allocation_mode"] == "UNALLOCATED_HISTORICAL" else "allocated",
        ),
        "policy_version": d["policy_version"],
        "receipt_number": d["receipt_number"],
        "needs_admin_review": d.get("needs_admin_review", False),
        "allocations": [
            {
                "id": str(a["_id"]),
                "bucket": a["bucket"],
                "amount": str(round_currency(to_decimal(a["amount"]))),
            }
            for a in allocs
        ],
        "reversal": (
            {
                "id": str(reversal["_id"]),
                "receipt_number": reversal["receipt_number"],
                "reason": reversal.get("reason"),
                "recorded_at": reversal["recorded_at"],
                "recorded_by": reversal.get("recorded_by"),
            }
            if reversal
            else None
        ),
    }


@router.post("", status_code=201)
async def create_payment(
    payload: PaymentCreateRequest,
    auth: AuthContext = Depends(require_permission("payments:write")),
):
    db = get_db()
    try:
        doc = await record_payment(db, payload, actor=auth.username, society_id=auth.society_id)
    except IdempotencyConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {
        "id": doc["id"],
        "receipt_number": doc["receipt_number"],
        "amount": str(round_currency(to_decimal(doc["amount"]))),
        "effective_payment_date": doc["effective_payment_date"].date().isoformat(),
        "allocation_mode": doc["allocation_mode"],
        "policy_version": doc["policy_version"],
    }


@router.post("/{payment_id}/reverse", status_code=201)
async def reverse_existing_payment(
    payment_id: str,
    payload: PaymentReversalRequest,
    auth: AuthContext = Depends(require_permission("payments:reverse")),
):
    db = get_db()
    try:
        doc = await reverse_payment(db, payment_id, payload, actor=auth.username, society_id=auth.society_id)
    except IdempotencyConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {
        "id": doc["id"],
        "entry_type": doc["entry_type"],
        "reverses_payment_id": str(doc["reverses_payment_id"]),
        "receipt_number": doc["receipt_number"],
        "amount": str(round_currency(to_decimal(doc["amount"]))),
        "reason": doc["reason"],
    }


@router.get("/{payment_id}/receipt/download")
async def download_receipt_document(
    payment_id: str,
    format: Literal["docx"] = Query(default="docx"),
    auth: AuthContext = Depends(require_permission("payments:read")),
):
    db = get_db()
    if ObjectId.is_valid(payment_id):
        pay_doc = await db.payments.find_one(tenant_query(auth.society_id, {"_id": ObjectId(payment_id)}))
        if not pay_doc:
            raise HTTPException(status_code=404, detail="Payment not found.")
        assert_resident_flat_access(auth, pay_doc["flat_id"])
    try:
        content, filename = await render_and_store_receipt_document(
            db, payment_id, fmt=format, society_id=auth.society_id
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
