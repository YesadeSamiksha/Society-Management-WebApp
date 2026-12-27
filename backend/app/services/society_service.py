from datetime import datetime, timezone
from typing import Any, Dict, List
from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

from app.core.rbac import AuthContext
from app.schemas.society import SocietyCreateRequest, SocietyUpdateRequest


def _serialize_society(doc: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": str(doc["_id"]),
        "code": doc["code"],
        "name": doc["name"],
        "registration_no": doc.get("registration_no"),
        "address": doc.get("address"),
        "city": doc.get("city"),
        "state": doc.get("state"),
        "pincode": doc.get("pincode"),
        "email": doc.get("email"),
        "phone": doc.get("phone"),
        "financial_year_start": doc.get("financial_year_start", "04-01"),
        "status": doc.get("status", "Active"),
        "created_at": doc.get("created_at"),
        "updated_at": doc.get("updated_at"),
    }


async def ensure_default_society(db: AsyncDatabase) -> Dict[str, Any]:
    """Ensure a default society exists for initial single-society bootstrap."""
    existing = await db.societies.find_one({"code": "default"})
    if existing:
        return existing
    now = datetime.now(timezone.utc)
    doc = {
        "code": "default",
        "name": "Default Housing Society",
        "registration_no": None,
        "address": None,
        "city": None,
        "state": None,
        "pincode": None,
        "email": None,
        "phone": None,
        "financial_year_start": "04-01",
        "status": "Active",
        "created_at": now,
        "updated_at": now,
    }
    try:
        res = await db.societies.insert_one(doc)
        doc["_id"] = res.inserted_id
        return doc
    except DuplicateKeyError:
        found = await db.societies.find_one({"code": "default"})
        assert found is not None
        return found


async def create_society(db: AsyncDatabase, req: SocietyCreateRequest) -> Dict[str, Any]:
    if await db.societies.find_one({"code": req.code}):
        raise ValueError("Society code already exists.")
    now = datetime.now(timezone.utc)
    doc = {
        "code": req.code,
        "name": req.name.strip(),
        "registration_no": req.registration_no,
        "address": req.address,
        "city": req.city,
        "state": req.state,
        "pincode": req.pincode,
        "email": req.email,
        "phone": req.phone,
        "financial_year_start": req.financial_year_start,
        "status": "Active",
        "created_at": now,
        "updated_at": now,
    }
    res = await db.societies.insert_one(doc)
    doc["_id"] = res.inserted_id
    return _serialize_society(doc)


async def list_societies(db: AsyncDatabase, auth: AuthContext) -> List[Dict[str, Any]]:
    if auth.is_platform_admin:
        docs = await db.societies.find().sort("name", 1).to_list(length=200)
    elif auth.society_id is not None:
        docs = await db.societies.find({"_id": auth.society_id}).to_list(length=1)
    else:
        docs = []
    return [_serialize_society(d) for d in docs]


async def get_society_by_id(db: AsyncDatabase, society_id: str, auth: AuthContext) -> Dict[str, Any]:
    if not ObjectId.is_valid(society_id):
        raise ValueError("Invalid society id.")
    oid = ObjectId(society_id)
    if not auth.is_platform_admin and auth.society_id != oid:
        raise PermissionError("Cross-society access denied.")
    doc = await db.societies.find_one({"_id": oid})
    if not doc:
        raise LookupError("Society not found.")
    return _serialize_society(doc)


async def update_society(
    db: AsyncDatabase,
    society_id: str,
    req: SocietyUpdateRequest,
    auth: AuthContext,
) -> Dict[str, Any]:
    if not ObjectId.is_valid(society_id):
        raise ValueError("Invalid society id.")
    oid = ObjectId(society_id)
    if not auth.is_platform_admin and auth.society_id != oid:
        raise PermissionError("Cross-society access denied.")
    updates = {k: v for k, v in req.model_dump(exclude_unset=True).items() if v is not None}
    if not updates:
        return await get_society_by_id(db, society_id, auth)
    updates["updated_at"] = datetime.now(timezone.utc)
    res = await db.societies.update_one({"_id": oid}, {"$set": updates})
    if res.matched_count == 0:
        raise LookupError("Society not found.")
    return await get_society_by_id(db, society_id, auth)
