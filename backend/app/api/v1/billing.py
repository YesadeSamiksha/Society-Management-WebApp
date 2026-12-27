from datetime import date
from typing import Literal
from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pymongo.errors import DuplicateKeyError

from app.core.rbac import AuthContext
from app.core.security import assert_resident_flat_access, require_permission
from app.db.client import get_db
from app.db.decimal_utils import round_currency, to_decimal
from app.db.tenant import tenant_query
from app.schemas.billing import (
    BillDistributionRequest,
    BillGenerateRequest,
    BulkBillGenerateRequest,
)
from app.schemas.maintenance_config import (
    MaintenanceConfigCreateRequest,
    MaintenanceConfigResponse,
    MaintenanceConfigStatusRequest,
    MaintenanceConfigUpdateRequest,
)
from app.services.billing_service import (
    accrue_interest_as_of,
    bulk_generate_bills,
    generate_bill,
    record_bill_distributions,
    render_and_store_bill_document,
)
from app.services.document_service import DocumentTemplateNotFoundError
from app.services.maintenance_config_service import (
    create_charge_head,
    get_charge_head,
    list_charge_heads,
    set_charge_head_active,
    update_charge_head,
)
from app.services.society_structure_service import DuplicateResourceError

router = APIRouter(prefix="/billing", tags=["billing"])


def _map_cfg_err(exc: Exception) -> HTTPException:
    if isinstance(exc, PermissionError):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, LookupError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, DuplicateResourceError):
        return HTTPException(status_code=409, detail=str(exc))
    return HTTPException(status_code=400, detail=str(exc))


@router.get("/charge-heads", response_model=list[MaintenanceConfigResponse])
async def list_charge_heads_endpoint(
    active_only: bool | None = None,
    auth: AuthContext = Depends(require_permission("billing:config:read")),
):
    try:
        return await list_charge_heads(get_db(), auth.society_id, active_only=active_only)
    except Exception as exc:
        raise _map_cfg_err(exc)


@router.get("/charge-heads/{head_id}", response_model=MaintenanceConfigResponse)
async def get_charge_head_endpoint(
    head_id: str,
    auth: AuthContext = Depends(require_permission("billing:config:read")),
):
    try:
        return await get_charge_head(get_db(), head_id, auth.society_id)
    except Exception as exc:
        raise _map_cfg_err(exc)


@router.post("/charge-heads", response_model=MaintenanceConfigResponse, status_code=201)
async def create_charge_head_endpoint(
    payload: MaintenanceConfigCreateRequest,
    auth: AuthContext = Depends(require_permission("billing:config:write")),
):
    try:
        return await create_charge_head(get_db(), payload, auth.society_id, auth.username)
    except Exception as exc:
        raise _map_cfg_err(exc)


@router.patch("/charge-heads/{head_id}", response_model=MaintenanceConfigResponse)
async def update_charge_head_endpoint(
    head_id: str,
    payload: MaintenanceConfigUpdateRequest,
    auth: AuthContext = Depends(require_permission("billing:config:write")),
):
    try:
        return await update_charge_head(get_db(), head_id, payload, auth.society_id, auth.username)
    except Exception as exc:
        raise _map_cfg_err(exc)


@router.patch("/charge-heads/{head_id}/status", response_model=MaintenanceConfigResponse)
async def set_charge_head_status_endpoint(
    head_id: str,
    payload: MaintenanceConfigStatusRequest,
    auth: AuthContext = Depends(require_permission("billing:config:write")),
):
    try:
        return await set_charge_head_active(get_db(), head_id, payload.is_active, auth.society_id, auth.username)
    except Exception as exc:
        raise _map_cfg_err(exc)


def _serialize_bill(
    d: dict,
    flat_number: str = "",
    resident_name: str = "",
) -> dict:
    return {
        "id": str(d["_id"]),
        "bill_number": d["bill_number"],
        "flat_id": str(d["flat_id"]),
        "flat_number": flat_number,
        "resident_name": resident_name,
        "period_year": d["period_year"],
        "period_month": d["period_month"],
        "bill_month_label": d.get("bill_month_label", ""),
        "bill_date": d["bill_date"].date().isoformat(),
        "line_items": [
            {
                "code": li["code"],
                "description": li["description"],
                "amount": str(round_currency(to_decimal(li["amount"]))),
            }
            for li in d.get("line_items", [])
        ],
        "previous_outstanding_principal": str(round_currency(to_decimal(d["previous_outstanding_principal"]))),
        "current_charges": str(round_currency(to_decimal(d["current_charges"]))),
        "unpaid_current_charges": str(
            round_currency(to_decimal(d["current_charges"]) - to_decimal(d.get("paid_current_charges", "0.00")))
        ),
        "accumulated_interest": str(round_currency(to_decimal(d["accumulated_interest"]))),
        "total_payable": str(round_currency(to_decimal(d["total_payable"]))),
        "paid_amount": str(round_currency(to_decimal(d.get("paid_amount", "0.00")))),
        "balance_due": (
            str(round_currency(to_decimal(d["balance_due"])))
            if d.get("balance_due") is not None
            else None
        ),
        "balance_reconciled": d.get("balance_reconciled", True),
        "distribution_status": d.get("distribution_status", "undistributed"),
        "distribution_date": d["distribution_date"].date().isoformat() if d.get("distribution_date") else None,
        "due_date": d["due_date"].date().isoformat() if d.get("due_date") else None,
        "interest_accrual_start_date": (
            d["interest_accrual_start_date"].date().isoformat() if d.get("interest_accrual_start_date") else None
        ),
        "days_overdue": (
            max(0, (date.today() - d["due_date"].date()).days)
            if d.get("due_date")
            and d.get("balance_reconciled", True) is not False
            and d.get("status") != "paid"
            else None
        ),
        "status": d["status"],
        "original_amount_in_words": d.get("original_amount_in_words", d.get("amount_in_words", "")),
        "amount_in_words": d.get("amount_in_words", ""),
    }


@router.get("/bills")
async def list_bills(
    distribution_status: str | None = None,
    status: str | None = None,
    period_year: int | None = None,
    period_month: int | None = None,
    search: str | None = None,
    auth: AuthContext = Depends(require_permission("billing:read")),
):
    db = get_db()
    query: dict = tenant_query(auth.society_id)
    if auth.is_resident:
        query["flat_id"] = {"$in": list(auth.flat_ids)}
    if distribution_status:
        query["distribution_status"] = distribution_status
    if status:
        query["status"] = status
    if period_year is not None:
        query["period_year"] = period_year
    if period_month is not None:
        query["period_month"] = period_month

    docs = await db.bills.find(query).sort("generated_at", -1).to_list(length=1000)
    flats_by_id = {f["_id"]: f for f in await db.flats.find(tenant_query(auth.society_id)).to_list(length=500)}
    residents_by_id = {r["_id"]: r for r in await db.residents.find(tenant_query(auth.society_id)).to_list(length=1000)}

    q = search.strip().lower() if search and search.strip() else None
    results = []
    for d in docs:
        flat = flats_by_id.get(d["flat_id"], {})
        res = residents_by_id.get(d.get("resident_id"), {}) if d.get("resident_id") else {}
        flat_num = flat.get("flat_number", "")
        res_name = res.get("full_name", "")
        if q and (
            q not in d["bill_number"].lower()
            and q not in flat_num.lower()
            and q not in res_name.lower()
            and q not in d.get("bill_month_label", "").lower()
        ):
            continue
        results.append(_serialize_bill(d, flat_number=flat_num, resident_name=res_name))
    return results


@router.post("/bills", status_code=201)
async def create_bill(
    payload: BillGenerateRequest,
    auth: AuthContext = Depends(require_permission("billing:write")),
):
    db = get_db()
    try:
        doc = await generate_bill(db, payload, society_id=auth.society_id)
    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail="Bill already exists for this flat and billing period.")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return _serialize_bill(doc)


@router.post("/bills/bulk-generate", status_code=201)
async def bulk_create_bills(
    payload: BulkBillGenerateRequest,
    auth: AuthContext = Depends(require_permission("billing:write")),
):
    db = get_db()
    return await bulk_generate_bills(db, payload, society_id=auth.society_id)


@router.get("/bills/{bill_id}/download")
async def download_bill_document(
    bill_id: str,
    format: Literal["docx"] = Query(default="docx"),
    auth: AuthContext = Depends(require_permission("billing:read")),
):
    db = get_db()
    if ObjectId.is_valid(bill_id):
        bill_doc = await db.bills.find_one(tenant_query(auth.society_id, {"_id": ObjectId(bill_id)}))
        if not bill_doc:
            raise HTTPException(status_code=404, detail="Bill not found.")
        assert_resident_flat_access(auth, bill_doc["flat_id"])
    try:
        content, filename = await render_and_store_bill_document(
            db, bill_id, fmt=format, society_id=auth.society_id
        )
    except DocumentTemplateNotFoundError as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/distributions")
async def distribute_bills(
    payload: BillDistributionRequest,
    auth: AuthContext = Depends(require_permission("billing:write")),
):
    db = get_db()
    try:
        count = await record_bill_distributions(db, payload, society_id=auth.society_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"distributed_count": count, "distribution_date": payload.distribution_date.isoformat()}


@router.post("/interest/accrue")
async def accrue_interest(
    as_of_date: date,
    auth: AuthContext = Depends(require_permission("billing:write")),
):
    db = get_db()
    return await accrue_interest_as_of(db, as_of_date, society_id=auth.society_id)


@router.get("/interest/ledger")
async def list_interest_ledger(
    flat_id: str | None = None,
    bill_id: str | None = None,
    auth: AuthContext = Depends(require_permission("billing:read")),
):
    db = get_db()
    query = tenant_query(auth.society_id)
    if auth.is_resident:
        query["flat_id"] = {"$in": list(auth.flat_ids)}
    if flat_id and ObjectId.is_valid(flat_id):
        fid = ObjectId(flat_id)
        assert_resident_flat_access(auth, fid)
        query["flat_id"] = fid
    if bill_id and ObjectId.is_valid(bill_id):
        query["bill_id"] = ObjectId(bill_id)
    docs = await db.interest_ledger.find(query).sort("posted_at", -1).to_list(length=1000)
    flats_by_id = {f["_id"]: f for f in await db.flats.find(tenant_query(auth.society_id)).to_list(length=500)}
    bills_by_id = {b["_id"]: b for b in await db.bills.find(tenant_query(auth.society_id)).to_list(length=2000)}

    results = []
    for d in docs:
        principal = to_decimal(d["outstanding_principal_snapshot"])
        rate = to_decimal(d.get("annual_rate", "0.12"))
        basis = to_decimal(d.get("day_count_basis", 360))
        daily_amt = (principal * rate) / basis
        flat = flats_by_id.get(d["flat_id"], {})
        bill = bills_by_id.get(d["bill_id"], {})
        results.append({
            "id": str(d["_id"]),
            "bill_id": str(d["bill_id"]),
            "bill_number": bill.get("bill_number", ""),
            "flat_id": str(d["flat_id"]),
            "flat_number": flat.get("flat_number", ""),
            "entry_type": d.get("entry_type", "accrual"),
            "period_start_date": d["period_start_date"].date().isoformat(),
            "period_end_date": d["period_end_date"].date().isoformat(),
            "eligible_overdue_days": d["eligible_overdue_days"],
            "outstanding_principal_snapshot": str(round_currency(principal)),
            "annual_rate": str(rate),
            "daily_interest_amount": str(round_currency(daily_amt)),
            "calculated_interest": str(round_currency(to_decimal(d["calculated_interest"]))),
            "trigger_type": d.get("trigger_type"),
            "trigger_reference_id": str(d["trigger_reference_id"]) if d.get("trigger_reference_id") else None,
            "posted_at": d["posted_at"],
        })
    return results
