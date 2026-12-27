from datetime import date
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.rbac import AuthContext
from app.core.security import require_permission
from app.db.client import get_db
from app.schemas.ledger import LedgerListResponse, OutstandingDuesResponse
from app.services.ledger_service import get_outstanding_dues, list_member_ledger

router = APIRouter(prefix="/finance", tags=["finance"])


@router.get("/ledger", response_model=LedgerListResponse)
async def get_member_ledger_endpoint(
    flat_id: Optional[str] = None,
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    entry_type: Optional[str] = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    auth: AuthContext = Depends(require_permission("ledger:read")),
):
    try:
        return await list_member_ledger(
            get_db(),
            society_id=auth.society_id,
            flat_id=flat_id,
            allowed_flat_ids=auth.flat_ids if auth.is_resident else None,
            from_date=from_date,
            to_date=to_date,
            entry_type=entry_type,
            page=page,
            page_size=page_size,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/dues", response_model=OutstandingDuesResponse)
async def get_outstanding_dues_endpoint(
    wing: Optional[str] = None,
    flat_id: Optional[str] = None,
    auth: AuthContext = Depends(require_permission("dues:read")),
):
    try:
        return await get_outstanding_dues(
            get_db(),
            society_id=auth.society_id,
            wing=wing,
            flat_id=flat_id,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
