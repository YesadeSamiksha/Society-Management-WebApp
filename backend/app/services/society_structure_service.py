from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional
from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

from app.db.decimal_utils import round_currency, to_decimal, to_decimal128
from app.db.tenant import tenant_query
from app.schemas.society_structure import (
    CommitteeMemberCreateRequest,
    CommitteeMemberUpdateRequest,
    StaffCreateRequest,
    StaffUpdateRequest,
    VendorCreateRequest,
    VendorUpdateRequest,
    WingCreateRequest,
    WingUpdateRequest,
)
from app.services.audit_service import write_audit_log


class DuplicateResourceError(Exception):
    """Raised when a unique constraint within a society would be violated."""


def _require_society_oid(society_id: Optional[ObjectId]) -> ObjectId:
    if society_id is None:
        raise PermissionError("Society context is required.")
    return society_id


def _date_to_iso(val: Any) -> Optional[str]:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.date().isoformat()
    if isinstance(val, date):
        return val.isoformat()
    return str(val)


def _serialize_wing(d: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": str(d["_id"]),
        "society_id": str(d["society_id"]),
        "code": d["code"],
        "name": d["name"],
        "floors": d["floors"],
        "units_per_floor": d["units_per_floor"],
        "total_units": d["total_units"],
        "supervisor_staff_id": str(d["supervisor_staff_id"]) if d.get("supervisor_staff_id") else None,
        "is_active": d.get("is_active", True),
        "created_at": d.get("created_at"),
        "updated_at": d.get("updated_at"),
    }


def _serialize_committee(d: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": str(d["_id"]),
        "society_id": str(d["society_id"]),
        "name": d["name"],
        "designation": d["designation"],
        "flat_id": str(d["flat_id"]) if d.get("flat_id") else None,
        "resident_id": str(d["resident_id"]) if d.get("resident_id") else None,
        "phone": d.get("phone"),
        "tenure_from": _date_to_iso(d.get("tenure_from")) or "",
        "tenure_to": _date_to_iso(d.get("tenure_to")),
        "is_active": d.get("is_active", True),
        "created_at": d.get("created_at"),
    }


def _serialize_staff(d: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": str(d["_id"]),
        "society_id": str(d["society_id"]),
        "emp_code": d["emp_code"],
        "full_name": d["full_name"],
        "department": d["department"],
        "role_title": d["role_title"],
        "phone": d["phone"],
        "shift": d.get("shift", "Day"),
        "monthly_salary": str(round_currency(to_decimal(d.get("monthly_salary", "0.00")))),
        "joined_on": _date_to_iso(d.get("joined_on")) or "",
        "status": d.get("status", "Active"),
        "created_at": d.get("created_at"),
    }


def _serialize_vendor(d: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": str(d["_id"]),
        "society_id": str(d["society_id"]),
        "name": d["name"],
        "service_category": d["service_category"],
        "gstin": d.get("gstin"),
        "pan": d.get("pan"),
        "phone": d["phone"],
        "email": d.get("email"),
        "bank_account_masked": d.get("bank_account_masked"),
        "amc_expiry": _date_to_iso(d.get("amc_expiry")),
        "status": d.get("status", "Active"),
        "created_at": d.get("created_at"),
    }


# ---------------- WINGS ----------------
async def list_wings(db: AsyncDatabase, society_id: Optional[ObjectId]) -> List[Dict[str, Any]]:
    sid = _require_society_oid(society_id)
    docs = await db.wings.find(tenant_query(sid)).sort("code", 1).to_list(length=200)
    return [_serialize_wing(d) for d in docs]


async def get_wing(db: AsyncDatabase, wing_id: str, society_id: Optional[ObjectId]) -> Dict[str, Any]:
    sid = _require_society_oid(society_id)
    if not ObjectId.is_valid(wing_id):
        raise LookupError("Wing not found.")
    doc = await db.wings.find_one(tenant_query(sid, {"_id": ObjectId(wing_id)}))
    if not doc:
        raise LookupError("Wing not found.")
    return _serialize_wing(doc)


async def create_wing(
    db: AsyncDatabase, req: WingCreateRequest, society_id: Optional[ObjectId], actor: str
) -> Dict[str, Any]:
    sid = _require_society_oid(society_id)
    existing_wings = await db.wings.find(tenant_query(sid)).to_list(length=200)
    for w in existing_wings:
        if w.get("code", "").upper() == req.code:
            raise DuplicateResourceError("Wing code already exists in this society.")
        if w.get("name", "").strip().lower() == req.name.lower():
            raise DuplicateResourceError("Wing name already exists in this society.")

    sup_oid = None
    if req.supervisor_staff_id:
        if not ObjectId.is_valid(req.supervisor_staff_id):
            raise ValueError("Invalid supervisor_staff_id.")
        sup_oid = ObjectId(req.supervisor_staff_id)
        if not await db.staff.find_one(tenant_query(sid, {"_id": sup_oid})):
            raise ValueError("Supervisor staff record not found in this society.")

    now = datetime.now(timezone.utc)
    doc = {
        "society_id": sid,
        "code": req.code,
        "name": req.name,
        "floors": req.floors,
        "units_per_floor": req.units_per_floor,
        "total_units": req.floors * req.units_per_floor,
        "supervisor_staff_id": sup_oid,
        "is_active": True,
        "created_at": now,
        "updated_at": now,
    }
    try:
        res = await db.wings.insert_one(doc)
    except DuplicateKeyError:
        raise DuplicateResourceError("Wing code or name already exists in this society.")
    doc["_id"] = res.inserted_id
    await write_audit_log(db, action="wing.created", entity_type="wing", entity_id=res.inserted_id, actor=actor, society_id=sid)
    return _serialize_wing(doc)


async def update_wing(
    db: AsyncDatabase, wing_id: str, req: WingUpdateRequest, society_id: Optional[ObjectId], actor: str
) -> Dict[str, Any]:
    sid = _require_society_oid(society_id)
    if not ObjectId.is_valid(wing_id):
        raise LookupError("Wing not found.")
    wid = ObjectId(wing_id)
    existing = await db.wings.find_one(tenant_query(sid, {"_id": wid}))
    if not existing:
        raise LookupError("Wing not found.")

    updates: Dict[str, Any] = {"updated_at": datetime.now(timezone.utc)}
    if req.name is not None:
        clean_name = req.name.strip()
        other_wings = await db.wings.find(tenant_query(sid)).to_list(length=200)
        if any(w["_id"] != wid and w.get("name", "").strip().lower() == clean_name.lower() for w in other_wings):
            raise DuplicateResourceError("Wing name already exists in this society.")
        updates["name"] = clean_name
    if req.floors is not None:
        updates["floors"] = req.floors
    if req.units_per_floor is not None:
        updates["units_per_floor"] = req.units_per_floor
    if req.floors is not None or req.units_per_floor is not None:
        f = req.floors if req.floors is not None else existing["floors"]
        u = req.units_per_floor if req.units_per_floor is not None else existing["units_per_floor"]
        updates["total_units"] = f * u
    if req.supervisor_staff_id is not None:
        if req.supervisor_staff_id == "":
            updates["supervisor_staff_id"] = None
        else:
            if not ObjectId.is_valid(req.supervisor_staff_id):
                raise ValueError("Invalid supervisor_staff_id.")
            sup_oid = ObjectId(req.supervisor_staff_id)
            if not await db.staff.find_one(tenant_query(sid, {"_id": sup_oid})):
                raise ValueError("Supervisor staff record not found in this society.")
            updates["supervisor_staff_id"] = sup_oid
    if req.is_active is not None:
        updates["is_active"] = req.is_active

    await db.wings.update_one(tenant_query(sid, {"_id": wid}), {"$set": updates})
    await write_audit_log(db, action="wing.updated", entity_type="wing", entity_id=wid, actor=actor, society_id=sid)
    return await get_wing(db, wing_id, sid)


# ---------------- COMMITTEE MEMBERS ----------------
async def list_committee_members(db: AsyncDatabase, society_id: Optional[ObjectId]) -> List[Dict[str, Any]]:
    sid = _require_society_oid(society_id)
    docs = await db.committee_members.find(tenant_query(sid)).sort("designation", 1).to_list(length=200)
    return [_serialize_committee(d) for d in docs]


async def create_committee_member(
    db: AsyncDatabase, req: CommitteeMemberCreateRequest, society_id: Optional[ObjectId], actor: str
) -> Dict[str, Any]:
    sid = _require_society_oid(society_id)
    flat_oid = None
    res_oid = None
    if req.flat_id:
        if not ObjectId.is_valid(req.flat_id):
            raise ValueError("Invalid flat_id.")
        flat_oid = ObjectId(req.flat_id)
        if not await db.flats.find_one(tenant_query(sid, {"_id": flat_oid})):
            raise ValueError("Flat not found in this society.")
    if req.resident_id:
        if not ObjectId.is_valid(req.resident_id):
            raise ValueError("Invalid resident_id.")
        res_oid = ObjectId(req.resident_id)
        if not await db.residents.find_one(tenant_query(sid, {"_id": res_oid})):
            raise ValueError("Resident not found in this society.")

    now = datetime.now(timezone.utc)
    doc = {
        "society_id": sid,
        "name": req.name.strip(),
        "designation": req.designation,
        "flat_id": flat_oid,
        "resident_id": res_oid,
        "phone": req.phone,
        "tenure_from": req.tenure_from.isoformat(),
        "tenure_to": req.tenure_to.isoformat() if req.tenure_to else None,
        "is_active": True,
        "created_at": now,
        "updated_at": now,
    }
    res = await db.committee_members.insert_one(doc)
    doc["_id"] = res.inserted_id
    await write_audit_log(db, action="committee.created", entity_type="committee_member", entity_id=res.inserted_id, actor=actor, society_id=sid)
    return _serialize_committee(doc)


async def update_committee_member(
    db: AsyncDatabase, member_id: str, req: CommitteeMemberUpdateRequest, society_id: Optional[ObjectId], actor: str
) -> Dict[str, Any]:
    sid = _require_society_oid(society_id)
    if not ObjectId.is_valid(member_id):
        raise LookupError("Committee member not found.")
    mid = ObjectId(member_id)
    if not await db.committee_members.find_one(tenant_query(sid, {"_id": mid})):
        raise LookupError("Committee member not found.")

    updates: Dict[str, Any] = {"updated_at": datetime.now(timezone.utc)}
    if req.designation is not None:
        updates["designation"] = req.designation
    if req.phone is not None:
        updates["phone"] = req.phone
    if req.tenure_to is not None:
        updates["tenure_to"] = req.tenure_to.isoformat()
    if req.is_active is not None:
        updates["is_active"] = req.is_active

    await db.committee_members.update_one(tenant_query(sid, {"_id": mid}), {"$set": updates})
    await write_audit_log(db, action="committee.updated", entity_type="committee_member", entity_id=mid, actor=actor, society_id=sid)
    doc = await db.committee_members.find_one(tenant_query(sid, {"_id": mid}))
    assert doc is not None
    return _serialize_committee(doc)


async def deactivate_committee_member(
    db: AsyncDatabase, member_id: str, society_id: Optional[ObjectId], actor: str
) -> Dict[str, Any]:
    sid = _require_society_oid(society_id)
    if not ObjectId.is_valid(member_id):
        raise LookupError("Committee member not found.")
    mid = ObjectId(member_id)
    res = await db.committee_members.update_one(
        tenant_query(sid, {"_id": mid}),
        {"$set": {"is_active": False, "updated_at": datetime.now(timezone.utc)}},
    )
    if res.matched_count == 0:
        raise LookupError("Committee member not found.")
    await write_audit_log(db, action="committee.deactivated", entity_type="committee_member", entity_id=mid, actor=actor, society_id=sid)
    return {"id": member_id, "is_active": False}


# ---------------- STAFF ----------------
async def list_staff(db: AsyncDatabase, society_id: Optional[ObjectId]) -> List[Dict[str, Any]]:
    sid = _require_society_oid(society_id)
    docs = await db.staff.find(tenant_query(sid)).sort("emp_code", 1).to_list(length=500)
    return [_serialize_staff(d) for d in docs]


async def get_staff(db: AsyncDatabase, staff_id: str, society_id: Optional[ObjectId]) -> Dict[str, Any]:
    sid = _require_society_oid(society_id)
    if not ObjectId.is_valid(staff_id):
        raise LookupError("Staff record not found.")
    doc = await db.staff.find_one(tenant_query(sid, {"_id": ObjectId(staff_id)}))
    if not doc:
        raise LookupError("Staff record not found.")
    return _serialize_staff(doc)


async def create_staff(
    db: AsyncDatabase, req: StaffCreateRequest, society_id: Optional[ObjectId], actor: str
) -> Dict[str, Any]:
    sid = _require_society_oid(society_id)
    if await db.staff.find_one(tenant_query(sid, {"emp_code": req.emp_code})):
        raise DuplicateResourceError("Employee code already exists in this society.")
    now = datetime.now(timezone.utc)
    doc = {
        "society_id": sid,
        "emp_code": req.emp_code,
        "full_name": req.full_name.strip(),
        "department": req.department.strip(),
        "role_title": req.role_title.strip(),
        "phone": req.phone.strip(),
        "shift": req.shift.strip(),
        "monthly_salary": to_decimal128(round_currency(req.monthly_salary)),
        "joined_on": req.joined_on.isoformat(),
        "status": "Active",
        "created_at": now,
        "updated_at": now,
    }
    try:
        res = await db.staff.insert_one(doc)
    except DuplicateKeyError:
        raise DuplicateResourceError("Employee code already exists in this society.")
    doc["_id"] = res.inserted_id
    await write_audit_log(db, action="staff.created", entity_type="staff", entity_id=res.inserted_id, actor=actor, society_id=sid)
    return _serialize_staff(doc)


async def update_staff(
    db: AsyncDatabase, staff_id: str, req: StaffUpdateRequest, society_id: Optional[ObjectId], actor: str
) -> Dict[str, Any]:
    sid = _require_society_oid(society_id)
    if not ObjectId.is_valid(staff_id):
        raise LookupError("Staff record not found.")
    st_oid = ObjectId(staff_id)
    if not await db.staff.find_one(tenant_query(sid, {"_id": st_oid})):
        raise LookupError("Staff record not found.")

    updates: Dict[str, Any] = {"updated_at": datetime.now(timezone.utc)}
    if req.full_name is not None:
        updates["full_name"] = req.full_name.strip()
    if req.department is not None:
        updates["department"] = req.department.strip()
    if req.role_title is not None:
        updates["role_title"] = req.role_title.strip()
    if req.phone is not None:
        updates["phone"] = req.phone.strip()
    if req.shift is not None:
        updates["shift"] = req.shift.strip()
    if req.monthly_salary is not None:
        updates["monthly_salary"] = to_decimal128(round_currency(req.monthly_salary))
    if req.status is not None:
        updates["status"] = req.status

    await db.staff.update_one(tenant_query(sid, {"_id": st_oid}), {"$set": updates})
    await write_audit_log(db, action="staff.updated", entity_type="staff", entity_id=st_oid, actor=actor, society_id=sid)
    return await get_staff(db, staff_id, sid)


# ---------------- VENDORS ----------------
async def list_vendors(db: AsyncDatabase, society_id: Optional[ObjectId]) -> List[Dict[str, Any]]:
    sid = _require_society_oid(society_id)
    docs = await db.vendors.find(tenant_query(sid)).sort("name", 1).to_list(length=500)
    return [_serialize_vendor(d) for d in docs]


async def get_vendor(db: AsyncDatabase, vendor_id: str, society_id: Optional[ObjectId]) -> Dict[str, Any]:
    sid = _require_society_oid(society_id)
    if not ObjectId.is_valid(vendor_id):
        raise LookupError("Vendor not found.")
    doc = await db.vendors.find_one(tenant_query(sid, {"_id": ObjectId(vendor_id)}))
    if not doc:
        raise LookupError("Vendor not found.")
    return _serialize_vendor(doc)


async def create_vendor(
    db: AsyncDatabase, req: VendorCreateRequest, society_id: Optional[ObjectId], actor: str
) -> Dict[str, Any]:
    sid = _require_society_oid(society_id)
    clean_name = req.name.strip()
    existing_vendors = await db.vendors.find(tenant_query(sid)).to_list(length=500)
    if any(v.get("name", "").strip().lower() == clean_name.lower() for v in existing_vendors):
        raise DuplicateResourceError("Vendor name already exists in this society.")

    now = datetime.now(timezone.utc)
    doc = {
        "society_id": sid,
        "name": clean_name,
        "service_category": req.service_category.strip(),
        "gstin": req.gstin,
        "pan": req.pan,
        "phone": req.phone.strip(),
        "email": req.email,
        "bank_account_masked": req.bank_account_masked,
        "amc_expiry": req.amc_expiry.isoformat() if req.amc_expiry else None,
        "status": "Active",
        "created_at": now,
        "updated_at": now,
    }
    try:
        res = await db.vendors.insert_one(doc)
    except DuplicateKeyError:
        raise DuplicateResourceError("Vendor name already exists in this society.")
    doc["_id"] = res.inserted_id
    await write_audit_log(db, action="vendor.created", entity_type="vendor", entity_id=res.inserted_id, actor=actor, society_id=sid)
    return _serialize_vendor(doc)


async def update_vendor(
    db: AsyncDatabase, vendor_id: str, req: VendorUpdateRequest, society_id: Optional[ObjectId], actor: str
) -> Dict[str, Any]:
    sid = _require_society_oid(society_id)
    if not ObjectId.is_valid(vendor_id):
        raise LookupError("Vendor not found.")
    vid = ObjectId(vendor_id)
    if not await db.vendors.find_one(tenant_query(sid, {"_id": vid})):
        raise LookupError("Vendor not found.")

    updates: Dict[str, Any] = {"updated_at": datetime.now(timezone.utc)}
    if req.name is not None:
        clean_name = req.name.strip()
        existing_vendors = await db.vendors.find(tenant_query(sid)).to_list(length=500)
        if any(v["_id"] != vid and v.get("name", "").strip().lower() == clean_name.lower() for v in existing_vendors):
            raise DuplicateResourceError("Vendor name already exists in this society.")
        updates["name"] = clean_name
    if req.service_category is not None:
        updates["service_category"] = req.service_category.strip()
    if req.gstin is not None:
        updates["gstin"] = req.gstin
    if req.pan is not None:
        updates["pan"] = req.pan
    if req.phone is not None:
        updates["phone"] = req.phone.strip()
    if req.email is not None:
        updates["email"] = req.email
    if req.bank_account_masked is not None:
        updates["bank_account_masked"] = req.bank_account_masked
    if req.amc_expiry is not None:
        updates["amc_expiry"] = req.amc_expiry.isoformat()
    if req.status is not None:
        updates["status"] = req.status

    await db.vendors.update_one(tenant_query(sid, {"_id": vid}), {"$set": updates})
    await write_audit_log(db, action="vendor.updated", entity_type="vendor", entity_id=vid, actor=actor, society_id=sid)
    return await get_vendor(db, vendor_id, sid)
