from datetime import date, datetime, time, timezone
from decimal import Decimal
import math
from typing import Any, Dict, List, Optional, Tuple
from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

from app.db.decimal_utils import round_currency, to_decimal, to_decimal128
from app.db.tenant import tenant_counter_id, tenant_query
from app.db.tx_utils import run_in_transaction
from app.schemas.journal import (
    JournalDraftCreateRequest,
    JournalDraftUpdateRequest,
    JournalLineInput,
)
from app.services.accounting_foundation_service import (
    _parse_oid,
    _require_society,
    _serialize_ob_draft,
    _to_date,
    _to_utc_dt,
    compute_accounting_readiness,
)
from app.services.audit_service import write_audit_log
from app.services.society_structure_service import DuplicateResourceError

VOUCHER_PREFIXES: Dict[str, str] = {
    "Journal": "JV",
    "Receipt": "RV",
    "Payment": "PV",
    "Contra": "CV",
    "Billing": "BV",
    "Adjustment": "ADJ",
    "Opening": "OB",
    "Reversal": "REV",
}


async def _validate_accounting_ready(
    db: AsyncDatabase,
    soc_id: ObjectId,
    session: Optional[AsyncClientSession] = None,
) -> dict:
    cfg = await db.society_accounting_configs.find_one(tenant_query(soc_id), session=session)
    if not cfg or not cfg.get("accounting_enabled", False):
        raise ValueError("Accounting is disabled for this society.")
    readiness = await compute_accounting_readiness(db, soc_id, cfg, session=session)
    if not readiness["is_ready"]:
        missing = ", ".join(readiness["missing_requirements"])
        raise ValueError(f"Society accounting configuration is not Ready: {missing}.")
    return cfg


async def _resolve_open_period(
    db: AsyncDatabase,
    soc_id: ObjectId,
    journal_dt: datetime,
    session: Optional[AsyncClientSession] = None,
) -> dict:
    period = await db.accounting_periods.find_one(
        tenant_query(
            soc_id,
            {
                "start_date": {"$lte": journal_dt},
                "end_date": {"$gte": journal_dt},
                "status": "Open",
            },
        ),
        session=session,
    )
    if not period:
        raise ValueError(f"No Open accounting period covers {journal_dt.date().isoformat()}.")
    return period


async def _validate_and_prepare_lines(
    db: AsyncDatabase,
    soc_id: ObjectId,
    raw_lines: List[JournalLineInput | Dict[str, Any]],
    *,
    allow_control_accounts: bool = False,
    session: Optional[AsyncClientSession] = None,
) -> Tuple[List[dict], Decimal, Decimal]:
    if len(raw_lines) < 2:
        raise ValueError("A journal entry must contain at least two lines.")

    total_dr = Decimal("0.00")
    total_cr = Decimal("0.00")
    prepared: List[dict] = []

    for item in raw_lines:
        if isinstance(item, JournalLineInput):
            acc_id_str = item.coa_account_id
            dr_raw = item.debit
            cr_raw = item.credit
            desc = item.description
            party_type = item.party_type
            party_id = item.party_id
            ref = item.reference
        else:
            acc_id_str = str(item.get("coa_account_id") or item["account_id"])
            dr_raw = to_decimal(item.get("debit", "0.00"))
            cr_raw = to_decimal(item.get("credit", "0.00"))
            desc = item.get("description")
            party_type = item.get("party_type")
            party_id = item.get("party_id")
            ref = item.get("reference")

        dr = round_currency(dr_raw)
        cr = round_currency(cr_raw)
        if dr < Decimal("0.00") or cr < Decimal("0.00"):
            raise ValueError("Journal line amounts must be non-negative.")
        if (dr > Decimal("0.00") and cr > Decimal("0.00")) or (dr == Decimal("0.00") and cr == Decimal("0.00")):
            raise ValueError("Each journal line must have strictly positive debit OR credit, never both or zero.")

        coa_oid = _parse_oid(acc_id_str, "coa_account_id")
        coa = await db.chart_of_accounts.find_one(tenant_query(soc_id, {"_id": coa_oid}), session=session)
        if not coa:
            raise ValueError("Journal line references an account outside this society.")
        if not coa.get("is_active", True):
            raise ValueError(f"Inactive account '{coa['code']}' cannot be posted.")
        if not allow_control_accounts and coa.get("is_protected_control", False):
            raise PermissionError(
                f"Protected control account '{coa['code']}' cannot be posted via ordinary manual journals."
            )

        total_dr = round_currency(total_dr + dr)
        total_cr = round_currency(total_cr + cr)
        prepared.append({
            "account_id": coa_oid,
            "account_code": coa["code"],
            "account_name": coa["name"],
            "debit": to_decimal128(dr),
            "credit": to_decimal128(cr),
            "description": desc.strip() if isinstance(desc, str) and desc.strip() else None,
            "party_type": party_type,
            "party_id": party_id,
            "reference": ref,
        })

    if total_dr <= Decimal("0.00") or total_dr != total_cr:
        raise ValueError(
            f"Journal must balance: total debit ({total_dr}) must equal total credit ({total_cr}) and be > 0."
        )
    return prepared, total_dr, total_cr


def _requires_maker_checker(cfg: dict, operation_key: str, total_amount: Decimal) -> bool:
    mc = (cfg.get("maker_checker") or {}).get(operation_key) or {}
    if not mc.get("enabled", False):
        return False
    threshold = mc.get("approval_threshold_amount")
    if threshold is not None and total_amount < to_decimal(threshold):
        return False
    return True


def _serialize_journal(d: dict, lines: Optional[List[dict]] = None) -> dict:
    src_lines = lines if lines is not None else d.get("lines", [])
    return {
        "id": str(d["_id"]),
        "society_id": str(d["society_id"]),
        "voucher_no": d.get("voucher_no"),
        "voucher_type": d["voucher_type"],
        "journal_date": _to_date(d["journal_date"]),
        "financial_year": d["financial_year"],
        "narration": d["narration"],
        "source_module": d["source_module"],
        "source_id": str(d["source_id"]) if d.get("source_id") else None,
        "idempotency_key": d.get("idempotency_key"),
        "status": d["status"],
        "total_debit": str(round_currency(to_decimal(d["total_debit"]))),
        "total_credit": str(round_currency(to_decimal(d["total_credit"]))),
        "lines": [
            {
                "id": str(ln["_id"]) if ln.get("_id") else None,
                "account_id": str(ln["account_id"]),
                "account_code": ln["account_code"],
                "account_name": ln["account_name"],
                "debit": str(round_currency(to_decimal(ln["debit"]))),
                "credit": str(round_currency(to_decimal(ln["credit"]))),
                "description": ln.get("description"),
                "party_type": ln.get("party_type"),
                "party_id": ln.get("party_id"),
                "reference": ln.get("reference"),
            }
            for ln in src_lines
        ],
        "reverses_journal_id": str(d["reverses_journal_id"]) if d.get("reverses_journal_id") else None,
        "reversed_by_journal_id": str(d["reversed_by_journal_id"]) if d.get("reversed_by_journal_id") else None,
        "created_by": d.get("created_by"),
        "approved_by": d.get("approved_by"),
        "rejected_by": d.get("rejected_by"),
        "rejection_reason": d.get("rejection_reason"),
        "posted_at": d.get("posted_at"),
        "created_at": d["created_at"],
        "updated_at": d["updated_at"],
    }


async def post_journal_entry(
    db: AsyncDatabase,
    *,
    society_id: Optional[ObjectId],
    voucher_type: str,
    journal_date: date,
    narration: str,
    lines: List[JournalLineInput | Dict[str, Any]],
    source_module: str = "manual",
    source_id: Optional[ObjectId] = None,
    idempotency_key: Optional[str] = None,
    actor: str = "admin",
    approved_by: Optional[str] = None,
    allow_control_accounts: bool = False,
    reverses_journal_id: Optional[ObjectId] = None,
    existing_draft_id: Optional[ObjectId] = None,
    session: Optional[AsyncClientSession] = None,
) -> dict:
    soc_id = _require_society(society_id)
    j_dt = _to_utc_dt(journal_date)

    async def _tx(s: Optional[AsyncClientSession]) -> dict:
        now = datetime.now(timezone.utc)
        await _validate_accounting_ready(db, soc_id, session=s)

        if idempotency_key:
            idem_q = tenant_query(soc_id, {"idempotency_key": idempotency_key})
            if existing_draft_id is not None:
                idem_q["_id"] = {"$ne": existing_draft_id}
            existing_idem = await db.journal_entries.find_one(idem_q, session=s)
            if existing_idem and existing_idem.get("status") in ("Posted", "Reversed"):
                tx_lines = await db.accounting_transactions.find(
                    tenant_query(soc_id, {"journal_entry_id": existing_idem["_id"]}),
                    session=s,
                ).to_list(length=500)
                return _serialize_journal(existing_idem, tx_lines)

        if source_id is not None:
            existing_src = await db.journal_entries.find_one(
                tenant_query(
                    soc_id,
                    {"source_module": source_module, "source_id": source_id, "voucher_type": voucher_type},
                ),
                session=s,
            )
            if existing_src and existing_src.get("status") in ("Posted", "Reversed"):
                tx_lines = await db.accounting_transactions.find(
                    tenant_query(soc_id, {"journal_entry_id": existing_src["_id"]}),
                    session=s,
                ).to_list(length=500)
                return _serialize_journal(existing_src, tx_lines)

        period = await _resolve_open_period(db, soc_id, j_dt, session=s)
        fy = period["financial_year"]
        prepared_lines, total_dr, total_cr = await _validate_and_prepare_lines(
            db, soc_id, lines, allow_control_accounts=allow_control_accounts, session=s
        )

        prefix = VOUCHER_PREFIXES.get(voucher_type, "JV")
        counter_id = tenant_counter_id(soc_id, f"voucher_{voucher_type}_{fy}")
        c_res = await db.counters.find_one_and_update(
            {"_id": counter_id},
            {"$inc": {"seq": 1}, "$set": {"updated_at": now}},
            upsert=True,
            return_document=ReturnDocument.AFTER,
            session=s,
        )
        fy_short = "".join(ch for ch in fy if ch.isdigit())[-4:] or fy
        voucher_no = f"{prefix}-{fy_short}-{c_res['seq']:04d}"

        if existing_draft_id is not None:
            je_oid = existing_draft_id
            current_draft = await db.journal_entries.find_one(tenant_query(soc_id, {"_id": je_oid}), session=s)
            if not current_draft:
                raise LookupError("Journal entry not found.")
            if current_draft.get("status") in ("Posted", "Reversed"):
                tx_lines = await db.accounting_transactions.find(
                    tenant_query(soc_id, {"journal_entry_id": je_oid}),
                    session=s,
                ).to_list(length=500)
                return _serialize_journal(current_draft, tx_lines)
            if current_draft.get("status") not in ("Draft", "Pending_Approval"):
                raise ValueError(f"Journal with status '{current_draft.get('status')}' cannot be posted.")

            upd_fields = {
                "voucher_no": voucher_no,
                "financial_year": fy,
                "journal_date": j_dt,
                "narration": narration.strip(),
                "status": "Posted",
                "total_debit": to_decimal128(total_dr),
                "total_credit": to_decimal128(total_cr),
                "lines": prepared_lines,
                "approved_by": approved_by or actor,
                "posted_at": now,
                "updated_at": now,
            }
            upd_res = await db.journal_entries.update_one(
                tenant_query(soc_id, {"_id": je_oid, "status": current_draft["status"]}),
                {"$set": upd_fields},
                session=s,
            )
            if getattr(upd_res, "modified_count", 0) != 1:
                raise DuplicateResourceError("Journal entry state changed concurrently.")
            je_doc = await db.journal_entries.find_one(tenant_query(soc_id, {"_id": je_oid}), session=s)
        else:
            je_doc = {
                "society_id": soc_id,
                "voucher_no": voucher_no,
                "voucher_type": voucher_type,
                "journal_date": j_dt,
                "financial_year": fy,
                "narration": narration.strip(),
                "source_module": source_module,
                "source_id": source_id,
                "idempotency_key": idempotency_key,
                "status": "Posted",
                "total_debit": to_decimal128(total_dr),
                "total_credit": to_decimal128(total_cr),
                "lines": prepared_lines,
                "reverses_journal_id": reverses_journal_id,
                "reversed_by_journal_id": None,
                "created_by": actor,
                "approved_by": approved_by or actor,
                "rejected_by": None,
                "rejection_reason": None,
                "posted_at": now,
                "created_at": now,
                "updated_at": now,
            }
            try:
                res = await db.journal_entries.insert_one(je_doc, session=s)
            except DuplicateKeyError:
                raise DuplicateResourceError("Duplicate journal entry detected.")
            je_doc["_id"] = res.inserted_id
            je_oid = res.inserted_id

        tx_docs: List[dict] = []
        for idx, ln in enumerate(prepared_lines):
            tx_doc = {
                "society_id": soc_id,
                "journal_entry_id": je_oid,
                "line_index": idx,
                "account_id": ln["account_id"],
                "account_code": ln["account_code"],
                "account_name": ln["account_name"],
                "entry_date": j_dt,
                "financial_year": fy,
                "debit": ln["debit"],
                "credit": ln["credit"],
                "description": ln.get("description") or narration.strip(),
                "party_type": ln.get("party_type"),
                "party_id": ln.get("party_id"),
                "reference": ln.get("reference"),
                "created_at": now,
            }
            tx_res = await db.accounting_transactions.insert_one(tx_doc, session=s)
            tx_doc["_id"] = tx_res.inserted_id
            tx_docs.append(tx_doc)

        await write_audit_log(
            db,
            action="accounting.journal.posted",
            entity_type="journal_entries",
            entity_id=je_oid,
            actor=approved_by or actor,
            metadata={
                "voucher_no": voucher_no,
                "voucher_type": voucher_type,
                "source_module": source_module,
                "total_amount": str(total_dr),
            },
            session=s,
            society_id=soc_id,
        )
        return _serialize_journal(je_doc, tx_docs)

    if session is not None:
        return await _tx(session)
    if isinstance(db, AsyncDatabase):
        try:
            return await run_in_transaction(db.client, _tx)
        except DuplicateResourceError:
            if idempotency_key:
                found = await db.journal_entries.find_one(tenant_query(soc_id, {"idempotency_key": idempotency_key}))
                if found and found.get("status") in ("Posted", "Reversed"):
                    tx_lines = await db.accounting_transactions.find(
                        tenant_query(soc_id, {"journal_entry_id": found["_id"]})
                    ).to_list(length=500)
                    return _serialize_journal(found, tx_lines)
            if source_id is not None:
                found = await db.journal_entries.find_one(
                    tenant_query(soc_id, {"source_module": source_module, "source_id": source_id, "voucher_type": voucher_type})
                )
                if found and found.get("status") in ("Posted", "Reversed"):
                    tx_lines = await db.accounting_transactions.find(
                        tenant_query(soc_id, {"journal_entry_id": found["_id"]})
                    ).to_list(length=500)
                    return _serialize_journal(found, tx_lines)
            raise
    return await _tx(None)


async def create_journal_draft(
    db: AsyncDatabase,
    society_id: Optional[ObjectId],
    req: JournalDraftCreateRequest,
    actor: str = "admin",
) -> dict:
    soc_id = _require_society(society_id)
    existing = await db.journal_entries.find_one(
        tenant_query(soc_id, {"idempotency_key": req.idempotency_key})
    )
    if existing:
        if existing.get("status") in ("Posted", "Reversed"):
            tx_lines = await db.accounting_transactions.find(
                tenant_query(soc_id, {"journal_entry_id": existing["_id"]})
            ).to_list(length=500)
            return _serialize_journal(existing, tx_lines)
        return _serialize_journal(existing)

    await _validate_accounting_ready(db, soc_id)
    j_dt = _to_utc_dt(req.journal_date)
    period = await _resolve_open_period(db, soc_id, j_dt)
    prepared_lines, total_dr, total_cr = await _validate_and_prepare_lines(
        db, soc_id, req.lines, allow_control_accounts=False
    )

    now = datetime.now(timezone.utc)
    doc = {
        "society_id": soc_id,
        "voucher_no": None,
        "voucher_type": req.voucher_type,
        "journal_date": j_dt,
        "financial_year": period["financial_year"],
        "narration": req.narration.strip(),
        "source_module": "manual",
        "source_id": None,
        "idempotency_key": req.idempotency_key,
        "status": "Draft",
        "total_debit": to_decimal128(total_dr),
        "total_credit": to_decimal128(total_cr),
        "lines": prepared_lines,
        "reverses_journal_id": None,
        "reversed_by_journal_id": None,
        "created_by": actor,
        "approved_by": None,
        "rejected_by": None,
        "rejection_reason": None,
        "posted_at": None,
        "created_at": now,
        "updated_at": now,
    }
    try:
        res = await db.journal_entries.insert_one(doc)
        doc["_id"] = res.inserted_id
    except DuplicateKeyError:
        found = await db.journal_entries.find_one(
            tenant_query(soc_id, {"idempotency_key": req.idempotency_key})
        )
        return _serialize_journal(found)

    await write_audit_log(
        db,
        action="accounting.journal.draft_created",
        entity_type="journal_entries",
        entity_id=doc["_id"],
        actor=actor,
        metadata={"voucher_type": req.voucher_type, "total_amount": str(total_dr)},
        society_id=soc_id,
    )
    return _serialize_journal(doc)


async def update_journal_draft(
    db: AsyncDatabase,
    society_id: Optional[ObjectId],
    journal_id: str,
    req: JournalDraftUpdateRequest,
    actor: str = "admin",
) -> dict:
    soc_id = _require_society(society_id)
    oid = _parse_oid(journal_id, "journal_id")
    existing = await db.journal_entries.find_one(tenant_query(soc_id, {"_id": oid}))
    if not existing:
        raise LookupError("Journal entry not found.")
    if existing.get("status") != "Draft":
        raise ValueError(f"Immutable journal with status '{existing.get('status')}' cannot be edited.")

    await _validate_accounting_ready(db, soc_id)
    updates: Dict[str, Any] = {"updated_at": datetime.now(timezone.utc)}
    if req.journal_date is not None:
        j_dt = _to_utc_dt(req.journal_date)
        period = await _resolve_open_period(db, soc_id, j_dt)
        updates["journal_date"] = j_dt
        updates["financial_year"] = period["financial_year"]
    if req.narration is not None:
        updates["narration"] = req.narration.strip()
    if req.lines is not None:
        prepared_lines, total_dr, total_cr = await _validate_and_prepare_lines(
            db, soc_id, req.lines, allow_control_accounts=False
        )
        updates["lines"] = prepared_lines
        updates["total_debit"] = to_decimal128(total_dr)
        updates["total_credit"] = to_decimal128(total_cr)

    await db.journal_entries.update_one(tenant_query(soc_id, {"_id": oid}), {"$set": updates})
    updated = await db.journal_entries.find_one(tenant_query(soc_id, {"_id": oid}))
    await write_audit_log(
        db,
        action="accounting.journal.draft_updated",
        entity_type="journal_entries",
        entity_id=oid,
        actor=actor,
        society_id=soc_id,
    )
    return _serialize_journal(updated)


async def get_journal_entry(db: AsyncDatabase, society_id: Optional[ObjectId], journal_id: str) -> dict:
    soc_id = _require_society(society_id)
    oid = _parse_oid(journal_id, "journal_id")
    doc = await db.journal_entries.find_one(tenant_query(soc_id, {"_id": oid}))
    if not doc:
        raise LookupError("Journal entry not found.")
    if doc.get("status") in ("Posted", "Reversed"):
        tx_lines = await db.accounting_transactions.find(
            tenant_query(soc_id, {"journal_entry_id": oid})
        ).to_list(length=500)
        return _serialize_journal(doc, tx_lines)
    return _serialize_journal(doc)


async def list_journal_entries(
    db: AsyncDatabase,
    society_id: Optional[ObjectId],
    *,
    status: Optional[str] = None,
    voucher_type: Optional[str] = None,
    financial_year: Optional[str] = None,
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    page: int = 1,
    page_size: int = 50,
) -> dict:
    soc_id = _require_society(society_id)
    extra: Dict[str, Any] = {}
    if status:
        extra["status"] = status
    if voucher_type:
        extra["voucher_type"] = voucher_type
    if financial_year:
        extra["financial_year"] = financial_year
    if from_date or to_date:
        date_q: Dict[str, Any] = {}
        if from_date:
            date_q["$gte"] = _to_utc_dt(from_date)
        if to_date:
            date_q["$lte"] = datetime.combine(to_date, time.max, tzinfo=timezone.utc)
        extra["journal_date"] = date_q

    docs = await db.journal_entries.find(tenant_query(soc_id, extra)).sort("created_at", -1).to_list(length=2000)
    total = len(docs)
    total_pages = max(1, math.ceil(total / page_size))
    start = (page - 1) * page_size
    paged = docs[start : start + page_size]
    return {
        "items": [_serialize_journal(d) for d in paged],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


async def submit_journal_for_approval(
    db: AsyncDatabase,
    society_id: Optional[ObjectId],
    journal_id: str,
    actor: str = "admin",
) -> dict:
    soc_id = _require_society(society_id)
    oid = _parse_oid(journal_id, "journal_id")
    existing = await db.journal_entries.find_one(tenant_query(soc_id, {"_id": oid}))
    if not existing:
        raise LookupError("Journal entry not found.")
    if existing.get("status") != "Draft":
        raise ValueError("Only Draft journals can be submitted for approval.")

    await _validate_accounting_ready(db, soc_id)
    await _resolve_open_period(db, soc_id, existing["journal_date"])
    await _validate_and_prepare_lines(db, soc_id, existing.get("lines", []), allow_control_accounts=False)

    await db.journal_entries.update_one(
        tenant_query(soc_id, {"_id": oid}),
        {"$set": {"status": "Pending_Approval", "updated_at": datetime.now(timezone.utc)}},
    )
    updated = await db.journal_entries.find_one(tenant_query(soc_id, {"_id": oid}))
    await write_audit_log(
        db,
        action="accounting.journal.submitted",
        entity_type="journal_entries",
        entity_id=oid,
        actor=actor,
        society_id=soc_id,
    )
    return _serialize_journal(updated)


async def approve_and_post_journal(
    db: AsyncDatabase,
    society_id: Optional[ObjectId],
    journal_id: str,
    actor: str = "admin",
) -> dict:
    soc_id = _require_society(society_id)
    oid = _parse_oid(journal_id, "journal_id")

    async def _tx(s: Optional[AsyncClientSession]) -> dict:
        existing = await db.journal_entries.find_one(tenant_query(soc_id, {"_id": oid}), session=s)
        if not existing:
            raise LookupError("Journal entry not found.")
        if existing.get("status") in ("Posted", "Reversed"):
            tx_lines = await db.accounting_transactions.find(
                tenant_query(soc_id, {"journal_entry_id": oid}), session=s
            ).to_list(length=500)
            return _serialize_journal(existing, tx_lines)
        if existing.get("status") != "Pending_Approval":
            raise ValueError("Only Pending_Approval journals can be approved.")

        cfg = await _validate_accounting_ready(db, soc_id, session=s)
        total_amt = to_decimal(existing["total_debit"])
        mc = (cfg.get("maker_checker") or {}).get("manual_journals") or {}
        if _requires_maker_checker(cfg, "manual_journals", total_amt) and mc.get("require_distinct_approver", True):
            if actor == existing.get("created_by"):
                raise PermissionError("Maker-checker policy prohibits approving your own journal.")

        raw_lines = [
            {
                "coa_account_id": str(ln["account_id"]),
                "debit": ln["debit"],
                "credit": ln["credit"],
                "description": ln.get("description"),
                "party_type": ln.get("party_type"),
                "party_id": ln.get("party_id"),
                "reference": ln.get("reference"),
            }
            for ln in existing.get("lines", [])
        ]
        return await post_journal_entry(
            db,
            society_id=soc_id,
            voucher_type=existing["voucher_type"],
            journal_date=_to_date(existing["journal_date"]),
            narration=existing["narration"],
            lines=raw_lines,
            source_module=existing.get("source_module", "manual"),
            source_id=existing.get("source_id"),
            idempotency_key=existing.get("idempotency_key"),
            actor=existing.get("created_by") or actor,
            approved_by=actor,
            allow_control_accounts=False,
            existing_draft_id=oid,
            session=s,
        )

    if isinstance(db, AsyncDatabase):
        try:
            return await run_in_transaction(db.client, _tx)
        except DuplicateResourceError:
            found = await db.journal_entries.find_one(tenant_query(soc_id, {"_id": oid}))
            if found and found.get("status") in ("Posted", "Reversed"):
                return await get_journal_entry(db, soc_id, journal_id)
            raise
    return await _tx(None)


async def reject_journal(
    db: AsyncDatabase,
    society_id: Optional[ObjectId],
    journal_id: str,
    reason: Optional[str],
    actor: str = "admin",
) -> dict:
    soc_id = _require_society(society_id)
    oid = _parse_oid(journal_id, "journal_id")
    existing = await db.journal_entries.find_one(tenant_query(soc_id, {"_id": oid}))
    if not existing:
        raise LookupError("Journal entry not found.")
    if existing.get("status") not in ("Draft", "Pending_Approval"):
        raise ValueError("Only Draft or Pending_Approval journals can be rejected.")
    if not reason or len(reason.strip()) < 3:
        raise ValueError("Rejection reason (at least 3 characters) is required.")

    now = datetime.now(timezone.utc)
    await db.journal_entries.update_one(
        tenant_query(soc_id, {"_id": oid}),
        {
            "$set": {
                "status": "Rejected",
                "rejected_by": actor,
                "rejection_reason": reason.strip(),
                "updated_at": now,
            }
        },
    )
    updated = await db.journal_entries.find_one(tenant_query(soc_id, {"_id": oid}))
    await write_audit_log(
        db,
        action="accounting.journal.rejected",
        entity_type="journal_entries",
        entity_id=oid,
        actor=actor,
        metadata={"reason": reason.strip()},
        society_id=soc_id,
    )
    return _serialize_journal(updated)


async def post_eligible_journal(
    db: AsyncDatabase,
    society_id: Optional[ObjectId],
    journal_id: str,
    actor: str = "admin",
) -> dict:
    soc_id = _require_society(society_id)
    oid = _parse_oid(journal_id, "journal_id")

    async def _tx(s: Optional[AsyncClientSession]) -> dict:
        existing = await db.journal_entries.find_one(tenant_query(soc_id, {"_id": oid}), session=s)
        if not existing:
            raise LookupError("Journal entry not found.")
        if existing.get("status") in ("Posted", "Reversed"):
            tx_lines = await db.accounting_transactions.find(
                tenant_query(soc_id, {"journal_entry_id": oid}), session=s
            ).to_list(length=500)
            return _serialize_journal(existing, tx_lines)
        if existing.get("status") != "Draft":
            raise ValueError("Only Draft journals can be directly posted.")

        cfg = await _validate_accounting_ready(db, soc_id, session=s)
        total_amt = to_decimal(existing["total_debit"])
        if _requires_maker_checker(cfg, "manual_journals", total_amt):
            raise PermissionError("Maker-checker approval is required; submit this journal for approval.")

        raw_lines = [
            {
                "coa_account_id": str(ln["account_id"]),
                "debit": ln["debit"],
                "credit": ln["credit"],
                "description": ln.get("description"),
                "party_type": ln.get("party_type"),
                "party_id": ln.get("party_id"),
                "reference": ln.get("reference"),
            }
            for ln in existing.get("lines", [])
        ]
        return await post_journal_entry(
            db,
            society_id=soc_id,
            voucher_type=existing["voucher_type"],
            journal_date=_to_date(existing["journal_date"]),
            narration=existing["narration"],
            lines=raw_lines,
            source_module=existing.get("source_module", "manual"),
            source_id=existing.get("source_id"),
            idempotency_key=existing.get("idempotency_key"),
            actor=existing.get("created_by") or actor,
            approved_by=actor,
            allow_control_accounts=False,
            existing_draft_id=oid,
            session=s,
        )

    if isinstance(db, AsyncDatabase):
        try:
            return await run_in_transaction(db.client, _tx)
        except DuplicateResourceError:
            found = await db.journal_entries.find_one(tenant_query(soc_id, {"_id": oid}))
            if found and found.get("status") in ("Posted", "Reversed"):
                return await get_journal_entry(db, soc_id, journal_id)
            raise
    return await _tx(None)


async def reverse_journal_entry(
    db: AsyncDatabase,
    society_id: Optional[ObjectId],
    journal_id: str,
    *,
    idempotency_key: str,
    reason: str,
    reversal_date: Optional[date] = None,
    actor: str = "admin",
    session: Optional[AsyncClientSession] = None,
) -> dict:
    soc_id = _require_society(society_id)
    orig_oid = _parse_oid(journal_id, "journal_id")

    async def _tx(s: Optional[AsyncClientSession]) -> dict:
        orig = await db.journal_entries.find_one(tenant_query(soc_id, {"_id": orig_oid}), session=s)
        if not orig:
            raise LookupError("Journal entry not found.")

        existing_idem = await db.journal_entries.find_one(
            tenant_query(soc_id, {"idempotency_key": idempotency_key}),
            session=s,
        )
        if existing_idem is not None:
            matches_target = (
                existing_idem.get("society_id") == soc_id
                and existing_idem.get("voucher_type") == "Reversal"
                and existing_idem.get("source_module") == "journal_reversal"
                and existing_idem.get("source_id") == orig_oid
                and existing_idem.get("reverses_journal_id") == orig_oid
            )
            if not matches_target:
                raise DuplicateResourceError(
                    "Reversal idempotency key is already used for a different journal or operation."
                )
            if existing_idem.get("status") != "Posted":
                raise DuplicateResourceError(
                    f"Reversal idempotency key already exists with non-Posted status '{existing_idem.get('status')}'."
                )
            if orig.get("status") != "Reversed" or orig.get("reversed_by_journal_id") != existing_idem["_id"]:
                raise DuplicateResourceError(
                    "Existing Posted reversal is not consistently linked to the original journal."
                )
            tx_lines = await db.accounting_transactions.find(
                tenant_query(soc_id, {"journal_entry_id": existing_idem["_id"]}),
                session=s,
            ).to_list(length=500)
            return _serialize_journal(existing_idem, tx_lines)

        if orig.get("status") == "Reversed":
            raise DuplicateResourceError("This journal entry has already been reversed.")
        if orig.get("status") != "Posted":
            raise ValueError("Only Posted journal entries can be reversed.")

        orig_lines = await db.accounting_transactions.find(
            tenant_query(soc_id, {"journal_entry_id": orig_oid}),
            session=s,
        ).to_list(length=500)
        if not orig_lines:
            orig_lines = orig.get("lines", [])

        swapped_lines = [
            {
                "coa_account_id": str(ln["account_id"]),
                "debit": ln["credit"],
                "credit": ln["debit"],
                "description": f"Reversal: {ln.get('description') or orig['narration']}",
                "party_type": ln.get("party_type"),
                "party_id": ln.get("party_id"),
                "reference": ln.get("reference"),
            }
            for ln in orig_lines
        ]

        rev_date = reversal_date or _to_date(orig["journal_date"])
        rev_je = await post_journal_entry(
            db,
            society_id=soc_id,
            voucher_type="Reversal",
            journal_date=rev_date,
            narration=f"Reversal of {orig['voucher_no']}: {reason.strip()}",
            lines=swapped_lines,
            source_module="journal_reversal",
            source_id=orig_oid,
            idempotency_key=idempotency_key,
            actor=actor,
            approved_by=actor,
            allow_control_accounts=True,
            reverses_journal_id=orig_oid,
            session=s,
        )

        now = datetime.now(timezone.utc)
        upd_orig = await db.journal_entries.update_one(
            tenant_query(soc_id, {"_id": orig_oid, "status": "Posted"}),
            {
                "$set": {
                    "status": "Reversed",
                    "reversed_by_journal_id": ObjectId(rev_je["id"]),
                    "updated_at": now,
                }
            },
            session=s,
        )
        if getattr(upd_orig, "modified_count", 0) != 1:
            raise DuplicateResourceError("This journal entry has already been reversed.")
        await write_audit_log(
            db,
            action="accounting.journal.reversed",
            entity_type="journal_entries",
            entity_id=orig_oid,
            actor=actor,
            metadata={"reversal_journal_id": rev_je["id"], "reason": reason.strip()},
            session=s,
            society_id=soc_id,
        )
        return rev_je

    if session is not None:
        return await _tx(session)
    if isinstance(db, AsyncDatabase):
        return await run_in_transaction(db.client, _tx)
    return await _tx(None)


async def approve_and_post_opening_balance(
    db: AsyncDatabase,
    society_id: Optional[ObjectId],
    draft_id: str,
    *,
    idempotency_key: str,
    notes: Optional[str] = None,
    actor: str = "admin",
) -> dict:
    soc_id = _require_society(society_id)
    draft_oid = _parse_oid(draft_id, "draft_id")

    async def _tx(s: Optional[AsyncClientSession]) -> dict:
        draft = await db.opening_balance_drafts.find_one(tenant_query(soc_id, {"_id": draft_oid}), session=s)
        if not draft:
            raise LookupError("Opening balance draft not found.")
        if draft.get("status") == "Posted":
            return _serialize_ob_draft(draft)

        already_posted = await db.opening_balance_drafts.find_one(
            tenant_query(soc_id, {"status": "Posted", "_id": {"$ne": draft_oid}}),
            session=s,
        )
        if already_posted:
            raise DuplicateResourceError("Opening balances have already been posted for this society.")

        cfg = await _validate_accounting_ready(db, soc_id, session=s)
        cfg_go_live = _to_date(cfg.get("accounting_go_live_date"))
        draft_go_live = _to_date(draft.get("go_live_date"))
        if cfg_go_live != draft_go_live:
            raise ValueError(
                f"Opening balance go_live_date ({draft_go_live}) must match configured accounting_go_live_date ({cfg_go_live})."
            )

        if hasattr(db, "bills") and hasattr(db.bills, "count_documents"):
            unrec_count = await db.bills.count_documents(
                tenant_query(soc_id, {"balance_reconciled": False}),
                session=s,
            )
            if unrec_count > 0:
                raise ValueError(
                    "Cannot post opening balances while unreconciled historical bills exist for this society."
                )

        lines = [
            {
                "coa_account_id": str(ln["coa_account_id"]),
                "debit": ln["debit"],
                "credit": ln["credit"],
                "description": ln.get("narration") or f"Opening Balance ({draft['supporting_reference']})",
            }
            for ln in draft.get("lines", [])
        ]
        je = await post_journal_entry(
            db,
            society_id=soc_id,
            voucher_type="Opening",
            journal_date=draft_go_live,
            narration=f"Opening Balances ({draft['supporting_reference']})" + (f" - {notes.strip()}" if notes else ""),
            lines=lines,
            source_module="opening_balance",
            source_id=draft_oid,
            idempotency_key=idempotency_key,
            actor=draft.get("created_by") or actor,
            approved_by=actor,
            allow_control_accounts=True,
            session=s,
        )

        now = datetime.now(timezone.utc)
        try:
            upd_ob = await db.opening_balance_drafts.update_one(
                tenant_query(soc_id, {"_id": draft_oid, "status": "Draft"}),
                {
                    "$set": {
                        "status": "Posted",
                        "journal_entry_id": ObjectId(je["id"]),
                        "approved_by": actor,
                        "posted_at": now,
                    }
                },
                session=s,
            )
        except DuplicateKeyError:
            raise DuplicateResourceError("Opening balances have already been posted for this society.")
        if getattr(upd_ob, "modified_count", 0) != 1:
            raise DuplicateResourceError("Opening balance draft was already posted concurrently.")
        updated_draft = await db.opening_balance_drafts.find_one(
            tenant_query(soc_id, {"_id": draft_oid}),
            session=s,
        )
        await write_audit_log(
            db,
            action="accounting.opening_balance.posted",
            entity_type="opening_balance_drafts",
            entity_id=draft_oid,
            actor=actor,
            metadata={"journal_entry_id": je["id"], "voucher_no": je["voucher_no"]},
            session=s,
            society_id=soc_id,
        )
        return _serialize_ob_draft(updated_draft)

    if isinstance(db, AsyncDatabase):
        try:
            return await run_in_transaction(db.client, _tx)
        except DuplicateResourceError:
            found = await db.opening_balance_drafts.find_one(tenant_query(soc_id, {"_id": draft_oid}))
            if found and found.get("status") == "Posted":
                return _serialize_ob_draft(found)
            raise
    return await _tx(None)


async def post_operational_gl_event(
    db: AsyncDatabase,
    *,
    society_id: Optional[ObjectId],
    event_date: date | datetime,
    voucher_type: str,
    narration: str,
    debit_event_key: str,
    credit_event_key: str,
    amount: Decimal,
    source_module: str,
    source_id: ObjectId,
    actor: str = "system",
    party_type: Optional[str] = None,
    party_id: Optional[str] = None,
    reference: Optional[str] = None,
    session: Optional[AsyncClientSession] = None,
) -> Optional[dict]:
    """
    Opt-in, go-live-guarded operational GL posting hook.
    - No-ops safely when society_id is None, accounting_enabled is False, or event_date < accounting_go_live_date.
    - Fails closed if accounting_enabled is True but configuration is not Ready.
    - Executes inside the caller's MongoDB session so any GL failure rolls back the originating event.
    """
    if society_id is None or not hasattr(db, "society_accounting_configs"):
        return None

    import inspect
    cfg_res = db.society_accounting_configs.find_one(tenant_query(society_id), session=session)
    if not inspect.isawaitable(cfg_res):
        return None
    cfg = await cfg_res
    if not cfg or not cfg.get("accounting_enabled", False):
        return None

    readiness = await compute_accounting_readiness(db, society_id, cfg, session=session)
    if not readiness["is_ready"]:
        missing = ", ".join(readiness["missing_requirements"])
        raise ValueError(f"Society accounting configuration is incomplete: {missing}.")

    ev_date = _to_date(event_date)
    go_live = _to_date(cfg.get("accounting_go_live_date"))
    if go_live is not None and ev_date < go_live:
        return None

    amt = round_currency(amount)
    if amt <= Decimal("0.00"):
        return None

    dr_map = await db.society_accounting_mappings.find_one(
        tenant_query(society_id, {"event_key": debit_event_key}),
        session=session,
    )
    cr_map = await db.society_accounting_mappings.find_one(
        tenant_query(society_id, {"event_key": credit_event_key}),
        session=session,
    )
    if not dr_map or not cr_map:
        raise ValueError(f"Missing accounting mapping for '{debit_event_key}' or '{credit_event_key}'.")

    return await post_journal_entry(
        db,
        society_id=society_id,
        voucher_type=voucher_type,
        journal_date=ev_date,
        narration=narration,
        lines=[
            {
                "coa_account_id": str(dr_map["coa_account_id"]),
                "debit": amt,
                "credit": Decimal("0.00"),
                "description": narration,
                "party_type": party_type,
                "party_id": party_id,
                "reference": reference,
            },
            {
                "coa_account_id": str(cr_map["coa_account_id"]),
                "debit": Decimal("0.00"),
                "credit": amt,
                "description": narration,
                "party_type": party_type,
                "party_id": party_id,
                "reference": reference,
            },
        ],
        source_module=source_module,
        source_id=source_id,
        actor=actor,
        approved_by=actor,
        allow_control_accounts=True,
        session=session,
    )
