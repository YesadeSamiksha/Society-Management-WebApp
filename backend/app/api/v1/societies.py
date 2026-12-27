from typing import List
from fastapi import APIRouter, Depends, HTTPException

from app.core.rbac import AuthContext
from app.core.security import require_permission
from app.db.client import get_db
from app.schemas.society import SocietyCreateRequest, SocietyResponse, SocietyUpdateRequest
from app.services.society_service import (
    create_society,
    get_society_by_id,
    list_societies,
    update_society,
)

router = APIRouter(prefix="/societies", tags=["societies"])


@router.get("", response_model=List[SocietyResponse])
async def list_societies_endpoint(
    auth: AuthContext = Depends(require_permission("societies:read")),
):
    db = get_db()
    return await list_societies(db, auth)


@router.post("", response_model=SocietyResponse, status_code=201)
async def create_society_endpoint(
    payload: SocietyCreateRequest,
    _auth: AuthContext = Depends(require_permission("societies:create")),
):
    db = get_db()
    try:
        return await create_society(db, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/{society_id}", response_model=SocietyResponse)
async def get_society_endpoint(
    society_id: str,
    auth: AuthContext = Depends(require_permission("societies:read")),
):
    db = get_db()
    try:
        return await get_society_by_id(db, society_id, auth)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.patch("/{society_id}", response_model=SocietyResponse)
async def update_society_endpoint(
    society_id: str,
    payload: SocietyUpdateRequest,
    auth: AuthContext = Depends(require_permission("societies:update")),
):
    db = get_db()
    try:
        return await update_society(db, society_id, payload, auth)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
