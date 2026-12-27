from typing import List
from fastapi import APIRouter, Depends, HTTPException

from app.core.rbac import AuthContext
from app.core.security import require_permission
from app.db.client import get_db
from app.schemas.society_structure import (
    CommitteeMemberCreateRequest,
    CommitteeMemberResponse,
    CommitteeMemberUpdateRequest,
    StaffCreateRequest,
    StaffResponse,
    StaffUpdateRequest,
    VendorCreateRequest,
    VendorResponse,
    VendorUpdateRequest,
    WingCreateRequest,
    WingResponse,
    WingUpdateRequest,
)
from app.services.society_structure_service import (
    DuplicateResourceError,
    create_committee_member,
    create_staff,
    create_vendor,
    create_wing,
    deactivate_committee_member,
    get_staff,
    get_vendor,
    get_wing,
    list_committee_members,
    list_staff,
    list_vendors,
    list_wings,
    update_committee_member,
    update_staff,
    update_vendor,
    update_wing,
)

router = APIRouter(prefix="/society", tags=["society-structure"])


def _map_err(exc: Exception) -> HTTPException:
    if isinstance(exc, PermissionError):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, LookupError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, DuplicateResourceError):
        return HTTPException(status_code=409, detail=str(exc))
    return HTTPException(status_code=400, detail=str(exc))


# ---------------- WINGS ----------------
@router.get("/wings", response_model=List[WingResponse])
async def list_wings_endpoint(auth: AuthContext = Depends(require_permission("society_structure:read"))):
    try:
        return await list_wings(get_db(), auth.society_id)
    except Exception as exc:
        raise _map_err(exc)


@router.post("/wings", response_model=WingResponse, status_code=201)
async def create_wing_endpoint(
    payload: WingCreateRequest,
    auth: AuthContext = Depends(require_permission("society_structure:write")),
):
    try:
        return await create_wing(get_db(), payload, auth.society_id, auth.username)
    except Exception as exc:
        raise _map_err(exc)


@router.get("/wings/{wing_id}", response_model=WingResponse)
async def get_wing_endpoint(
    wing_id: str,
    auth: AuthContext = Depends(require_permission("society_structure:read")),
):
    try:
        return await get_wing(get_db(), wing_id, auth.society_id)
    except Exception as exc:
        raise _map_err(exc)


@router.patch("/wings/{wing_id}", response_model=WingResponse)
async def update_wing_endpoint(
    wing_id: str,
    payload: WingUpdateRequest,
    auth: AuthContext = Depends(require_permission("society_structure:write")),
):
    try:
        return await update_wing(get_db(), wing_id, payload, auth.society_id, auth.username)
    except Exception as exc:
        raise _map_err(exc)


# ---------------- COMMITTEE ----------------
@router.get("/committee", response_model=List[CommitteeMemberResponse])
async def list_committee_endpoint(auth: AuthContext = Depends(require_permission("society_structure:read"))):
    try:
        return await list_committee_members(get_db(), auth.society_id)
    except Exception as exc:
        raise _map_err(exc)


@router.post("/committee", response_model=CommitteeMemberResponse, status_code=201)
async def create_committee_endpoint(
    payload: CommitteeMemberCreateRequest,
    auth: AuthContext = Depends(require_permission("society_structure:write")),
):
    try:
        return await create_committee_member(get_db(), payload, auth.society_id, auth.username)
    except Exception as exc:
        raise _map_err(exc)


@router.patch("/committee/{member_id}", response_model=CommitteeMemberResponse)
async def update_committee_endpoint(
    member_id: str,
    payload: CommitteeMemberUpdateRequest,
    auth: AuthContext = Depends(require_permission("society_structure:write")),
):
    try:
        return await update_committee_member(get_db(), member_id, payload, auth.society_id, auth.username)
    except Exception as exc:
        raise _map_err(exc)


@router.delete("/committee/{member_id}")
async def deactivate_committee_endpoint(
    member_id: str,
    auth: AuthContext = Depends(require_permission("society_structure:write")),
):
    try:
        return await deactivate_committee_member(get_db(), member_id, auth.society_id, auth.username)
    except Exception as exc:
        raise _map_err(exc)


# ---------------- STAFF ----------------
@router.get("/staff", response_model=List[StaffResponse])
async def list_staff_endpoint(auth: AuthContext = Depends(require_permission("staff:read"))):
    try:
        return await list_staff(get_db(), auth.society_id)
    except Exception as exc:
        raise _map_err(exc)


@router.post("/staff", response_model=StaffResponse, status_code=201)
async def create_staff_endpoint(
    payload: StaffCreateRequest,
    auth: AuthContext = Depends(require_permission("staff:write")),
):
    try:
        return await create_staff(get_db(), payload, auth.society_id, auth.username)
    except Exception as exc:
        raise _map_err(exc)


@router.get("/staff/{staff_id}", response_model=StaffResponse)
async def get_staff_endpoint(
    staff_id: str,
    auth: AuthContext = Depends(require_permission("staff:read")),
):
    try:
        return await get_staff(get_db(), staff_id, auth.society_id)
    except Exception as exc:
        raise _map_err(exc)


@router.patch("/staff/{staff_id}", response_model=StaffResponse)
async def update_staff_endpoint(
    staff_id: str,
    payload: StaffUpdateRequest,
    auth: AuthContext = Depends(require_permission("staff:write")),
):
    try:
        return await update_staff(get_db(), staff_id, payload, auth.society_id, auth.username)
    except Exception as exc:
        raise _map_err(exc)


# ---------------- VENDORS ----------------
@router.get("/vendors", response_model=List[VendorResponse])
async def list_vendors_endpoint(auth: AuthContext = Depends(require_permission("vendors:read"))):
    try:
        return await list_vendors(get_db(), auth.society_id)
    except Exception as exc:
        raise _map_err(exc)


@router.post("/vendors", response_model=VendorResponse, status_code=201)
async def create_vendor_endpoint(
    payload: VendorCreateRequest,
    auth: AuthContext = Depends(require_permission("vendors:write")),
):
    try:
        return await create_vendor(get_db(), payload, auth.society_id, auth.username)
    except Exception as exc:
        raise _map_err(exc)


@router.get("/vendors/{vendor_id}", response_model=VendorResponse)
async def get_vendor_endpoint(
    vendor_id: str,
    auth: AuthContext = Depends(require_permission("vendors:read")),
):
    try:
        return await get_vendor(get_db(), vendor_id, auth.society_id)
    except Exception as exc:
        raise _map_err(exc)


@router.patch("/vendors/{vendor_id}", response_model=VendorResponse)
async def update_vendor_endpoint(
    vendor_id: str,
    payload: VendorUpdateRequest,
    auth: AuthContext = Depends(require_permission("vendors:write")),
):
    try:
        return await update_vendor(get_db(), vendor_id, payload, auth.society_id, auth.username)
    except Exception as exc:
        raise _map_err(exc)
