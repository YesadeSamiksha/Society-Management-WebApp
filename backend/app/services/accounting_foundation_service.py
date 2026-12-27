from datetime import date, datetime, time, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional
from bson import ObjectId
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

from app.db.decimal_utils import round_currency, to_decimal, to_decimal128
from app.db.tenant import tenant_query
from app.db.tx_utils import run_in_transaction
from app.schemas.accounting import (
    AccountCreateRequest,
    AccountingMappingBulkUpdateRequest,
    AccountingPeriodCreateRequest,
    AccountingPeriodUpdateRequest,
    AccountUpdateRequest,
    BankAccountCreateRequest,
    BankAccountUpdateRequest,
    MakerCheckerConfig,
    OpeningBalanceDraftRequest,
    SocietyAccountingConfigUpdateRequest,
    TaxConfigMetadata,
)
from app.services.audit_service import write_audit_log
from app.services.society_structure_service import DuplicateResourceError

MANDATORY_MAPPING_KEYS = (
    "maintenance_income",
    "interest_income",
    "member_receivables_control",
    "advance_credit_liability",
    "cash",
    "bank",
    "vendor_payable",
)

EXPECTED_ACCOUNT_GROUP_BY_EVENT = {
    "maintenance_income": "Income",
    "interest_income": "Income",
    "member_receivables_control": "Asset",
    "advance_credit_liability": "Liability",
    "cash": "Asset",
    "bank": "Asset",
    "vendor_payable": "Liability",
    "expense_general": "Expense",
    "tax_payable": "Liability",
    "input_tax_credit": "Asset",
}

DEFAULT_CONTROL_ACCOUNTS = (
    {
        "code": "CTRL-AR-MEM",
        "name": "Member Receivables Control",
        "account_group": "Asset",
        "account_type": "Control Account",
        "normal_balance": "Debit",
        "control_role": "member_receivables_control",
        "description": "Protected system control account for member maintenance & interest receivables.",
    },
    {
        "code": "CTRL-LIAB-ADV",
        "name": "Advance Credit Liability",
        "account_group": "Liability",
        "account_type": "Control Account",
        "normal_balance": "Credit",
        "control_role": "advance_credit_liability",
        "description": "Protected system control account for unapplied member advance credits.",
    },
    {
        "code": "CTRL-CASH",
        "name": "Cash Control",
        "account_group": "Asset",
        "account_type": "Cash",
        "normal_balance": "Debit",
        "control_role": "cash",
        "description": "Protected system control account for cash-in-hand.",
    },
    {
        "code": "CTRL-BANK",
        "name": "Bank Control",
        "account_group": "Asset",
        "account_type": "Bank",
        "normal_balance": "Debit",
        "control_role": "bank",
        "description": "Protected system control account for society bank balances.",
    },
    {
        "code": "CTRL-TAX-PAY",
        "name": "Tax Payable",
        "account_group": "Liability",
        "account_type": "Tax Liability",
        "normal_balance": "Credit",
        "control_role": "tax_payable",
        "description": "Protected system control account for statutory tax liabilities when enabled.",
    },
    {
        "code": "CTRL-ITC",
        "name": "Input Tax Credit",
        "account_group": "Asset",
        "account_type": "Tax Asset",
        "normal_balance": "Debit",
        "control_role": "input_tax_credit",
        "description": "Protected system control account for eligible input tax credit when enabled.",
    },
)


def _require_society(society_id: Optional[ObjectId]) -> ObjectId:
    if society_id is None:
        raise PermissionError("Society context is required.")
    return society_id


def _parse_oid(val: str, label: str = "ID") -> ObjectId:
    if not ObjectId.is_valid(val):
        raise ValueError(f"Invalid {label}.")
    return ObjectId(val)


def _to_utc_dt(d: Optional[date]) -> Optional[datetime]:
    if d is None:
        return None
    return datetime.combine(d, time.min, tzinfo=timezone.utc)


def _to_date(v: Any) -> Optional[date]:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, str):
        return date.fromisoformat(v[:10])
    return None


def _mask_account_number(raw: str) -> str:
    digits = "".join(ch for ch in raw.strip() if ch.isalnum())
    if len(digits) <= 4:
        return "XXXX"
    return ("X" * (len(digits) - 4)) + digits[-4:]


# ---------------- CHART OF ACCOUNTS ----------------

async def _validate_parent_account(
    db: AsyncDatabase,
    soc_id: ObjectId,
    parent_id_str: Optional[str],
    account_group: str,
    self_id: Optional[ObjectId] = None,
) -> Optional[ObjectId]:
    if not parent_id_str:
        return None
    parent_oid = _parse_oid(parent_id_str, "parent_account_id")
    if self_id is not None and parent_oid == self_id:
        raise ValueError("An account cannot be its own parent.")

    parent = await db.chart_of_accounts.find_one(tenant_query(soc_id, {"_id": parent_oid}))
    if not parent:
        raise ValueError("Parent account not found in this society.")
    if not parent.get("is_active", True):
        raise ValueError("Parent account must be active.")
    if parent.get("account_group") != account_group:
        raise ValueError("Parent account must belong to the same account_group.")

    # Detect circular hierarchy by walking ancestors
    visited = {self_id} if self_id else set()
    curr = parent
    while curr is not None:
        cid = curr["_id"]
        if cid in visited:
            raise ValueError("Circular account hierarchy is not allowed.")
        visited.add(cid)
        next_pid = curr.get("parent_account_id")
        if next_pid is None:
            break
        curr = await db.chart_of_accounts.find_one(tenant_query(soc_id, {"_id": next_pid}))
    return parent_oid


async def list_accounts(
    db: AsyncDatabase,
    society_id: Optional[ObjectId],
    *,
    account_group: Optional[str] = None,
    active_only: Optional[bool] = None,
) -> List[dict]:
    soc_id = _require_society(society_id)
    extra: Dict[str, Any] = {}
    if account_group:
        extra["account_group"] = account_group
    if active_only is not None:
        extra["is_active"] = active_only
    docs = await db.chart_of_accounts.find(tenant_query(soc_id, extra)).sort("code", 1).to_list(length=1000)
    return [_serialize_account(d) for d in docs]


async def get_account(db: AsyncDatabase, society_id: Optional[ObjectId], account_id: str) -> dict:
    soc_id = _require_society(society_id)
    oid = _parse_oid(account_id, "account_id")
    doc = await db.chart_of_accounts.find_one(tenant_query(soc_id, {"_id": oid}))
    if not doc:
        raise LookupError("Account not found.")
    return _serialize_account(doc)


async def create_account(
    db: AsyncDatabase,
    society_id: Optional[ObjectId],
    req: AccountCreateRequest,
    actor: str = "admin",
) -> dict:
    soc_id = _require_society(society_id)
    if req.control_role is not None:
        existing_ctrl = await db.chart_of_accounts.find_one(
            tenant_query(soc_id, {"control_role": req.control_role})
        )
        if existing_ctrl:
            raise DuplicateResourceError(
                f"A system control account for '{req.control_role}' already exists in this society."
            )

    parent_oid = await _validate_parent_account(db, soc_id, req.parent_account_id, req.account_group)
    now = datetime.now(timezone.utc)
    doc = {
        "society_id": soc_id,
        "code": req.code,
        "name": req.name.strip(),
        "account_group": req.account_group,
        "account_type": req.account_type.strip(),
        "normal_balance": req.normal_balance,
        "parent_account_id": parent_oid,
        "description": req.description.strip() if req.description else None,
        "is_active": True,
        "is_system_account": req.is_system_account,
        "is_protected_control": req.is_protected_control,
        "control_role": req.control_role,
        "created_by": actor,
        "updated_by": actor,
        "created_at": now,
        "updated_at": now,
    }
    try:
        res = await db.chart_of_accounts.insert_one(doc)
    except DuplicateKeyError:
        raise DuplicateResourceError(f"Account code '{req.code}' already exists in this society.")
    doc["_id"] = res.inserted_id
    await write_audit_log(
        db,
        action="accounting.coa.created",
        entity_type="chart_of_accounts",
        entity_id=res.inserted_id,
        actor=actor,
        metadata={"code": doc["code"], "account_group": doc["account_group"]},
        society_id=soc_id,
    )
    return _serialize_account(doc)


async def seed_system_control_accounts(
    db: AsyncDatabase,
    society_id: Optional[ObjectId],
    actor: str = "admin",
) -> List[dict]:
    soc_id = _require_society(society_id)
    results: List[dict] = []
    for tpl in DEFAULT_CONTROL_ACCOUNTS:
        existing = await db.chart_of_accounts.find_one(
            tenant_query(soc_id, {"control_role": tpl["control_role"]})
        )
        if existing:
            results.append(_serialize_account(existing))
            continue
        created = await create_account(
            db,
            soc_id,
            AccountCreateRequest(
                code=tpl["code"],
                name=tpl["name"],
                account_group=tpl["account_group"],
                account_type=tpl["account_type"],
                normal_balance=tpl["normal_balance"],
                description=tpl["description"],
                is_system_account=True,
                is_protected_control=True,
                control_role=tpl["control_role"],
            ),
            actor=actor,
        )
        results.append(created)
    return results


async def update_account(
    db: AsyncDatabase,
    society_id: Optional[ObjectId],
    account_id: str,
    req: AccountUpdateRequest,
    actor: str = "admin",
) -> dict:
    soc_id = _require_society(society_id)
    oid = _parse_oid(account_id, "account_id")
    existing = await db.chart_of_accounts.find_one(tenant_query(soc_id, {"_id": oid}))
    if not existing:
        raise LookupError("Account not found.")

    if req.is_active is False:
        if existing.get("is_protected_control") or existing.get("is_system_account"):
            raise ValueError("Protected or system accounts cannot be deactivated.")
        active_mapping = await db.society_accounting_mappings.find_one(
            tenant_query(soc_id, {"coa_account_id": oid})
        )
        if active_mapping:
            raise ValueError("Cannot deactivate an account referenced by active accounting mappings.")
        active_child = await db.chart_of_accounts.find_one(
            tenant_query(soc_id, {"parent_account_id": oid, "is_active": True})
        )
        if active_child:
            raise ValueError("Cannot deactivate an account with active child accounts.")

    updates: Dict[str, Any] = {"updated_by": actor, "updated_at": datetime.now(timezone.utc)}
    if req.name is not None:
        updates["name"] = req.name.strip()
    if req.account_type is not None:
        updates["account_type"] = req.account_type.strip()
    if req.description is not None:
        updates["description"] = req.description.strip() or None
    if req.is_active is not None:
        updates["is_active"] = req.is_active
    if req.clear_parent_account:
        updates["parent_account_id"] = None
    elif req.parent_account_id is not None:
        updates["parent_account_id"] = await _validate_parent_account(
            db, soc_id, req.parent_account_id, existing["account_group"], self_id=oid
        )

    await db.chart_of_accounts.update_one(tenant_query(soc_id, {"_id": oid}), {"$set": updates})
    updated = await db.chart_of_accounts.find_one(tenant_query(soc_id, {"_id": oid}))
    await write_audit_log(
        db,
        action="accounting.coa.updated",
        entity_type="chart_of_accounts",
        entity_id=oid,
        actor=actor,
        metadata={"code": existing["code"]},
        society_id=soc_id,
    )
    return _serialize_account(updated)


def _serialize_account(d: dict) -> dict:
    return {
        "id": str(d["_id"]),
        "society_id": str(d["society_id"]),
        "code": d["code"],
        "name": d["name"],
        "account_group": d["account_group"],
        "account_type": d["account_type"],
        "normal_balance": d["normal_balance"],
        "parent_account_id": str(d["parent_account_id"]) if d.get("parent_account_id") else None,
        "description": d.get("description"),
        "is_active": bool(d.get("is_active", True)),
        "is_system_account": bool(d.get("is_system_account", False)),
        "is_protected_control": bool(d.get("is_protected_control", False)),
        "control_role": d.get("control_role"),
        "created_by": d.get("created_by"),
        "updated_by": d.get("updated_by"),
        "created_at": d["created_at"],
        "updated_at": d["updated_at"],
    }


# ---------------- ACCOUNTING PERIODS ----------------

async def _check_period_overlap(
    db: AsyncDatabase,
    soc_id: ObjectId,
    start_dt: datetime,
    end_dt: datetime,
    exclude_id: Optional[ObjectId] = None,
) -> None:
    query = tenant_query(
        soc_id,
        {"start_date": {"$lte": end_dt}, "end_date": {"$gte": start_dt}},
    )
    if exclude_id is not None:
        query["_id"] = {"$ne": exclude_id}
    overlap = await db.accounting_periods.find_one(query)
    if overlap:
        raise ValueError(f"Accounting period overlaps with existing financial year '{overlap['financial_year']}'.")


async def list_periods(db: AsyncDatabase, society_id: Optional[ObjectId]) -> List[dict]:
    soc_id = _require_society(society_id)
    docs = await db.accounting_periods.find(tenant_query(soc_id)).sort("start_date", 1).to_list(length=200)
    return [_serialize_period(d) for d in docs]


async def create_period(
    db: AsyncDatabase,
    society_id: Optional[ObjectId],
    req: AccountingPeriodCreateRequest,
    actor: str = "admin",
) -> dict:
    soc_id = _require_society(society_id)
    start_dt = _to_utc_dt(req.start_date)
    end_dt = _to_utc_dt(req.end_date)
    await _check_period_overlap(db, soc_id, start_dt, end_dt)

    now = datetime.now(timezone.utc)
    doc = {
        "society_id": soc_id,
        "financial_year": req.financial_year.strip(),
        "start_date": start_dt,
        "end_date": end_dt,
        "status": "Open",
        "closed_by": None,
        "closed_at": None,
        "created_by": actor,
        "created_at": now,
        "updated_at": now,
    }
    try:
        res = await db.accounting_periods.insert_one(doc)
    except DuplicateKeyError:
        raise DuplicateResourceError(f"Financial year '{req.financial_year}' already exists in this society.")
    doc["_id"] = res.inserted_id
    await write_audit_log(
        db,
        action="accounting.period.created",
        entity_type="accounting_periods",
        entity_id=res.inserted_id,
        actor=actor,
        metadata={"financial_year": doc["financial_year"]},
        society_id=soc_id,
    )
    return _serialize_period(doc)


async def update_period(
    db: AsyncDatabase,
    society_id: Optional[ObjectId],
    period_id: str,
    req: AccountingPeriodUpdateRequest,
    actor: str = "admin",
) -> dict:
    soc_id = _require_society(society_id)
    oid = _parse_oid(period_id, "period_id")
    existing = await db.accounting_periods.find_one(tenant_query(soc_id, {"_id": oid}))
    if not existing:
        raise LookupError("Accounting period not found.")

    if existing.get("status") == "Closed":
        raise PermissionError("Closed accounting periods cannot be reopened or modified.")
    if req.status is not None and req.status != existing.get("status"):
        raise ValueError("Period closing/status transition workflows are not enabled in Phase 4.4A.")

    new_start = _to_utc_dt(req.start_date) if req.start_date is not None else existing["start_date"]
    new_end = _to_utc_dt(req.end_date) if req.end_date is not None else existing["end_date"]
    if new_start >= new_end:
        raise ValueError("Period start_date must strictly precede end_date.")
    await _check_period_overlap(db, soc_id, new_start, new_end, exclude_id=oid)

    updates: Dict[str, Any] = {
        "start_date": new_start,
        "end_date": new_end,
        "updated_at": datetime.now(timezone.utc),
    }
    if req.financial_year is not None:
        updates["financial_year"] = req.financial_year.strip()

    try:
        await db.accounting_periods.update_one(tenant_query(soc_id, {"_id": oid}), {"$set": updates})
    except DuplicateKeyError:
        raise DuplicateResourceError("Financial year already exists in this society.")
    updated = await db.accounting_periods.find_one(tenant_query(soc_id, {"_id": oid}))
    await write_audit_log(
        db,
        action="accounting.period.updated",
        entity_type="accounting_periods",
        entity_id=oid,
        actor=actor,
        metadata={"financial_year": updated["financial_year"]},
        society_id=soc_id,
    )
    return _serialize_period(updated)


def _serialize_period(d: dict) -> dict:
    return {
        "id": str(d["_id"]),
        "society_id": str(d["society_id"]),
        "financial_year": d["financial_year"],
        "start_date": _to_date(d["start_date"]),
        "end_date": _to_date(d["end_date"]),
        "status": d["status"],
        "closed_by": d.get("closed_by"),
        "closed_at": d.get("closed_at"),
        "created_by": d.get("created_by"),
        "created_at": d["created_at"],
        "updated_at": d["updated_at"],
    }


# ---------------- SOCIETY ACCOUNTING CONFIGURATION & READINESS ----------------

async def compute_accounting_readiness(
    db: AsyncDatabase,
    soc_id: ObjectId,
    cfg: Optional[dict] = None,
    session: Optional[AsyncClientSession] = None,
) -> dict:
    if cfg is None:
        cfg = await db.society_accounting_configs.find_one(tenant_query(soc_id), session=session)

    if not cfg or not cfg.get("accounting_enabled", False):
        return {
            "is_ready": False,
            "configuration_status": "Disabled",
            "missing_requirements": ["accounting_enabled is false"],
            "warnings": [],
        }

    missing: List[str] = []
    warnings: List[str] = []
    go_live = _to_date(cfg.get("accounting_go_live_date"))
    if go_live is None:
        missing.append("accounting_go_live_date is required")

    periods = await db.accounting_periods.find(tenant_query(soc_id, {"status": "Open"}), session=session).to_list(length=100)
    if not periods:
        missing.append("at least one Open accounting_period is required")
    elif go_live is not None:
        covers_go_live = any(_to_date(p["start_date"]) <= go_live <= _to_date(p["end_date"]) for p in periods)
        if not covers_go_live:
            missing.append("an Open accounting_period covering accounting_go_live_date is required")

    mappings = await db.society_accounting_mappings.find(tenant_query(soc_id), session=session).to_list(length=50)
    mapped_by_key = {m["event_key"]: m for m in mappings}
    active_coas = {
        c["_id"]: c
        for c in await db.chart_of_accounts.find(tenant_query(soc_id, {"is_active": True}), session=session).to_list(length=1000)
    }
    required_keys = list(MANDATORY_MAPPING_KEYS)
    if (cfg.get("gst_config") or {}).get("enabled") or (cfg.get("tds_config") or {}).get("enabled"):
        required_keys.append("tax_payable")

    for key in required_keys:
        m = mapped_by_key.get(key)
        if not m or m.get("coa_account_id") not in active_coas:
            missing.append(f"active mapping for '{key}' is required")

    active_banks = await db.bank_accounts.find(tenant_query(soc_id, {"is_active": True}), session=session).to_list(length=100)
    if not active_banks:
        missing.append("at least one active bank_account is required")

    if not missing:
        status = "Ready"
    elif go_live is not None or mappings or periods or active_banks:
        status = "In_Progress"
    else:
        status = "Not_Configured"

    return {
        "is_ready": len(missing) == 0,
        "configuration_status": status,
        "missing_requirements": missing,
        "warnings": warnings,
    }


def _serialize_maker_checker(raw: Optional[dict]) -> dict:
    raw = raw or {}
    mc = MakerCheckerConfig(**raw)
    out = mc.model_dump()
    for op, pol in out.items():
        if pol.get("approval_threshold_amount") is not None:
            pol["approval_threshold_amount"] = str(round_currency(to_decimal(pol["approval_threshold_amount"])))
    return out


def _serialize_tax_cfg(raw: Optional[dict]) -> dict:
    raw = raw or {}
    clean = dict(raw)
    if clean.get("effective_from") is not None:
        clean["effective_from"] = _to_date(clean["effective_from"])
    if clean.get("configured_rate_percent") is not None:
        clean["configured_rate_percent"] = to_decimal(clean["configured_rate_percent"])
    tc = TaxConfigMetadata(**clean)
    return tc.model_dump()


async def get_accounting_config(db: AsyncDatabase, society_id: Optional[ObjectId]) -> dict:
    soc_id = _require_society(society_id)
    cfg = await db.society_accounting_configs.find_one(tenant_query(soc_id))
    readiness = await compute_accounting_readiness(db, soc_id, cfg)
    if not cfg:
        return {
            "society_id": str(soc_id),
            "accounting_enabled": False,
            "accounting_go_live_date": None,
            "accounting_configuration_status": "Disabled",
            "accounting_basis": "Accrual",
            "control_account_protection_enabled": True,
            "maker_checker": MakerCheckerConfig().model_dump(),
            "gst_config": TaxConfigMetadata().model_dump(),
            "tds_config": TaxConfigMetadata().model_dump(),
            "readiness_details": readiness,
            "updated_by": None,
            "updated_at": None,
        }
    return {
        "society_id": str(soc_id),
        "accounting_enabled": bool(cfg.get("accounting_enabled", False)),
        "accounting_go_live_date": _to_date(cfg.get("accounting_go_live_date")),
        "accounting_configuration_status": readiness["configuration_status"],
        "accounting_basis": cfg.get("accounting_basis", "Accrual"),
        "control_account_protection_enabled": bool(cfg.get("control_account_protection_enabled", True)),
        "maker_checker": _serialize_maker_checker(cfg.get("maker_checker")),
        "gst_config": _serialize_tax_cfg(cfg.get("gst_config")),
        "tds_config": _serialize_tax_cfg(cfg.get("tds_config")),
        "readiness_details": readiness,
        "updated_by": cfg.get("updated_by"),
        "updated_at": cfg.get("updated_at"),
    }


def _persist_maker_checker(mc: MakerCheckerConfig) -> dict:
    dumped = mc.model_dump()
    for op, pol in dumped.items():
        if pol.get("approval_threshold_amount") is not None:
            pol["approval_threshold_amount"] = to_decimal128(pol["approval_threshold_amount"])
    return dumped


def _persist_tax_cfg(tc: TaxConfigMetadata) -> dict:
    dumped = tc.model_dump()
    if dumped.get("effective_from") is not None:
        dumped["effective_from"] = _to_utc_dt(dumped["effective_from"])
    if dumped.get("configured_rate_percent") is not None:
        dumped["configured_rate_percent"] = to_decimal128(dumped["configured_rate_percent"])
    return dumped


async def update_accounting_config(
    db: AsyncDatabase,
    society_id: Optional[ObjectId],
    req: SocietyAccountingConfigUpdateRequest,
    actor: str = "admin",
) -> dict:
    soc_id = _require_society(society_id)
    existing = await db.society_accounting_configs.find_one(tenant_query(soc_id)) or {}
    now = datetime.now(timezone.utc)

    doc: Dict[str, Any] = {
        "society_id": soc_id,
        "accounting_enabled": req.accounting_enabled if req.accounting_enabled is not None else bool(existing.get("accounting_enabled", False)),
        "accounting_go_live_date": _to_utc_dt(req.accounting_go_live_date) if req.accounting_go_live_date is not None else existing.get("accounting_go_live_date"),
        "accounting_basis": req.accounting_basis if req.accounting_basis is not None else existing.get("accounting_basis", "Accrual"),
        "control_account_protection_enabled": (
            req.control_account_protection_enabled
            if req.control_account_protection_enabled is not None
            else bool(existing.get("control_account_protection_enabled", True))
        ),
        "maker_checker": (
            _persist_maker_checker(req.maker_checker)
            if req.maker_checker is not None
            else existing.get("maker_checker", MakerCheckerConfig().model_dump())
        ),
        "gst_config": (
            _persist_tax_cfg(req.gst_config)
            if req.gst_config is not None
            else existing.get("gst_config", TaxConfigMetadata().model_dump())
        ),
        "tds_config": (
            _persist_tax_cfg(req.tds_config)
            if req.tds_config is not None
            else existing.get("tds_config", TaxConfigMetadata().model_dump())
        ),
        "updated_by": actor,
        "updated_at": now,
    }
    if doc["accounting_enabled"] and doc["accounting_basis"] != "Accrual":
        raise ValueError("Only Accrual accounting basis is supported when accounting is enabled.")
    readiness = await compute_accounting_readiness(db, soc_id, doc)
    doc["accounting_configuration_status"] = readiness["configuration_status"]

    await db.society_accounting_configs.update_one(
        tenant_query(soc_id),
        {"$set": doc},
        upsert=True,
    )
    await write_audit_log(
        db,
        action="accounting.config.updated",
        entity_type="society_accounting_configs",
        entity_id=soc_id,
        actor=actor,
        metadata={
            "accounting_enabled": doc["accounting_enabled"],
            "accounting_configuration_status": doc["accounting_configuration_status"],
        },
        society_id=soc_id,
    )
    return await get_accounting_config(db, soc_id)


# ---------------- SOCIETY ACCOUNTING MAPPINGS ----------------

async def list_accounting_mappings(db: AsyncDatabase, society_id: Optional[ObjectId]) -> List[dict]:
    soc_id = _require_society(society_id)
    docs = await db.society_accounting_mappings.find(tenant_query(soc_id)).sort("event_key", 1).to_list(length=100)
    coas = {
        c["_id"]: c
        for c in await db.chart_of_accounts.find(tenant_query(soc_id)).to_list(length=1000)
    }
    out: List[dict] = []
    for m in docs:
        coa = coas.get(m["coa_account_id"], {})
        out.append({
            "id": str(m["_id"]),
            "society_id": str(soc_id),
            "event_key": m["event_key"],
            "coa_account_id": str(m["coa_account_id"]),
            "account_code": coa.get("code", ""),
            "account_name": coa.get("name", ""),
            "account_group": coa.get("account_group", "Asset"),
            "updated_by": m.get("updated_by"),
            "updated_at": m["updated_at"],
        })
    return out


async def update_accounting_mappings(
    db: AsyncDatabase,
    society_id: Optional[ObjectId],
    req: AccountingMappingBulkUpdateRequest,
    actor: str = "admin",
) -> List[dict]:
    soc_id = _require_society(society_id)
    now = datetime.now(timezone.utc)
    validated: List[tuple] = []
    for item in req.mappings:
        coa_oid = _parse_oid(item.coa_account_id, f"coa_account_id for {item.event_key}")
        coa = await db.chart_of_accounts.find_one(tenant_query(soc_id, {"_id": coa_oid}))
        if not coa:
            raise ValueError(f"Account for '{item.event_key}' not found in this society.")
        if not coa.get("is_active", True):
            raise ValueError(f"Inactive account '{coa['code']}' cannot be assigned to '{item.event_key}'.")
        expected_group = EXPECTED_ACCOUNT_GROUP_BY_EVENT.get(item.event_key)
        if expected_group and coa.get("account_group") != expected_group:
            raise ValueError(
                f"Account '{coa['code']}' ({coa.get('account_group')}) is incompatible with '{item.event_key}' (expected {expected_group})."
            )
        validated.append((item.event_key, coa_oid))

    for event_key, coa_oid in validated:
        await db.society_accounting_mappings.update_one(
            tenant_query(soc_id, {"event_key": event_key}),
            {
                "$set": {
                    "society_id": soc_id,
                    "event_key": event_key,
                    "coa_account_id": coa_oid,
                    "updated_by": actor,
                    "updated_at": now,
                }
            },
            upsert=True,
        )

    await write_audit_log(
        db,
        action="accounting.mappings.updated",
        entity_type="society_accounting_mappings",
        entity_id=soc_id,
        actor=actor,
        metadata={"event_keys": [k for k, _ in validated]},
        society_id=soc_id,
    )
    return await list_accounting_mappings(db, soc_id)


# ---------------- BANK ACCOUNTS ----------------

async def list_bank_accounts(db: AsyncDatabase, society_id: Optional[ObjectId]) -> List[dict]:
    soc_id = _require_society(society_id)
    docs = await db.bank_accounts.find(tenant_query(soc_id)).sort("account_display_name", 1).to_list(length=200)
    return [_serialize_bank_account(d) for d in docs]


async def create_bank_account(
    db: AsyncDatabase,
    society_id: Optional[ObjectId],
    req: BankAccountCreateRequest,
    actor: str = "admin",
) -> dict:
    soc_id = _require_society(society_id)
    coa_oid = _parse_oid(req.coa_account_id, "coa_account_id")
    coa = await db.chart_of_accounts.find_one(tenant_query(soc_id, {"_id": coa_oid}))
    if not coa:
        raise ValueError("Linked COA account not found in this society.")
    if not coa.get("is_active", True):
        raise ValueError("Linked COA account must be active.")
    if coa.get("account_group") != "Asset":
        raise ValueError("Bank account must link to an Asset COA account.")

    now = datetime.now(timezone.utc)
    doc = {
        "society_id": soc_id,
        "account_display_name": req.account_display_name.strip(),
        "bank_name": req.bank_name.strip(),
        "account_holder_name": req.account_holder_name.strip(),
        "masked_account_number": _mask_account_number(req.account_number),
        "ifsc_or_routing": req.ifsc_or_routing.strip().upper() if req.ifsc_or_routing else None,
        "coa_account_id": coa_oid,
        "opening_balance": to_decimal128(req.opening_balance),
        "opening_balance_date": _to_utc_dt(req.opening_balance_date),
        "is_primary": req.is_primary,
        "is_active": True,
        "created_by": actor,
        "updated_by": actor,
        "created_at": now,
        "updated_at": now,
    }
    async def _tx(session: Optional[AsyncClientSession]) -> dict:
        if req.is_primary:
            await db.bank_accounts.update_many(
                tenant_query(soc_id, {"is_primary": True}),
                {"$set": {"is_primary": False, "updated_by": actor, "updated_at": now}},
                session=session,
            )
        try:
            res = await db.bank_accounts.insert_one(doc, session=session)
        except DuplicateKeyError:
            raise DuplicateResourceError(f"Bank account '{req.account_display_name}' already exists in this society.")
        doc["_id"] = res.inserted_id
        await write_audit_log(
            db,
            action="accounting.bank_account.created",
            entity_type="bank_accounts",
            entity_id=res.inserted_id,
            actor=actor,
            metadata={"account_display_name": doc["account_display_name"]},
            session=session,
            society_id=soc_id,
        )
        return _serialize_bank_account(doc)

    if isinstance(db, AsyncDatabase):
        return await run_in_transaction(db.client, _tx)
    return await _tx(None)


async def update_bank_account(
    db: AsyncDatabase,
    society_id: Optional[ObjectId],
    bank_account_id: str,
    req: BankAccountUpdateRequest,
    actor: str = "admin",
) -> dict:
    soc_id = _require_society(society_id)
    oid = _parse_oid(bank_account_id, "bank_account_id")
    existing = await db.bank_accounts.find_one(tenant_query(soc_id, {"_id": oid}))
    if not existing:
        raise LookupError("Bank account not found.")

    now = datetime.now(timezone.utc)
    updates: Dict[str, Any] = {"updated_by": actor, "updated_at": now}
    if req.account_display_name is not None:
        updates["account_display_name"] = req.account_display_name.strip()
    if req.bank_name is not None:
        updates["bank_name"] = req.bank_name.strip()
    if req.account_holder_name is not None:
        updates["account_holder_name"] = req.account_holder_name.strip()
    if req.ifsc_or_routing is not None:
        updates["ifsc_or_routing"] = req.ifsc_or_routing.strip().upper() or None
    if req.is_active is not None:
        updates["is_active"] = req.is_active

    effective_active = updates.get("is_active", existing.get("is_active", True))
    if req.is_primary is True and not effective_active:
        raise ValueError("An inactive bank account cannot be marked as primary.")
    if req.is_active is False:
        updates["is_primary"] = False
    elif req.is_primary is not None:
        updates["is_primary"] = req.is_primary

    async def _tx(session: Optional[AsyncClientSession]) -> dict:
        if updates.get("is_primary") is True:
            await db.bank_accounts.update_many(
                tenant_query(soc_id, {"_id": {"$ne": oid}, "is_primary": True}),
                {"$set": {"is_primary": False, "updated_by": actor, "updated_at": now}},
                session=session,
            )
        try:
            await db.bank_accounts.update_one(tenant_query(soc_id, {"_id": oid}), {"$set": updates}, session=session)
        except DuplicateKeyError:
            raise DuplicateResourceError("Bank account display name already exists in this society.")
        updated = await db.bank_accounts.find_one(tenant_query(soc_id, {"_id": oid}), session=session)
        await write_audit_log(
            db,
            action="accounting.bank_account.updated",
            entity_type="bank_accounts",
            entity_id=oid,
            actor=actor,
            metadata={"account_display_name": updated["account_display_name"]},
            session=session,
            society_id=soc_id,
        )
        return _serialize_bank_account(updated)

    if isinstance(db, AsyncDatabase):
        return await run_in_transaction(db.client, _tx)
    return await _tx(None)


def _serialize_bank_account(d: dict) -> dict:
    return {
        "id": str(d["_id"]),
        "society_id": str(d["society_id"]),
        "account_display_name": d["account_display_name"],
        "bank_name": d["bank_name"],
        "account_holder_name": d["account_holder_name"],
        "masked_account_number": d["masked_account_number"],
        "ifsc_or_routing": d.get("ifsc_or_routing"),
        "coa_account_id": str(d["coa_account_id"]),
        "opening_balance": str(round_currency(to_decimal(d.get("opening_balance", "0.00")))),
        "opening_balance_date": _to_date(d.get("opening_balance_date")),
        "is_primary": bool(d.get("is_primary", False)),
        "is_active": bool(d.get("is_active", True)),
        "created_by": d.get("created_by"),
        "updated_by": d.get("updated_by"),
        "created_at": d["created_at"],
        "updated_at": d["updated_at"],
    }


# ---------------- OPENING BALANCE DRAFTS ----------------

async def list_opening_balance_drafts(db: AsyncDatabase, society_id: Optional[ObjectId]) -> List[dict]:
    soc_id = _require_society(society_id)
    docs = await db.opening_balance_drafts.find(tenant_query(soc_id)).sort("created_at", -1).to_list(length=100)
    return [_serialize_ob_draft(d) for d in docs]


async def create_opening_balance_draft(
    db: AsyncDatabase,
    society_id: Optional[ObjectId],
    req: OpeningBalanceDraftRequest,
    actor: str = "admin",
) -> dict:
    soc_id = _require_society(society_id)
    existing = await db.opening_balance_drafts.find_one(
        tenant_query(soc_id, {"idempotency_key": req.idempotency_key})
    )
    if existing:
        return _serialize_ob_draft(existing)

    cfg = await db.society_accounting_configs.find_one(tenant_query(soc_id))
    if cfg and cfg.get("accounting_go_live_date") is not None:
        cfg_go_live = _to_date(cfg["accounting_go_live_date"])
        if cfg_go_live != req.go_live_date:
            raise ValueError(
                f"Opening balance go_live_date ({req.go_live_date}) must match configured accounting_go_live_date ({cfg_go_live})."
            )

    total_dr = Decimal("0.00")
    total_cr = Decimal("0.00")
    stored_lines: List[dict] = []
    for line in req.lines:
        coa_oid = _parse_oid(line.coa_account_id, "coa_account_id")
        coa = await db.chart_of_accounts.find_one(tenant_query(soc_id, {"_id": coa_oid}))
        if not coa:
            raise ValueError("Opening balance line references an account outside this society.")
        if not coa.get("is_active", True):
            raise ValueError(f"Inactive account '{coa['code']}' cannot be used in opening balances.")
        dr = round_currency(line.debit)
        cr = round_currency(line.credit)
        total_dr = round_currency(total_dr + dr)
        total_cr = round_currency(total_cr + cr)
        stored_lines.append({
            "coa_account_id": coa_oid,
            "account_code": coa["code"],
            "account_name": coa["name"],
            "debit": to_decimal128(dr),
            "credit": to_decimal128(cr),
            "narration": line.narration.strip() if line.narration else None,
        })

    if total_dr <= Decimal("0.00") or total_dr != total_cr:
        raise ValueError(
            f"Opening balance draft must balance: total debit ({total_dr}) must equal total credit ({total_cr}) and be > 0."
        )

    now = datetime.now(timezone.utc)
    doc = {
        "society_id": soc_id,
        "idempotency_key": req.idempotency_key,
        "go_live_date": _to_utc_dt(req.go_live_date),
        "supporting_reference": req.supporting_reference.strip(),
        "notes": req.notes.strip() if req.notes else None,
        "status": "Draft",
        "total_debit": to_decimal128(total_dr),
        "total_credit": to_decimal128(total_cr),
        "lines": stored_lines,
        "created_by": actor,
        "created_at": now,
    }
    try:
        res = await db.opening_balance_drafts.insert_one(doc)
        doc["_id"] = res.inserted_id
    except DuplicateKeyError:
        found = await db.opening_balance_drafts.find_one(
            tenant_query(soc_id, {"idempotency_key": req.idempotency_key})
        )
        return _serialize_ob_draft(found)

    await write_audit_log(
        db,
        action="accounting.opening_balance_draft.created",
        entity_type="opening_balance_drafts",
        entity_id=doc["_id"],
        actor=actor,
        metadata={"go_live_date": req.go_live_date.isoformat(), "total_amount": str(total_dr)},
        society_id=soc_id,
    )
    return _serialize_ob_draft(doc)


def _serialize_ob_draft(d: dict) -> dict:
    return {
        "id": str(d["_id"]),
        "society_id": str(d["society_id"]),
        "idempotency_key": d["idempotency_key"],
        "go_live_date": _to_date(d["go_live_date"]),
        "supporting_reference": d["supporting_reference"],
        "notes": d.get("notes"),
        "status": d.get("status", "Draft"),
        "total_debit": str(round_currency(to_decimal(d["total_debit"]))),
        "total_credit": str(round_currency(to_decimal(d["total_credit"]))),
        "lines": [
            {
                "coa_account_id": str(ln["coa_account_id"]),
                "account_code": ln["account_code"],
                "account_name": ln["account_name"],
                "debit": str(round_currency(to_decimal(ln["debit"]))),
                "credit": str(round_currency(to_decimal(ln["credit"]))),
                "narration": ln.get("narration"),
            }
            for ln in d.get("lines", [])
        ],
        "journal_entry_id": str(d["journal_entry_id"]) if d.get("journal_entry_id") else None,
        "approved_by": d.get("approved_by"),
        "posted_at": d.get("posted_at"),
        "created_by": d.get("created_by"),
        "created_at": d["created_at"],
    }
