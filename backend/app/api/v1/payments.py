from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Response

from app.core.security import get_current_admin
from app.db.client import get_db
from app.db.decimal_utils import round_currency, to_decimal
from app.schemas.payment import PaymentCreateRequest, PaymentReversalRequest
from app.services.document_service import PdfConversionUnavailableError
from app.services.payment_service import (
    IdempotencyConflictError,
    record_payment,
    render_and_store_receipt_document,
    reverse_payment,
)

router = APIRouter(prefix="/payments", tags=["payments"], dependencies=[Depends(get_current_admin)])


@router.get("")
async def list_payments():
    db = get_db()
    docs = await db.payments.find().sort("effective_payment_date", -1).to_list(length=1000)
    return [
        {
            "id": str(d["_id"]),
            "entry_type": d.get("entry_type", "payment"),
            "flat_id": str(d["flat_id"]),
            "bill_id": str(d["bill_id"]),
            "effective_payment_date": d["effective_payment_date"].date().isoformat(),
            "recorded_at": d["recorded_at"],
            "amount": str(round_currency(to_decimal(d["amount"]))),
            "payment_mode": d["payment_mode"],
            "reference_number": d.get("reference_number"),
            "allocation_mode": d["allocation_mode"],
            "policy_version": d["policy_version"],
            "receipt_number": d["receipt_number"],
        }
        for d in docs
    ]


@router.post("", status_code=201)
async def create_payment(payload: PaymentCreateRequest, admin_user: str = Depends(get_current_admin)):
    db = get_db()
    try:
        doc = await record_payment(db, payload, actor=admin_user)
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
    admin_user: str = Depends(get_current_admin),
):
    db = get_db()
    try:
        doc = await reverse_payment(db, payment_id, payload, actor=admin_user)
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
    format: Literal["docx", "pdf"] = Query(default="docx"),
):
    db = get_db()
    try:
        content, filename = await render_and_store_receipt_document(db, payment_id, fmt=format)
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
