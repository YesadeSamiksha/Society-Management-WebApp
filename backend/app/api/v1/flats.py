from datetime import datetime, timezone
from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException
from pymongo.errors import DuplicateKeyError

from app.core.rbac import AuthContext
from app.core.security import require_permission
from app.db.client import get_db
from app.db.decimal_utils import to_decimal, to_decimal128
from app.db.tenant import tenant_query
from app.schemas.resident import FlatCreate, FlatUpdate, ResidentCreate, ResidentUpdate
from app.services.audit_service import write_audit_log

router = APIRouter(tags=["flats-residents"])


async def _flat_has_history(db, flat_oid: ObjectId, society_id=None) -> tuple[int, int]:
    bills_count = await db.bills.count_documents(tenant_query(society_id, {"flat_id": flat_oid}))
    payments_count = await db.payments.count_documents(tenant_query(society_id, {"flat_id": flat_oid}))
    return bills_count, payments_count


@router.get("/flats")
async def list_flats(
    search: str | None = None,
    auth: AuthContext = Depends(require_permission("flats:read")),
):
    db = get_db()
    docs = await db.flats.find(tenant_query(auth.society_id)).sort("flat_number", 1).to_list(length=500)
    residents = await db.residents.find(tenant_query(auth.society_id, {"is_active": True})).to_list(length=1000)

    primary_by_flat: dict[ObjectId, dict] = {}
    for r in residents:
        fid = r["flat_id"]
        if fid not in primary_by_flat or r.get("is_primary"):
            primary_by_flat[fid] = r

    q = search.strip().lower() if search and search.strip() else None
    results = []
    for d in docs:
        if q and q not in d["flat_number"].lower() and q not in (d.get("area_label") or "").lower():
            continue
        fid = d["_id"]
        res_doc = primary_by_flat.get(fid)
        bills_cnt, pays_cnt = await _flat_has_history(db, fid, auth.society_id)
        results.append({
            "id": str(fid),
            "flat_number": d["flat_number"],
            "wing": d.get("wing"),
            "area_label": d.get("area_label"),
            "unit_area_sqft": str(to_decimal(d.get("unit_area_sqft"))),
            "status": d.get("status", "occupied"),
            "is_active": d.get("is_active", True),
            "associated_resident_id": str(res_doc["_id"]) if res_doc else None,
            "associated_resident_name": res_doc["full_name"] if res_doc else None,
            "has_financial_history": (bills_cnt + pays_cnt) > 0,
            "created_at": d["created_at"],
        })
    return results


@router.get("/flats/{flat_id}")
async def get_flat_detail(
    flat_id: str,
    auth: AuthContext = Depends(require_permission("flats:read")),
):
    db = get_db()
    if not ObjectId.is_valid(flat_id):
        raise HTTPException(status_code=404, detail="Flat not found.")
    flat_oid = ObjectId(flat_id)
    d = await db.flats.find_one(tenant_query(auth.society_id, {"_id": flat_oid}))
    if not d:
        raise HTTPException(status_code=404, detail="Flat not found.")

    residents = await db.residents.find(tenant_query(auth.society_id, {"flat_id": flat_oid})).to_list(length=50)
    bills_cnt, pays_cnt = await _flat_has_history(db, flat_oid, auth.society_id)
    return {
        "id": str(d["_id"]),
        "flat_number": d["flat_number"],
        "wing": d.get("wing"),
        "area_label": d.get("area_label"),
        "unit_area_sqft": str(to_decimal(d.get("unit_area_sqft"))),
        "status": d.get("status", "occupied"),
        "is_active": d.get("is_active", True),
        "bills_count": bills_cnt,
        "payments_count": pays_cnt,
        "has_financial_history": (bills_cnt + pays_cnt) > 0,
        "residents": [
            {
                "id": str(r["_id"]),
                "full_name": r["full_name"],
                "phone": r.get("phone"),
                "email": r.get("email"),
                "resident_type": r.get("resident_type", "owner"),
                "is_primary": r.get("is_primary", True),
                "is_active": r.get("is_active", True),
            }
            for r in residents
        ],
        "created_at": d["created_at"],
    }


@router.post("/flats", status_code=201)
async def create_flat(
    payload: FlatCreate,
    auth: AuthContext = Depends(require_permission("flats:write")),
):
    db = get_db()
    if await db.flats.find_one(tenant_query(auth.society_id, {"flat_number": payload.flat_number})):
        raise HTTPException(status_code=409, detail="Flat number already exists.")
    now = datetime.now(timezone.utc)
    doc = {
        "flat_number": payload.flat_number,
        "wing": payload.wing,
        "area_label": payload.area_label,
        "unit_area_sqft": to_decimal128(payload.unit_area_sqft),
        "status": payload.status,
        "is_active": payload.is_active,
        "created_at": now,
        "updated_at": now,
    }
    if auth.society_id is not None:
        doc["society_id"] = auth.society_id
    try:
        res = await db.flats.insert_one(doc)
    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail="Flat number already exists.")

    await write_audit_log(
        db,
        action="flat.created",
        entity_type="flat",
        entity_id=res.inserted_id,
        metadata={"flat_id": res.inserted_id},
        actor=auth.username,
        society_id=auth.society_id,
    )
    return {"id": str(res.inserted_id), "flat_number": doc["flat_number"]}


@router.patch("/flats/{flat_id}")
async def update_flat(
    flat_id: str,
    payload: FlatUpdate,
    auth: AuthContext = Depends(require_permission("flats:write")),
):
    db = get_db()
    if not ObjectId.is_valid(flat_id):
        raise HTTPException(status_code=404, detail="Flat not found.")
    flat_oid = ObjectId(flat_id)
    existing = await db.flats.find_one(tenant_query(auth.society_id, {"_id": flat_oid}))
    if not existing:
        raise HTTPException(status_code=404, detail="Flat not found.")

    bills_cnt, pays_cnt = await _flat_has_history(db, flat_oid, auth.society_id)
    has_history = (bills_cnt + pays_cnt) > 0

    if payload.flat_number is not None and payload.flat_number != existing["flat_number"]:
        if has_history:
            raise HTTPException(
                status_code=409,
                detail="Cannot rename flat_number because historical bills or payments exist for this flat.",
            )
        dup = await db.flats.find_one(tenant_query(auth.society_id, {"flat_number": payload.flat_number}))
        if dup and dup["_id"] != flat_oid:
            raise HTTPException(status_code=409, detail="Flat number already exists.")

    updates: dict = {"updated_at": datetime.now(timezone.utc)}
    if payload.flat_number is not None:
        updates["flat_number"] = payload.flat_number
    if payload.wing is not None:
        updates["wing"] = payload.wing
    if payload.area_label is not None:
        updates["area_label"] = payload.area_label
    if payload.unit_area_sqft is not None:
        updates["unit_area_sqft"] = to_decimal128(payload.unit_area_sqft)
    if payload.status is not None:
        updates["status"] = payload.status
    if payload.is_active is not None:
        updates["is_active"] = payload.is_active

    await db.flats.update_one(tenant_query(auth.society_id, {"_id": flat_oid}), {"$set": updates})
    await write_audit_log(
        db,
        action="flat.updated",
        entity_type="flat",
        entity_id=flat_oid,
        metadata={"flat_id": flat_oid},
        actor=auth.username,
        society_id=auth.society_id,
    )
    return {"id": flat_id, "updated": True}


@router.get("/residents")
async def list_residents(
    flat_id: str | None = None,
    search: str | None = None,
    auth: AuthContext = Depends(require_permission("residents:read")),
):
    db = get_db()
    base = {"flat_id": ObjectId(flat_id)} if flat_id and ObjectId.is_valid(flat_id) else {}
    docs = await db.residents.find(tenant_query(auth.society_id, base)).to_list(length=1000)
    flats_by_id = {f["_id"]: f for f in await db.flats.find(tenant_query(auth.society_id)).to_list(length=500)}

    q = search.strip().lower() if search and search.strip() else None
    results = []
    for d in docs:
        flat = flats_by_id.get(d["flat_id"], {})
        flat_num = flat.get("flat_number", "")
        if q and (
            q not in d["full_name"].lower()
            and q not in flat_num.lower()
            and q not in (d.get("phone") or "").lower()
            and q not in (d.get("email") or "").lower()
        ):
            continue
        bills_cnt = await db.bills.count_documents({"resident_id": d["_id"]})
        results.append({
            "id": str(d["_id"]),
            "flat_id": str(d["flat_id"]),
            "flat_number": flat_num,
            "full_name": d["full_name"],
            "phone": d.get("phone"),
            "email": d.get("email"),
            "resident_type": d.get("resident_type", "owner"),
            "is_primary": d.get("is_primary", True),
            "is_active": d.get("is_active", True),
            "has_financial_history": bills_cnt > 0,
            "created_at": d["created_at"],
        })
    return results


@router.get("/residents/{resident_id}")
async def get_resident_detail(
    resident_id: str,
    auth: AuthContext = Depends(require_permission("residents:read")),
):
    db = get_db()
    if not ObjectId.is_valid(resident_id):
        raise HTTPException(status_code=404, detail="Resident not found.")
    res_oid = ObjectId(resident_id)
    d = await db.residents.find_one(tenant_query(auth.society_id, {"_id": res_oid}))
    if not d:
        raise HTTPException(status_code=404, detail="Resident not found.")

    flat = await db.flats.find_one(tenant_query(auth.society_id, {"_id": d["flat_id"]}))
    bills_cnt = await db.bills.count_documents({"resident_id": res_oid})
    return {
        "id": str(d["_id"]),
        "flat_id": str(d["flat_id"]),
        "flat_number": flat["flat_number"] if flat else "",
        "full_name": d["full_name"],
        "phone": d.get("phone"),
        "email": d.get("email"),
        "resident_type": d.get("resident_type", "owner"),
        "is_primary": d.get("is_primary", True),
        "is_active": d.get("is_active", True),
        "bills_count": bills_cnt,
        "has_financial_history": bills_cnt > 0,
        "created_at": d["created_at"],
    }


@router.post("/residents", status_code=201)
async def create_resident(
    payload: ResidentCreate,
    auth: AuthContext = Depends(require_permission("residents:write")),
):
    db = get_db()
    now = datetime.now(timezone.utc)
    flat_oid = ObjectId(payload.flat_id)
    if not await db.flats.find_one(tenant_query(auth.society_id, {"_id": flat_oid})):
        raise HTTPException(status_code=404, detail="Flat not found.")
    doc = {
        "flat_id": flat_oid,
        "full_name": payload.full_name,
        "phone": payload.phone,
        "email": payload.email,
        "resident_type": payload.resident_type,
        "is_primary": payload.is_primary,
        "is_active": payload.is_active,
        "created_at": now,
        "updated_at": now,
    }
    if auth.society_id is not None:
        doc["society_id"] = auth.society_id
    res = await db.residents.insert_one(doc)
    await write_audit_log(
        db,
        action="resident.created",
        entity_type="resident",
        entity_id=res.inserted_id,
        metadata={"flat_id": flat_oid},
        actor=auth.username,
        society_id=auth.society_id,
    )
    return {"id": str(res.inserted_id), "flat_id": payload.flat_id}


@router.patch("/residents/{resident_id}")
async def update_resident(
    resident_id: str,
    payload: ResidentUpdate,
    auth: AuthContext = Depends(require_permission("residents:write")),
):
    db = get_db()
    if not ObjectId.is_valid(resident_id):
        raise HTTPException(status_code=404, detail="Resident not found.")
    res_oid = ObjectId(resident_id)
    existing = await db.residents.find_one(tenant_query(auth.society_id, {"_id": res_oid}))
    if not existing:
        raise HTTPException(status_code=404, detail="Resident not found.")

    if payload.flat_id is not None and ObjectId(payload.flat_id) != existing["flat_id"]:
        bills_cnt = await db.bills.count_documents({"resident_id": res_oid})
        if bills_cnt > 0:
            raise HTTPException(
                status_code=409,
                detail="Cannot reassign flat_id because historical bills exist for this resident.",
            )
        if not await db.flats.find_one(tenant_query(auth.society_id, {"_id": ObjectId(payload.flat_id)})):
            raise HTTPException(status_code=404, detail="Target flat not found.")

    updates: dict = {"updated_at": datetime.now(timezone.utc)}
    if payload.flat_id is not None:
        updates["flat_id"] = ObjectId(payload.flat_id)
    if payload.full_name is not None:
        updates["full_name"] = payload.full_name
    if payload.phone is not None:
        updates["phone"] = payload.phone
    if payload.email is not None:
        updates["email"] = payload.email
    if payload.resident_type is not None:
        updates["resident_type"] = payload.resident_type
    if payload.is_primary is not None:
        updates["is_primary"] = payload.is_primary
    if payload.is_active is not None:
        updates["is_active"] = payload.is_active

    await db.residents.update_one(tenant_query(auth.society_id, {"_id": res_oid}), {"$set": updates})
    await write_audit_log(
        db,
        action="resident.updated",
        entity_type="resident",
        entity_id=res_oid,
        metadata={"flat_id": updates.get("flat_id", existing["flat_id"])},
        actor=auth.username,
        society_id=auth.society_id,
    )
    return {"id": resident_id, "updated": True}
