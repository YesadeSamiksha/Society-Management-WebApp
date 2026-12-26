from fastapi import APIRouter, Depends, HTTPException

from app.core.security import get_current_admin
from app.db.client import get_db
from app.schemas.payment import (
    CreditApplicationRequest,
    CreditReversalRequest,
    HistoricalAllocationRequest,
    HistoricalDuplicateResolutionRequest,
)
from app.services.credit_service import (
    apply_advance_credit,
    list_advance_credit_bills,
    reverse_advance_credit,
)
from app.services.payment_service import IdempotencyConflictError
from app.services.reconciliation_service import (
    allocate_historical_payment,
    list_pending_reconciliations,
    resolve_historical_duplicate,
)

router = APIRouter(
    prefix="/reconciliation",
    tags=["reconciliation"],
    dependencies=[Depends(get_current_admin)],
)


@router.get("/pending")
async def get_pending_reconciliations():
    db = get_db()
    return await list_pending_reconciliations(db)


@router.post("/payments/{payment_id}/resolve-duplicate")
async def resolve_duplicate_endpoint(
    payment_id: str,
    payload: HistoricalDuplicateResolutionRequest,
    admin_user: str = Depends(get_current_admin),
):
    db = get_db()
    try:
        return await resolve_historical_duplicate(db, payment_id, payload, actor=admin_user)
    except IdempotencyConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/credits")
async def get_advance_credits():
    db = get_db()
    return await list_advance_credit_bills(db)


@router.post("/credits/{bill_id}/apply")
async def apply_credit_endpoint(
    bill_id: str,
    payload: CreditApplicationRequest,
    admin_user: str = Depends(get_current_admin),
):
    db = get_db()
    try:
        return await apply_advance_credit(db, bill_id, payload, actor=admin_user)
    except IdempotencyConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/credits/transactions/{tx_id}/reverse")
async def reverse_credit_endpoint(
    tx_id: str,
    payload: CreditReversalRequest,
    admin_user: str = Depends(get_current_admin),
):
    db = get_db()
    try:
        return await reverse_advance_credit(db, tx_id, payload, actor=admin_user)
    except IdempotencyConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/payments/{payment_id}/allocate")
async def allocate_historical_payment_endpoint(
    payment_id: str,
    payload: HistoricalAllocationRequest,
    admin_user: str = Depends(get_current_admin),
):
    db = get_db()
    try:
        return await allocate_historical_payment(db, payment_id, payload, actor=admin_user)
    except IdempotencyConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/credits")
async def get_advance_credits():
    db = get_db()
    return await list_advance_credit_bills(db)


@router.post("/credits/{bill_id}/apply")
async def apply_credit_endpoint(
    bill_id: str,
    payload: CreditApplicationRequest,
    admin_user: str = Depends(get_current_admin),
):
    db = get_db()
    try:
        return await apply_advance_credit(db, bill_id, payload, actor=admin_user)
    except IdempotencyConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/credits/transactions/{tx_id}/reverse")
async def reverse_credit_endpoint(
    tx_id: str,
    payload: CreditReversalRequest,
    admin_user: str = Depends(get_current_admin),
):
    db = get_db()
    try:
        return await reverse_advance_credit(db, tx_id, payload, actor=admin_user)
    except IdempotencyConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
