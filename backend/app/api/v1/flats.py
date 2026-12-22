from datetime import datetime, timezone
from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException
from pymongo.errors import DuplicateKeyError

from app.core.security import get_current_admin
from app.db.client import get_db
from app.db.decimal_utils import to_decimal, to_decimal128
from app.schemas.resident import FlatCreate, ResidentCreate

router = APIRouter(tags=["flats-residents"], dependencies=[Depends(get_current_admin)])


@router.get("/flats")
async def list_flats():
    db = get_db()
    docs = await db.flats.find().sort("flat_number", 1).to_list(length=500)
    return [
        {
            "id": str(d["_id"]),
            "flat_number": d["flat_number"],
            "wing": d.get("wing"),
            "area_label": d.get("area_label"),
            "unit_area_sqft": str(to_decimal(d.get("unit_area_sqft"))),
            "status": d.get("status", "occupied"),
            "created_at": d["created_at"],
        }
        for d in docs
    ]


@router.post("/flats", status_code=201)
async def create_flat(payload: FlatCreate):
    db = get_db()
    now = datetime.now(timezone.utc)
    doc = {
        "flat_number": payload.flat_number.strip(),
        "wing": payload.wing,
        "area_label": payload.area_label,
        "unit_area_sqft": to_decimal128(payload.unit_area_sqft),
        "status": payload.status,
        "created_at": now,
        "updated_at": now,
    }
    try:
        res = await db.flats.insert_one(doc)
    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail="Flat number already exists.")
    return {"id": str(res.inserted_id), "flat_number": doc["flat_number"]}


@router.get("/residents")
async def list_residents(flat_id: str | None = None):
    db = get_db()
    query = {"flat_id": ObjectId(flat_id)} if flat_id and ObjectId.is_valid(flat_id) else {}
    docs = await db.residents.find(query).to_list(length=1000)
    return [
        {
            "id": str(d["_id"]),
            "flat_id": str(d["flat_id"]),
            "full_name": d["full_name"],
            "phone": d.get("phone"),
            "email": d.get("email"),
            "resident_type": d.get("resident_type", "owner"),
            "is_primary": d.get("is_primary", True),
            "is_active": d.get("is_active", True),
            "created_at": d["created_at"],
        }
        for d in docs
    ]


@router.post("/residents", status_code=201)
async def create_resident(payload: ResidentCreate):
    db = get_db()
    now = datetime.now(timezone.utc)
    flat_oid = ObjectId(payload.flat_id)
    if not await db.flats.find_one({"_id": flat_oid}):
        raise HTTPException(status_code=404, detail="Flat not found.")
    doc = {
        "flat_id": flat_oid,
        "full_name": payload.full_name.strip(),
        "phone": payload.phone,
        "email": payload.email,
        "resident_type": payload.resident_type,
        "is_primary": payload.is_primary,
        "is_active": payload.is_active,
        "created_at": now,
        "updated_at": now,
    }
    res = await db.residents.insert_one(doc)
    return {"id": str(res.inserted_id), "flat_id": payload.flat_id}
