from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional
from bson import ObjectId
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

from app.db.decimal_utils import round_currency, to_decimal, to_decimal128
from app.db.tenant import tenant_query
from app.schemas.maintenance_config import (
    MaintenanceConfigCreateRequest,
    MaintenanceConfigUpdateRequest,
)
from app.services.audit_service import write_audit_log
from app.services.society_structure_service import DuplicateResourceError


def _require_society_oid(society_id: Optional[ObjectId]) -> ObjectId:
    if society_id is None:
        raise PermissionError("Society context is required.")
    return society_id


def _date_str(val: Any) -> Optional[str]:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.date().isoformat()
    if isinstance(val, date):
        return val.isoformat()
    return str(val)


def _serialize_config(d: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": str(d["_id"]),
        "society_id": str(d["society_id"]),
        "code": d["code"],
        "name": d["name"],
        "description": d.get("description"),
        "charge_category": d["charge_category"],
        "calculation_method": d["calculation_method"],
        "rate": str(round_currency(to_decimal(d["rate"]))),
        "base_charge_code": d.get("base_charge_code"),
        "tax_classification": d["tax_classification"],
        "gst_rate": str(round_currency(to_decimal(d["gst_rate"]))) if d.get("gst_rate") is not None else None,
        "effective_from": _date_str(d["effective_from"]) or "",
        "effective_to": _date_str(d.get("effective_to")),
        "is_active": d.get("is_active", True),
        "version": int(d.get("version", 1)),
        "created_at": d.get("created_at"),
        "created_by": d.get("created_by"),
        "updated_at": d.get("updated_at"),
        "updated_by": d.get("updated_by"),
    }


async def list_charge_heads(
    db: AsyncDatabase,
    society_id: Optional[ObjectId],
    *,
    active_only: Optional[bool] = None,
) -> List[Dict[str, Any]]:
    sid = _require_society_oid(society_id)
    extra: Dict[str, Any] = {}
    if active_only is not None:
        extra["is_active"] = active_only
    docs = await db.maintenance_configs.find(tenant_query(sid, extra)).sort("code", 1).to_list(length=500)
    return [_serialize_config(d) for d in docs]


async def get_charge_head(
    db: AsyncDatabase,
    head_id: str,
    society_id: Optional[ObjectId],
) -> Dict[str, Any]:
    sid = _require_society_oid(society_id)
    if not ObjectId.is_valid(head_id):
        raise LookupError("Charge head configuration not found.")
    doc = await db.maintenance_configs.find_one(tenant_query(sid, {"_id": ObjectId(head_id)}))
    if not doc:
        raise LookupError("Charge head configuration not found.")
    return _serialize_config(doc)


async def create_charge_head(
    db: AsyncDatabase,
    req: MaintenanceConfigCreateRequest,
    society_id: Optional[ObjectId],
    actor: str,
) -> Dict[str, Any]:
    sid = _require_society_oid(society_id)
    if await db.maintenance_configs.find_one(tenant_query(sid, {"code": req.code})):
        raise DuplicateResourceError("Charge head code already exists in this society.")

    if req.calculation_method == "percentage_of_base" and req.base_charge_code:
        base_doc = await db.maintenance_configs.find_one(tenant_query(sid, {"code": req.base_charge_code}))
        if not base_doc:
            raise ValueError(f"Base charge head '{req.base_charge_code}' does not exist in this society.")

    now = datetime.now(timezone.utc)
    doc = {
        "society_id": sid,
        "code": req.code,
        "name": req.name.strip(),
        "description": req.description.strip() if req.description else None,
        "charge_category": req.charge_category,
        "calculation_method": req.calculation_method,
        "rate": to_decimal128(round_currency(req.rate)),
        "base_charge_code": req.base_charge_code,
        "tax_classification": req.tax_classification,
        "gst_rate": to_decimal128(round_currency(req.gst_rate)) if req.gst_rate is not None else None,
        "effective_from": req.effective_from.isoformat(),
        "effective_to": req.effective_to.isoformat() if req.effective_to else None,
        "is_active": req.is_active,
        "version": 1,
        "created_at": now,
        "created_by": actor,
        "updated_at": now,
        "updated_by": actor,
    }
    try:
        res = await db.maintenance_configs.insert_one(doc)
    except DuplicateKeyError:
        raise DuplicateResourceError("Charge head code already exists in this society.")
    doc["_id"] = res.inserted_id
    await write_audit_log(
        db,
        action="maintenance_config.created",
        entity_type="maintenance_config",
        entity_id=res.inserted_id,
        actor=actor,
        society_id=sid,
    )
    return _serialize_config(doc)


async def update_charge_head(
    db: AsyncDatabase,
    head_id: str,
    req: MaintenanceConfigUpdateRequest,
    society_id: Optional[ObjectId],
    actor: str,
) -> Dict[str, Any]:
    sid = _require_society_oid(society_id)
    if not ObjectId.is_valid(head_id):
        raise LookupError("Charge head configuration not found.")
    hid = ObjectId(head_id)
    existing = await db.maintenance_configs.find_one(tenant_query(sid, {"_id": hid}))
    if not existing:
        raise LookupError("Charge head configuration not found.")

    eff_from_str = req.effective_from.isoformat() if req.effective_from is not None else existing["effective_from"]
    eff_to_str = req.effective_to.isoformat() if req.effective_to is not None else existing.get("effective_to")
    if eff_to_str is not None and eff_to_str < eff_from_str:
        raise ValueError("effective_to must be on or after effective_from.")

    method = req.calculation_method if req.calculation_method is not None else existing["calculation_method"]
    rate_val = req.rate if req.rate is not None else to_decimal(existing["rate"])
    base_code = req.base_charge_code if req.base_charge_code is not None else existing.get("base_charge_code")
    if method == "percentage_of_base":
        if not base_code:
            raise ValueError("base_charge_code is required for percentage_of_base calculation.")
        if base_code == existing["code"]:
            raise ValueError("base_charge_code cannot reference itself.")
        if rate_val > Decimal("100.00"):
            raise ValueError("Percentage rate cannot exceed 100.00.")
        if not await db.maintenance_configs.find_one(tenant_query(sid, {"code": base_code})):
            raise ValueError(f"Base charge head '{base_code}' does not exist in this society.")
    else:
        base_code = None

    tax_cls = req.tax_classification if req.tax_classification is not None else existing["tax_classification"]
    gst_val = req.gst_rate if req.gst_rate is not None else (
        to_decimal(existing["gst_rate"]) if existing.get("gst_rate") is not None else None
    )
    if tax_cls == "taxable":
        if gst_val is None:
            raise ValueError("gst_rate must be explicitly configured when tax_classification is taxable.")
    elif gst_val is not None and gst_val != Decimal("0.00"):
        if req.tax_classification is not None and req.gst_rate is None:
            gst_val = None
        else:
            raise ValueError("gst_rate must be omitted or 0 when tax_classification is not taxable.")

    updates: Dict[str, Any] = {
        "calculation_method": method,
        "rate": to_decimal128(round_currency(rate_val)),
        "base_charge_code": base_code,
        "tax_classification": tax_cls,
        "gst_rate": to_decimal128(round_currency(gst_val)) if gst_val is not None else None,
        "effective_from": eff_from_str,
        "effective_to": eff_to_str,
        "updated_at": datetime.now(timezone.utc),
        "updated_by": actor,
    }
    if req.name is not None:
        updates["name"] = req.name.strip()
    if req.description is not None:
        updates["description"] = req.description.strip()
    if req.charge_category is not None:
        updates["charge_category"] = req.charge_category
    if req.is_active is not None:
        updates["is_active"] = req.is_active

    await db.maintenance_configs.update_one(
        tenant_query(sid, {"_id": hid}),
        {"$set": updates, "$inc": {"version": 1}},
    )
    await write_audit_log(
        db,
        action="maintenance_config.updated",
        entity_type="maintenance_config",
        entity_id=hid,
        actor=actor,
        society_id=sid,
    )
    return await get_charge_head(db, head_id, sid)


async def set_charge_head_active(
    db: AsyncDatabase,
    head_id: str,
    is_active: bool,
    society_id: Optional[ObjectId],
    actor: str,
) -> Dict[str, Any]:
    sid = _require_society_oid(society_id)
    if not ObjectId.is_valid(head_id):
        raise LookupError("Charge head configuration not found.")
    hid = ObjectId(head_id)
    res = await db.maintenance_configs.update_one(
        tenant_query(sid, {"_id": hid}),
        {
            "$set": {"is_active": is_active, "updated_at": datetime.now(timezone.utc), "updated_by": actor},
            "$inc": {"version": 1},
        },
    )
    if res.matched_count == 0:
        raise LookupError("Charge head configuration not found.")
    await write_audit_log(
        db,
        action="maintenance_config.status_changed",
        entity_type="maintenance_config",
        entity_id=hid,
        metadata={"status": "active" if is_active else "inactive"},
        actor=actor,
        society_id=sid,
    )
    return await get_charge_head(db, head_id, sid)


async def compute_configured_line_items(
    db: AsyncDatabase,
    society_id: Optional[ObjectId],
    flat: Dict[str, Any],
    as_of_date: date,
    charge_codes: Optional[List[str]] = None,
    session: Optional[AsyncClientSession] = None,
) -> List[Dict[str, Any]]:
    """
    Compute snapshot line items from active society maintenance_configs valid on as_of_date.
    Raises ValueError if no matching configuration exists or a required base/tax policy is missing.
    """
    sid = _require_society_oid(society_id)
    as_of_str = as_of_date.isoformat()
    configs = await db.maintenance_configs.find(
        tenant_query(sid, {"is_active": True}),
        session=session,
    ).to_list(length=500)

    applicable = []
    wanted = {c.strip().upper() for c in charge_codes} if charge_codes else None
    for cfg in configs:
        eff_from = str(cfg.get("effective_from", ""))
        eff_to = cfg.get("effective_to")
        if eff_from > as_of_str:
            continue
        if eff_to is not None and str(eff_to) < as_of_str:
            continue
        if wanted is not None and cfg["code"] not in wanted:
            continue
        applicable.append(cfg)

    if not applicable:
        raise ValueError("No active maintenance charge head configuration found for this society and billing date.")

    area_sqft = to_decimal(flat.get("unit_area_sqft", "0.00"))
    base_amounts: Dict[str, Decimal] = {}
    snapshots: List[Dict[str, Any]] = []

    # First pass: non-percentage methods
    deferred_pct: List[Dict[str, Any]] = []
    for cfg in applicable:
        method = cfg["calculation_method"]
        if method == "percentage_of_base":
            deferred_pct.append(cfg)
            continue
        rate = to_decimal(cfg["rate"])
        if method in ("fixed_amount", "per_flat"):
            base_amt = round_currency(rate)
        elif method == "per_sqft":
            base_amt = round_currency(rate * area_sqft)
        else:
            raise ValueError(f"Unsupported calculation_method: {method}")
        base_amounts[cfg["code"]] = base_amt
        snapshots.append(_build_snapshot_line_item(cfg, base_amt))

    # Second pass: percentage_of_base
    for cfg in deferred_pct:
        base_code = cfg.get("base_charge_code")
        if not base_code or base_code not in base_amounts:
            raise ValueError(
                f"Configured charge '{cfg['code']}' requires active base charge '{base_code}' on {as_of_str}."
            )
        rate = to_decimal(cfg["rate"])
        base_amt = round_currency((base_amounts[base_code] * rate) / Decimal("100.00"))
        base_amounts[cfg["code"]] = base_amt
        snapshots.append(_build_snapshot_line_item(cfg, base_amt))

    return snapshots


def _build_snapshot_line_item(cfg: Dict[str, Any], base_amt: Decimal) -> Dict[str, Any]:
    tax_cls = cfg["tax_classification"]
    gst_rate = to_decimal(cfg["gst_rate"]) if cfg.get("gst_rate") is not None else None
    gst_amt = Decimal("0.00")
    if tax_cls == "taxable":
        if gst_rate is None:
            raise ValueError(f"Charge head '{cfg['code']}' is taxable but has no gst_rate configured.")
        gst_amt = round_currency((base_amt * gst_rate) / Decimal("100.00"))
    total_amt = round_currency(base_amt + gst_amt)

    return {
        "code": cfg["code"],
        "description": cfg["name"],
        "amount": to_decimal128(total_amt),
        "base_amount": to_decimal128(base_amt),
        "gst_amount": to_decimal128(gst_amt),
        "calculation_method": cfg["calculation_method"],
        "configured_rate": cfg["rate"],
        "tax_classification": tax_cls,
        "gst_rate": cfg.get("gst_rate"),
        "config_version": int(cfg.get("version", 1)),
    }
