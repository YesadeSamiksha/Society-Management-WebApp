from datetime import date
from typing import Literal
from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pymongo.errors import DuplicateKeyError

from app.core.security import get_current_admin
from app.db.client import get_db
from app.db.decimal_utils import round_currency, to_decimal
from app.schemas.billing import (
    BillDistributionRequest,
    BillGenerateRequest,
    BulkBillGenerateRequest,
)
from app.services.billing_service import (
    accrue_interest_as_of,
    bulk_generate_bills,
    generate_bill,
    record_bill_distributions,
    render_and_store_bill_document,
)
from app.services.document_service import PdfConversionUnavailableError

router = APIRouter(prefix="/billing", tags=["billing"], dependencies=[Depends(get_current_admin)])


def _serialize_bill(d: dict) -> dict:
    return {
        "id": str(d["_id"]),
        "bill_number": d["bill_number"],
        "flat_id": str(d["flat_id"]),
        "period_year": d["period_year"],
        "period_month": d["period_month"],
        "bill_month_label": d.get("bill_month_label", ""),
        "bill_date": d["bill_date"].date().isoformat(),
        "previous_outstanding_principal": str(round_currency(to_decimal(d["previous_outstanding_principal"]))),
        "current_charges": str(round_currency(to_decimal(d["current_charges"]))),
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
        "status": d["status"],
        "amount_in_words": d.get("amount_in_words", ""),
    }


@router.get("/bills")
async def list_bills(distribution_status: str | None = None, status: str | None = None):
    db = get_db()
    query = {}
    if distribution_status:
        query["distribution_status"] = distribution_status
    if status:
        query["status"] = status
    docs = await db.bills.find(query).sort("generated_at", -1).to_list(length=1000)
    return [_serialize_bill(d) for d in docs]


@router.post("/bills", status_code=201)
async def create_bill(payload: BillGenerateRequest):
    db = get_db()
    try:
        doc = await generate_bill(db, payload)
    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail="Bill already exists for this flat and billing period.")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return _serialize_bill(doc)


@router.post("/bills/bulk-generate", status_code=201)
async def bulk_create_bills(payload: BulkBillGenerateRequest):
    db = get_db()
    return await bulk_generate_bills(db, payload)


@router.get("/bills/{bill_id}/download")
async def download_bill_document(
    bill_id: str,
    format: Literal["docx", "pdf"] = Query(default="docx"),
):
    db = get_db()
    try:
        content, filename = await render_and_store_bill_document(db, bill_id, fmt=format)
    except PdfConversionUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    media_type = (
        "application/pdf"
        if format == "pdf"
        else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/distributions")
async def distribute_bills(payload: BillDistributionRequest):
    db = get_db()
    try:
        count = await record_bill_distributions(db, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"distributed_count": count, "distribution_date": payload.distribution_date.isoformat()}


@router.post("/interest/accrue")
async def accrue_interest(as_of_date: date):
    db = get_db()
    return await accrue_interest_as_of(db, as_of_date)


@router.get("/interest/ledger")
async def list_interest_ledger(flat_id: str | None = None, bill_id: str | None = None):
    db = get_db()
    query = {}
    if flat_id and ObjectId.is_valid(flat_id):
        query["flat_id"] = ObjectId(flat_id)
    if bill_id and ObjectId.is_valid(bill_id):
        query["bill_id"] = ObjectId(bill_id)
    docs = await db.interest_ledger.find(query).sort("posted_at", -1).to_list(length=1000)
    return [
        {
            "id": str(d["_id"]),
            "bill_id": str(d["bill_id"]),
            "flat_id": str(d["flat_id"]),
            "period_start_date": d["period_start_date"].date().isoformat(),
            "period_end_date": d["period_end_date"].date().isoformat(),
            "eligible_overdue_days": d["eligible_overdue_days"],
            "outstanding_principal_snapshot": str(round_currency(to_decimal(d["outstanding_principal_snapshot"]))),
            "calculated_interest": str(round_currency(to_decimal(d["calculated_interest"]))),
            "trigger_type": d.get("trigger_type"),
            "posted_at": d["posted_at"],
        }
        for d in docs
    ]
