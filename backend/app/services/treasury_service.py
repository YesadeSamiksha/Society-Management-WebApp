from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
import json
from typing import Any, Dict, List, Optional
from bson import ObjectId
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

from app.db.decimal_utils import round_currency, to_decimal, to_decimal128
from app.db.tenant import tenant_query
from app.db.tx_utils import OptimisticConcurrencyError, run_in_transaction
from app.schemas.treasury import IncomeExpenseCreateRequest, VendorInvoiceCreateRequest
from app.services.accounting_foundation_service import (
    _parse_oid,
    _require_society,
    _to_date,
    _to_utc_dt,
)
from app.services.audit_service import write_audit_log
from app.services.journal_posting_service import (
    _requires_maker_checker,
    _validate_accounting_ready,
    post_journal_entry,
    reverse_journal_entry,
)
from app.services.society_structure_service import DuplicateResourceError


def _hash_treasury_op(operation: str, payload: dict) -> str:
    canonical = json.dumps({"operation": operation, **payload}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def _resolve_mapping_coa_id(
    db: AsyncDatabase,
    soc_id: ObjectId,
    event_key: str,
    session: Optional[AsyncClientSession] = None,
) -> ObjectId:
    m = await db.society_accounting_mappings.find_one(
        tenant_query(soc_id, {"event_key": event_key}),
        session=session,
    )
    if not m:
        raise ValueError(f"Required accounting mapping '{event_key}' is not configured.")
    return m["coa_account_id"]


def _resolve_tax_amount(
    *,
    label: str,
    base_amount: Decimal,
    explicit_amount: Optional[Decimal],
    explicit_rate: Optional[Decimal],
    tax_cfg: dict,
) -> Decimal:
    enabled = bool((tax_cfg or {}).get("enabled", False))
    if explicit_amount is not None and explicit_rate is not None:
        raise ValueError(f"Provide either {label.lower()}_amount or {label.lower()}_rate_percent, not both.")
    if explicit_amount is not None and explicit_amount > Decimal("0.00"):
        if not enabled:
            raise ValueError(f"{label} is not enabled for this society.")
        return round_currency(explicit_amount)
    if explicit_rate is not None and explicit_rate > Decimal("0.00"):
        if not enabled:
            raise ValueError(f"{label} is not enabled for this society.")
        return round_currency((base_amount * explicit_rate) / Decimal("100"))
    return Decimal("0.00")


async def _verify_linked_journal(
    db: AsyncDatabase,
    soc_id: ObjectId,
    doc: dict,
    *,
    expected_source_module: str,
    expected_voucher_type: str,
    session: Optional[AsyncClientSession] = None,
) -> None:
    je_id = doc.get("journal_entry_id")
    if not je_id:
        raise ValueError("Inconsistent state: posted record has no linked journal_entry_id.")
    je = await db.journal_entries.find_one(tenant_query(soc_id, {"_id": je_id}), session=session)
    if not je:
        raise ValueError("Inconsistent state: linked journal_entry_id not found in this society.")
    if (
        je.get("society_id") != soc_id
        or je.get("source_module") != expected_source_module
        or je.get("source_id") != doc["_id"]
        or je.get("voucher_type") != expected_voucher_type
        or je.get("status") not in ("Posted", "Reversed")
    ):
        raise ValueError("Inconsistent state: linked journal does not match source record.")


async def _verify_linked_reversal_journal(
    db: AsyncDatabase,
    soc_id: ObjectId,
    doc: dict,
    *,
    expected_idempotency_key: str,
    session: Optional[AsyncClientSession] = None,
) -> None:
    orig_je_id = doc.get("journal_entry_id")
    rev_je_id = doc.get("reversal_journal_entry_id")
    if not orig_je_id or not rev_je_id:
        raise ValueError("Inconsistent reversal state: missing journal_entry_id or reversal_journal_entry_id.")
    rev_je = await db.journal_entries.find_one(tenant_query(soc_id, {"_id": rev_je_id}), session=session)
    if not rev_je:
        raise ValueError("Inconsistent reversal state: linked reversal journal not found.")
    if (
        rev_je.get("society_id") != soc_id
        or rev_je.get("voucher_type") != "Reversal"
        or rev_je.get("source_module") != "journal_reversal"
        or rev_je.get("source_id") != orig_je_id
        or rev_je.get("reverses_journal_id") != orig_je_id
        or rev_je.get("idempotency_key") != expected_idempotency_key
        or rev_je.get("status") != "Posted"
    ):
        raise ValueError("Inconsistent reversal state: linked reversal journal does not match source record.")


def _serialize_vendor_invoice(d: dict) -> dict:
    return {
        "id": str(d["_id"]),
        "society_id": str(d["society_id"]),
        "vendor_id": str(d["vendor_id"]),
        "vendor_name": d.get("vendor_name", ""),
        "invoice_no": d["invoice_no"],
        "invoice_date": _to_date(d["invoice_date"]),
        "due_date": _to_date(d.get("due_date")),
        "expense_account_id": str(d["expense_account_id"]),
        "base_amount": str(round_currency(to_decimal(d["base_amount"]))),
        "gst_amount": str(round_currency(to_decimal(d.get("gst_amount", "0.00")))),
        "tds_amount": str(round_currency(to_decimal(d.get("tds_amount", "0.00")))),
        "gross_amount": str(round_currency(to_decimal(d["gross_amount"]))),
        "net_payable": str(round_currency(to_decimal(d["net_payable"]))),
        "paid_amount": str(round_currency(to_decimal(d.get("paid_amount", "0.00")))),
        "balance_due": str(round_currency(to_decimal(d["balance_due"]))),
        "description": d["description"],
        "status": d["status"],
        "journal_entry_id": str(d["journal_entry_id"]) if d.get("journal_entry_id") else None,
        "reversal_journal_entry_id": str(d["reversal_journal_entry_id"]) if d.get("reversal_journal_entry_id") else None,
        "created_by": d.get("created_by"),
        "approved_by": d.get("approved_by"),
        "rejected_by": d.get("rejected_by"),
        "rejection_reason": d.get("rejection_reason"),
        "posted_at": d.get("posted_at"),
        "created_at": d["created_at"],
        "updated_at": d["updated_at"],
    }


def _serialize_income_expense(d: dict) -> dict:
    return {
        "id": str(d["_id"]),
        "society_id": str(d["society_id"]),
        "entry_type": d["entry_type"],
        "entry_date": _to_date(d["entry_date"]),
        "coa_account_id": str(d["coa_account_id"]),
        "bank_account_id": str(d["bank_account_id"]) if d.get("bank_account_id") else None,
        "vendor_id": str(d["vendor_id"]) if d.get("vendor_id") else None,
        "vendor_invoice_id": str(d["vendor_invoice_id"]) if d.get("vendor_invoice_id") else None,
        "payment_mode": d["payment_mode"],
        "reference_no": d.get("reference_no"),
        "party_name": d.get("party_name"),
        "amount": str(round_currency(to_decimal(d["amount"]))),
        "narration": d["narration"],
        "status": d["status"],
        "journal_entry_id": str(d["journal_entry_id"]) if d.get("journal_entry_id") else None,
        "reversal_journal_entry_id": str(d["reversal_journal_entry_id"]) if d.get("reversal_journal_entry_id") else None,
        "created_by": d.get("created_by"),
        "approved_by": d.get("approved_by"),
        "rejected_by": d.get("rejected_by"),
        "rejection_reason": d.get("rejection_reason"),
        "posted_at": d.get("posted_at"),
        "created_at": d["created_at"],
        "updated_at": d["updated_at"],
    }


# ---------------- VENDOR INVOICES ----------------

async def list_vendor_invoices(
    db: AsyncDatabase,
    society_id: Optional[ObjectId],
    *,
    status: Optional[str] = None,
    vendor_id: Optional[str] = None,
) -> dict:
    soc_id = _require_society(society_id)
    extra: Dict[str, Any] = {}
    if status:
        extra["status"] = status
    if vendor_id:
        extra["vendor_id"] = _parse_oid(vendor_id, "vendor_id")
    docs = await db.vendor_invoices.find(tenant_query(soc_id, extra)).sort("created_at", -1).to_list(length=500)
    return {"items": [_serialize_vendor_invoice(d) for d in docs], "total": len(docs)}


async def get_vendor_invoice(db: AsyncDatabase, society_id: Optional[ObjectId], invoice_id: str) -> dict:
    soc_id = _require_society(society_id)
    oid = _parse_oid(invoice_id, "invoice_id")
    doc = await db.vendor_invoices.find_one(tenant_query(soc_id, {"_id": oid}))
    if not doc:
        raise LookupError("Vendor invoice not found.")
    return _serialize_vendor_invoice(doc)


async def create_vendor_invoice(
    db: AsyncDatabase,
    society_id: Optional[ObjectId],
    req: VendorInvoiceCreateRequest,
    actor: str = "admin",
) -> dict:
    soc_id = _require_society(society_id)
    req_hash = _hash_treasury_op(
        "create_vendor_invoice",
        req.model_dump(mode="json", exclude={"idempotency_key"}),
    )

    async def _tx(s: Optional[AsyncClientSession]) -> dict:
        existing = await db.vendor_invoices.find_one(
            tenant_query(soc_id, {"idempotency_key": req.idempotency_key}),
            session=s,
        )
        if existing:
            if existing.get("request_hash") == req_hash:
                return _serialize_vendor_invoice(existing)
            raise DuplicateResourceError("Idempotency key reused with a different vendor invoice payload.")

        cfg = await _validate_accounting_ready(db, soc_id, session=s)
        go_live = _to_date(cfg.get("accounting_go_live_date"))
        if go_live is not None and req.invoice_date < go_live:
            raise ValueError(f"Vendor invoice date ({req.invoice_date}) cannot precede accounting_go_live_date ({go_live}).")

        vendor_oid = _parse_oid(req.vendor_id, "vendor_id")
        vendor = await db.vendors.find_one(tenant_query(soc_id, {"_id": vendor_oid}), session=s)
        if not vendor or vendor.get("status") != "Active":
            raise ValueError("Active vendor not found in this society.")

        exp_oid = _parse_oid(req.expense_account_id, "expense_account_id")
        exp_coa = await db.chart_of_accounts.find_one(tenant_query(soc_id, {"_id": exp_oid}), session=s)
        if not exp_coa or not exp_coa.get("is_active", True):
            raise ValueError("Active expense account not found in this society.")
        if exp_coa.get("account_group") not in ("Expense", "Asset"):
            raise ValueError("Vendor invoice account must be an Expense or Asset account.")
        if exp_coa.get("is_protected_control", False):
            raise PermissionError("Protected control account cannot be used as vendor invoice expense account.")

        base_amt = round_currency(req.base_amount)
        gst_amt = _resolve_tax_amount(
            label="GST",
            base_amount=base_amt,
            explicit_amount=req.gst_amount,
            explicit_rate=req.gst_rate_percent,
            tax_cfg=cfg.get("gst_config") or {},
        )
        tds_amt = _resolve_tax_amount(
            label="TDS",
            base_amount=base_amt,
            explicit_amount=req.tds_amount,
            explicit_rate=req.tds_rate_percent,
            tax_cfg=cfg.get("tds_config") or {},
        )
        gross_amt = round_currency(base_amt + gst_amt)
        net_payable = round_currency(gross_amt - tds_amt)
        if net_payable <= Decimal("0.00"):
            raise ValueError("Net payable after TDS must be greater than zero.")

        if gst_amt > Decimal("0.00"):
            await _resolve_mapping_coa_id(db, soc_id, "input_tax_credit", session=s)
        if tds_amt > Decimal("0.00"):
            await _resolve_mapping_coa_id(db, soc_id, "tax_payable", session=s)
        await _resolve_mapping_coa_id(db, soc_id, "vendor_payable", session=s)

        now = datetime.now(timezone.utc)
        initial_status = (
            "Pending_Approval"
            if _requires_maker_checker(cfg, "vendor_invoices", net_payable)
            else "Draft"
        )
        doc = {
            "society_id": soc_id,
            "idempotency_key": req.idempotency_key,
            "request_hash": req_hash,
            "vendor_id": vendor_oid,
            "vendor_name": vendor["name"],
            "invoice_no": req.invoice_no.strip(),
            "invoice_date": _to_utc_dt(req.invoice_date),
            "due_date": _to_utc_dt(req.due_date),
            "expense_account_id": exp_oid,
            "base_amount": to_decimal128(base_amt),
            "gst_amount": to_decimal128(gst_amt),
            "tds_amount": to_decimal128(tds_amt),
            "gross_amount": to_decimal128(gross_amt),
            "net_payable": to_decimal128(net_payable),
            "paid_amount": to_decimal128("0.00"),
            "balance_due": to_decimal128(net_payable),
            "description": req.description.strip(),
            "status": initial_status,
            "version": 1,
            "journal_entry_id": None,
            "reversal_journal_entry_id": None,
            "reversal_idempotency_key": None,
            "created_by": actor,
            "approved_by": None,
            "rejected_by": None,
            "rejection_reason": None,
            "posted_at": None,
            "created_at": now,
            "updated_at": now,
        }
        try:
            res = await db.vendor_invoices.insert_one(doc, session=s)
            doc["_id"] = res.inserted_id
        except DuplicateKeyError:
            raise DuplicateResourceError(f"Duplicate vendor invoice or idempotency key for '{req.invoice_no}'.")

        await write_audit_log(
            db,
            action="accounting.vendor_invoice.created",
            entity_type="vendor_invoices",
            entity_id=doc["_id"],
            actor=actor,
            metadata={"invoice_no": doc["invoice_no"], "net_payable": str(net_payable), "status": initial_status},
            session=s,
            society_id=soc_id,
        )
        return _serialize_vendor_invoice(doc)

    if isinstance(db, AsyncDatabase):
        try:
            return await run_in_transaction(db.client, _tx)
        except DuplicateResourceError:
            found = await db.vendor_invoices.find_one(
                tenant_query(soc_id, {"idempotency_key": req.idempotency_key})
            )
            if found:
                if found.get("request_hash") == req_hash:
                    return _serialize_vendor_invoice(found)
                raise DuplicateResourceError("Idempotency key reused with a different vendor invoice payload.")
            raise
    return await _tx(None)


async def _post_vendor_invoice_tx(
    db: AsyncDatabase,
    soc_id: ObjectId,
    inv_oid: ObjectId,
    *,
    require_approval: bool,
    actor: str,
    s: Optional[AsyncClientSession],
) -> dict:
    inv = await db.vendor_invoices.find_one(tenant_query(soc_id, {"_id": inv_oid}), session=s)
    if not inv:
        raise LookupError("Vendor invoice not found.")
    if inv.get("status") in ("Approved", "Partially_Paid", "Paid", "Reversed"):
        await _verify_linked_journal(
            db, soc_id, inv, expected_source_module="vendor_invoice", expected_voucher_type="Billing", session=s
        )
        return _serialize_vendor_invoice(inv)

    cfg = await _validate_accounting_ready(db, soc_id, session=s)
    net_payable = round_currency(to_decimal(inv["net_payable"]))
    needs_mc = _requires_maker_checker(cfg, "vendor_invoices", net_payable)

    if require_approval:
        if inv.get("status") != "Pending_Approval":
            raise ValueError("Only Pending_Approval vendor invoices can be approved.")
        mc = (cfg.get("maker_checker") or {}).get("vendor_invoices") or {}
        if needs_mc and mc.get("require_distinct_approver", True) and actor == inv.get("created_by"):
            raise PermissionError("Maker-checker policy prohibits approving your own vendor invoice.")
    else:
        if inv.get("status") != "Draft":
            raise ValueError("Only Draft vendor invoices can be directly posted.")
        if needs_mc:
            raise PermissionError("Maker-checker approval is required for this vendor invoice.")

    base_amt = round_currency(to_decimal(inv["base_amount"]))
    gst_amt = round_currency(to_decimal(inv.get("gst_amount", "0.00")))
    tds_amt = round_currency(to_decimal(inv.get("tds_amount", "0.00")))
    ap_coa_id = await _resolve_mapping_coa_id(db, soc_id, "vendor_payable", session=s)

    lines: List[dict] = [
        {
            "coa_account_id": str(inv["expense_account_id"]),
            "debit": base_amt,
            "credit": Decimal("0.00"),
            "description": inv["description"],
            "party_type": "vendor",
            "party_id": str(inv["vendor_id"]),
            "reference": inv["invoice_no"],
        }
    ]
    if gst_amt > Decimal("0.00"):
        itc_coa_id = await _resolve_mapping_coa_id(db, soc_id, "input_tax_credit", session=s)
        lines.append({
            "coa_account_id": str(itc_coa_id),
            "debit": gst_amt,
            "credit": Decimal("0.00"),
            "description": f"Input Tax Credit ({inv['invoice_no']})",
            "party_type": "vendor",
            "party_id": str(inv["vendor_id"]),
            "reference": inv["invoice_no"],
        })
    lines.append({
        "coa_account_id": str(ap_coa_id),
        "debit": Decimal("0.00"),
        "credit": net_payable,
        "description": f"Vendor Payable ({inv['vendor_name']} - {inv['invoice_no']})",
        "party_type": "vendor",
        "party_id": str(inv["vendor_id"]),
        "reference": inv["invoice_no"],
    })
    if tds_amt > Decimal("0.00"):
        tax_pay_coa_id = await _resolve_mapping_coa_id(db, soc_id, "tax_payable", session=s)
        lines.append({
            "coa_account_id": str(tax_pay_coa_id),
            "debit": Decimal("0.00"),
            "credit": tds_amt,
            "description": f"TDS Payable ({inv['invoice_no']})",
            "party_type": "vendor",
            "party_id": str(inv["vendor_id"]),
            "reference": inv["invoice_no"],
        })

    je = await post_journal_entry(
        db,
        society_id=soc_id,
        voucher_type="Billing",
        journal_date=_to_date(inv["invoice_date"]),
        narration=f"Vendor Invoice {inv['invoice_no']} ({inv['vendor_name']})",
        lines=lines,
        source_module="vendor_invoice",
        source_id=inv_oid,
        actor=inv.get("created_by") or actor,
        approved_by=actor,
        allow_control_accounts=True,
        session=s,
    )

    now = datetime.now(timezone.utc)
    upd = await db.vendor_invoices.update_one(
        tenant_query(soc_id, {"_id": inv_oid, "status": inv["status"], "version": int(inv.get("version", 0))}),
        {
            "$set": {
                "status": "Approved",
                "journal_entry_id": ObjectId(je["id"]),
                "approved_by": actor,
                "posted_at": now,
                "updated_at": now,
            },
            "$inc": {"version": 1},
        },
        session=s,
    )
    if getattr(upd, "modified_count", 0) != 1:
        raise DuplicateResourceError("Vendor invoice state changed concurrently.")
    updated = await db.vendor_invoices.find_one(tenant_query(soc_id, {"_id": inv_oid}), session=s)
    await write_audit_log(
        db,
        action="accounting.vendor_invoice.posted",
        entity_type="vendor_invoices",
        entity_id=inv_oid,
        actor=actor,
        metadata={"invoice_no": inv["invoice_no"], "journal_entry_id": je["id"]},
        session=s,
        society_id=soc_id,
    )
    return _serialize_vendor_invoice(updated)


async def approve_vendor_invoice(
    db: AsyncDatabase, society_id: Optional[ObjectId], invoice_id: str, actor: str = "admin"
) -> dict:
    soc_id = _require_society(society_id)
    inv_oid = _parse_oid(invoice_id, "invoice_id")
    if isinstance(db, AsyncDatabase):
        try:
            return await run_in_transaction(
                db.client, lambda s: _post_vendor_invoice_tx(db, soc_id, inv_oid, require_approval=True, actor=actor, s=s)
            )
        except DuplicateResourceError:
            found = await db.vendor_invoices.find_one(tenant_query(soc_id, {"_id": inv_oid}))
            if found and found.get("status") in ("Approved", "Partially_Paid", "Paid", "Reversed"):
                await _verify_linked_journal(
                    db, soc_id, found, expected_source_module="vendor_invoice", expected_voucher_type="Billing"
                )
                return _serialize_vendor_invoice(found)
            raise
    return await _post_vendor_invoice_tx(db, soc_id, inv_oid, require_approval=True, actor=actor, s=None)


async def post_vendor_invoice(
    db: AsyncDatabase, society_id: Optional[ObjectId], invoice_id: str, actor: str = "admin"
) -> dict:
    soc_id = _require_society(society_id)
    inv_oid = _parse_oid(invoice_id, "invoice_id")
    if isinstance(db, AsyncDatabase):
        try:
            return await run_in_transaction(
                db.client, lambda s: _post_vendor_invoice_tx(db, soc_id, inv_oid, require_approval=False, actor=actor, s=s)
            )
        except DuplicateResourceError:
            found = await db.vendor_invoices.find_one(tenant_query(soc_id, {"_id": inv_oid}))
            if found and found.get("status") in ("Approved", "Partially_Paid", "Paid", "Reversed"):
                await _verify_linked_journal(
                    db, soc_id, found, expected_source_module="vendor_invoice", expected_voucher_type="Billing"
                )
                return _serialize_vendor_invoice(found)
            raise
    return await _post_vendor_invoice_tx(db, soc_id, inv_oid, require_approval=False, actor=actor, s=None)


async def reject_vendor_invoice(
    db: AsyncDatabase, society_id: Optional[ObjectId], invoice_id: str, reason: Optional[str], actor: str = "admin"
) -> dict:
    soc_id = _require_society(society_id)
    inv_oid = _parse_oid(invoice_id, "invoice_id")
    if not reason or len(reason.strip()) < 3:
        raise ValueError("Rejection reason (at least 3 characters) is required.")

    async def _tx(s: Optional[AsyncClientSession]) -> dict:
        inv = await db.vendor_invoices.find_one(tenant_query(soc_id, {"_id": inv_oid}), session=s)
        if not inv:
            raise LookupError("Vendor invoice not found.")
        if inv.get("status") not in ("Draft", "Pending_Approval"):
            raise ValueError("Only Draft or Pending_Approval vendor invoices can be rejected.")

        upd = await db.vendor_invoices.update_one(
            tenant_query(soc_id, {"_id": inv_oid, "status": inv["status"], "version": int(inv.get("version", 0))}),
            {
                "$set": {
                    "status": "Rejected",
                    "rejected_by": actor,
                    "rejection_reason": reason.strip(),
                    "updated_at": datetime.now(timezone.utc),
                },
                "$inc": {"version": 1},
            },
            session=s,
        )
        if getattr(upd, "modified_count", 0) != 1:
            raise DuplicateResourceError("Vendor invoice state changed concurrently during rejection.")
        updated = await db.vendor_invoices.find_one(tenant_query(soc_id, {"_id": inv_oid}), session=s)
        await write_audit_log(
            db,
            action="accounting.vendor_invoice.rejected",
            entity_type="vendor_invoices",
            entity_id=inv_oid,
            actor=actor,
            metadata={"reason": reason.strip()},
            session=s,
            society_id=soc_id,
        )
        return _serialize_vendor_invoice(updated)

    if isinstance(db, AsyncDatabase):
        return await run_in_transaction(db.client, _tx)
    return await _tx(None)


async def reverse_vendor_invoice(
    db: AsyncDatabase,
    society_id: Optional[ObjectId],
    invoice_id: str,
    *,
    idempotency_key: str,
    reason: str,
    reversal_date: Optional[date] = None,
    actor: str = "admin",
) -> dict:
    soc_id = _require_society(society_id)
    inv_oid = _parse_oid(invoice_id, "invoice_id")

    async def _tx(s: Optional[AsyncClientSession]) -> dict:
        other_rev = await db.vendor_invoices.find_one(
            tenant_query(soc_id, {"reversal_idempotency_key": idempotency_key, "_id": {"$ne": inv_oid}}),
            session=s,
        )
        if other_rev:
            raise DuplicateResourceError("Reversal idempotency key is already used for a different vendor invoice.")

        inv = await db.vendor_invoices.find_one(tenant_query(soc_id, {"_id": inv_oid}), session=s)
        if not inv:
            raise LookupError("Vendor invoice not found.")

        if inv.get("status") == "Reversed":
            if inv.get("reversal_idempotency_key") == idempotency_key:
                await _verify_linked_reversal_journal(
                    db, soc_id, inv, expected_idempotency_key=idempotency_key, session=s
                )
                return _serialize_vendor_invoice(inv)
            raise DuplicateResourceError("Vendor invoice has already been reversed.")

        if inv.get("status") not in ("Approved",):
            raise ValueError("Only Approved unpaid vendor invoices can be reversed.")
        if to_decimal(inv.get("paid_amount", "0.00")) > Decimal("0.00"):
            raise ValueError("Cannot reverse a vendor invoice with recorded payments; reverse payments first.")

        rev_je = await reverse_journal_entry(
            db,
            soc_id,
            str(inv["journal_entry_id"]),
            idempotency_key=idempotency_key,
            reason=reason,
            reversal_date=reversal_date,
            actor=actor,
            session=s,
        )
        upd = await db.vendor_invoices.update_one(
            tenant_query(soc_id, {"_id": inv_oid, "status": "Approved", "version": int(inv.get("version", 0))}),
            {
                "$set": {
                    "status": "Reversed",
                    "reversal_journal_entry_id": ObjectId(rev_je["id"]),
                    "reversal_idempotency_key": idempotency_key,
                    "updated_at": datetime.now(timezone.utc),
                },
                "$inc": {"version": 1},
            },
            session=s,
        )
        if getattr(upd, "modified_count", 0) != 1:
            raise DuplicateResourceError("Vendor invoice was already reversed concurrently.")
        updated = await db.vendor_invoices.find_one(tenant_query(soc_id, {"_id": inv_oid}), session=s)
        await write_audit_log(
            db,
            action="accounting.vendor_invoice.reversed",
            entity_type="vendor_invoices",
            entity_id=inv_oid,
            actor=actor,
            metadata={"invoice_no": inv["invoice_no"], "reversal_journal_entry_id": rev_je["id"], "reason": reason},
            session=s,
            society_id=soc_id,
        )
        return _serialize_vendor_invoice(updated)

    if isinstance(db, AsyncDatabase):
        try:
            return await run_in_transaction(db.client, _tx)
        except DuplicateResourceError:
            found = await db.vendor_invoices.find_one(tenant_query(soc_id, {"_id": inv_oid}))
            if (
                found
                and found.get("status") == "Reversed"
                and found.get("reversal_idempotency_key") == idempotency_key
            ):
                await _verify_linked_reversal_journal(
                    db, soc_id, found, expected_idempotency_key=idempotency_key
                )
                return _serialize_vendor_invoice(found)
            raise
    return await _tx(None)


# ---------------- INCOME & EXPENSES ----------------

async def list_income_expenses(
    db: AsyncDatabase,
    society_id: Optional[ObjectId],
    *,
    entry_type: Optional[str] = None,
    status: Optional[str] = None,
) -> dict:
    soc_id = _require_society(society_id)
    extra: Dict[str, Any] = {}
    if entry_type:
        extra["entry_type"] = entry_type
    if status:
        extra["status"] = status
    docs = await db.income_expenses.find(tenant_query(soc_id, extra)).sort("created_at", -1).to_list(length=500)
    return {"items": [_serialize_income_expense(d) for d in docs], "total": len(docs)}


async def create_income_expense(
    db: AsyncDatabase,
    society_id: Optional[ObjectId],
    req: IncomeExpenseCreateRequest,
    actor: str = "admin",
) -> dict:
    soc_id = _require_society(society_id)
    req_hash = _hash_treasury_op(
        "create_income_expense",
        req.model_dump(mode="json", exclude={"idempotency_key"}),
    )

    async def _tx(s: Optional[AsyncClientSession]) -> dict:
        existing = await db.income_expenses.find_one(
            tenant_query(soc_id, {"idempotency_key": req.idempotency_key}),
            session=s,
        )
        if existing:
            if existing.get("request_hash") == req_hash:
                return _serialize_income_expense(existing)
            raise DuplicateResourceError("Idempotency key reused with a different income/expense payload.")

        cfg = await _validate_accounting_ready(db, soc_id, session=s)
        go_live = _to_date(cfg.get("accounting_go_live_date"))
        if go_live is not None and req.entry_date < go_live:
            raise ValueError(f"Entry date ({req.entry_date}) cannot precede accounting_go_live_date ({go_live}).")

        bank_oid: Optional[ObjectId] = None
        if req.bank_account_id:
            bank_oid = _parse_oid(req.bank_account_id, "bank_account_id")
            bank = await db.bank_accounts.find_one(tenant_query(soc_id, {"_id": bank_oid}), session=s)
            if not bank or not bank.get("is_active", True):
                raise ValueError("Active bank account not found in this society.")

        vendor_oid: Optional[ObjectId] = None
        if req.vendor_id:
            vendor_oid = _parse_oid(req.vendor_id, "vendor_id")
            vendor = await db.vendors.find_one(tenant_query(soc_id, {"_id": vendor_oid}), session=s)
            if not vendor:
                raise ValueError("Vendor not found in this society.")

        vi_oid: Optional[ObjectId] = None
        if req.vendor_invoice_id:
            if req.entry_type != "Expense":
                raise ValueError("vendor_invoice_id is only valid for Expense entries.")
            vi_oid = _parse_oid(req.vendor_invoice_id, "vendor_invoice_id")
            vi = await db.vendor_invoices.find_one(tenant_query(soc_id, {"_id": vi_oid}), session=s)
            if not vi or vi.get("status") not in ("Approved", "Partially_Paid"):
                raise ValueError("Approved or Partially_Paid vendor invoice not found.")
            if round_currency(req.amount) > round_currency(to_decimal(vi["balance_due"])):
                raise ValueError("Payment amount exceeds vendor invoice balance_due.")
            coa_oid = await _resolve_mapping_coa_id(db, soc_id, "vendor_payable", session=s)
            vendor_oid = vi["vendor_id"]
        else:
            if not req.coa_account_id:
                raise ValueError("coa_account_id is required.")
            coa_oid = _parse_oid(req.coa_account_id, "coa_account_id")
            coa = await db.chart_of_accounts.find_one(tenant_query(soc_id, {"_id": coa_oid}), session=s)
            if not coa or not coa.get("is_active", True):
                raise ValueError("Active COA account not found in this society.")
            if coa.get("is_protected_control", False):
                raise PermissionError("Protected control accounts cannot be directly selected on income/expense entries.")
            expected = ("Income",) if req.entry_type == "Income" else ("Expense", "Asset")
            if coa.get("account_group") not in expected:
                raise ValueError(f"Account group '{coa.get('account_group')}' is incompatible with '{req.entry_type}'.")

        amt = round_currency(req.amount)
        needs_mc = req.entry_type == "Expense" and _requires_maker_checker(cfg, "expenses", amt)
        initial_status = "Pending_Approval" if needs_mc else "Draft"
        now = datetime.now(timezone.utc)

        doc = {
            "society_id": soc_id,
            "idempotency_key": req.idempotency_key,
            "request_hash": req_hash,
            "entry_type": req.entry_type,
            "entry_date": _to_utc_dt(req.entry_date),
            "coa_account_id": coa_oid,
            "bank_account_id": bank_oid,
            "vendor_id": vendor_oid,
            "vendor_invoice_id": vi_oid,
            "payment_mode": req.payment_mode,
            "reference_no": req.reference_no.strip() if req.reference_no else None,
            "party_name": req.party_name.strip() if req.party_name else None,
            "amount": to_decimal128(amt),
            "narration": req.narration.strip(),
            "status": initial_status,
            "version": 1,
            "journal_entry_id": None,
            "reversal_journal_entry_id": None,
            "reversal_idempotency_key": None,
            "created_by": actor,
            "approved_by": None,
            "rejected_by": None,
            "rejection_reason": None,
            "posted_at": None,
            "created_at": now,
            "updated_at": now,
        }
        try:
            res = await db.income_expenses.insert_one(doc, session=s)
            doc["_id"] = res.inserted_id
        except DuplicateKeyError:
            raise DuplicateResourceError("Duplicate income/expense idempotency key or constraint.")

        await write_audit_log(
            db,
            action="accounting.income_expense.created",
            entity_type="income_expenses",
            entity_id=doc["_id"],
            actor=actor,
            metadata={"entry_type": req.entry_type, "amount": str(amt), "status": initial_status},
            session=s,
            society_id=soc_id,
        )
        return _serialize_income_expense(doc)

    if isinstance(db, AsyncDatabase):
        try:
            return await run_in_transaction(db.client, _tx)
        except DuplicateResourceError:
            found = await db.income_expenses.find_one(
                tenant_query(soc_id, {"idempotency_key": req.idempotency_key})
            )
            if found:
                if found.get("request_hash") == req_hash:
                    return _serialize_income_expense(found)
                raise DuplicateResourceError("Idempotency key reused with a different income/expense payload.")
            raise
    return await _tx(None)


async def _post_income_expense_tx(
    db: AsyncDatabase,
    soc_id: ObjectId,
    ie_oid: ObjectId,
    *,
    require_approval: bool,
    actor: str,
    s: Optional[AsyncClientSession],
) -> dict:
    doc = await db.income_expenses.find_one(tenant_query(soc_id, {"_id": ie_oid}), session=s)
    if not doc:
        raise LookupError("Income/Expense entry not found.")
    if doc.get("status") in ("Posted", "Reversed"):
        exp_src = "income" if doc["entry_type"] == "Income" else ("vendor_payment" if doc.get("vendor_invoice_id") else "expense")
        exp_vt = "Receipt" if doc["entry_type"] == "Income" else "Payment"
        await _verify_linked_journal(
            db, soc_id, doc, expected_source_module=exp_src, expected_voucher_type=exp_vt, session=s
        )
        return _serialize_income_expense(doc)

    cfg = await _validate_accounting_ready(db, soc_id, session=s)
    amt = round_currency(to_decimal(doc["amount"]))
    needs_mc = doc["entry_type"] == "Expense" and _requires_maker_checker(cfg, "expenses", amt)

    if require_approval:
        if doc.get("status") != "Pending_Approval":
            raise ValueError("Only Pending_Approval entries can be approved.")
        mc = (cfg.get("maker_checker") or {}).get("expenses") or {}
        if needs_mc and mc.get("require_distinct_approver", True) and actor == doc.get("created_by"):
            raise PermissionError("Maker-checker policy prohibits approving your own expense.")
    else:
        if doc.get("status") != "Draft":
            raise ValueError("Only Draft entries can be directly posted.")
        if needs_mc:
            raise PermissionError("Maker-checker approval is required for this expense.")

    if doc.get("bank_account_id"):
        bank = await db.bank_accounts.find_one(tenant_query(soc_id, {"_id": doc["bank_account_id"]}), session=s)
        if not bank or not bank.get("is_active", True):
            raise ValueError("Linked bank account is missing or inactive.")
        cash_bank_coa_id = bank["coa_account_id"]
    elif doc.get("payment_mode") == "Cash":
        cash_bank_coa_id = await _resolve_mapping_coa_id(db, soc_id, "cash", session=s)
    else:
        cash_bank_coa_id = await _resolve_mapping_coa_id(db, soc_id, "bank", session=s)

    if doc.get("vendor_invoice_id"):
        vi_oid = doc["vendor_invoice_id"]
        vi = await db.vendor_invoices.find_one(tenant_query(soc_id, {"_id": vi_oid}), session=s)
        if not vi or vi.get("status") not in ("Approved", "Partially_Paid"):
            raise ValueError("Vendor invoice is not payable.")
        vi_bal = round_currency(to_decimal(vi["balance_due"]))
        if amt > vi_bal:
            raise ValueError("Payment amount exceeds vendor invoice balance_due.")
        prev_paid = round_currency(to_decimal(vi.get("paid_amount", "0.00")))
        new_paid = round_currency(prev_paid + amt)
        net_payable = round_currency(to_decimal(vi["net_payable"]))
        if new_paid > net_payable:
            raise ValueError("Total recorded payments cannot exceed invoice net_payable.")
        new_bal = round_currency(vi_bal - amt)
        new_vi_status = "Paid" if new_bal <= Decimal("0.00") else "Partially_Paid"

        vi_filter = tenant_query(
            soc_id,
            {
                "_id": vi_oid,
                "status": vi["status"],
                "paid_amount": vi.get("paid_amount", to_decimal128("0.00")),
                "balance_due": vi["balance_due"],
                "version": int(vi.get("version", 0)),
            },
        )
        vi_upd = await db.vendor_invoices.update_one(
            vi_filter,
            {
                "$set": {
                    "paid_amount": to_decimal128(new_paid),
                    "balance_due": to_decimal128(new_bal),
                    "status": new_vi_status,
                    "updated_at": datetime.now(timezone.utc),
                },
                "$inc": {"version": 1},
            },
            session=s,
        )
        if getattr(vi_upd, "modified_count", 0) != 1:
            raise OptimisticConcurrencyError("Vendor invoice was modified concurrently during payment; retrying.")

    if doc["entry_type"] == "Income":
        voucher_type = "Receipt"
        source_module = "income"
        lines = [
            {"coa_account_id": str(cash_bank_coa_id), "debit": amt, "credit": Decimal("0.00"), "description": doc["narration"], "reference": doc.get("reference_no")},
            {"coa_account_id": str(doc["coa_account_id"]), "debit": Decimal("0.00"), "credit": amt, "description": doc["narration"], "reference": doc.get("reference_no")},
        ]
    else:
        voucher_type = "Payment"
        source_module = "vendor_payment" if doc.get("vendor_invoice_id") else "expense"
        lines = [
            {"coa_account_id": str(doc["coa_account_id"]), "debit": amt, "credit": Decimal("0.00"), "description": doc["narration"], "party_type": "vendor" if doc.get("vendor_id") else None, "party_id": str(doc["vendor_id"]) if doc.get("vendor_id") else None, "reference": doc.get("reference_no")},
            {"coa_account_id": str(cash_bank_coa_id), "debit": Decimal("0.00"), "credit": amt, "description": doc["narration"], "reference": doc.get("reference_no")},
        ]

    je = await post_journal_entry(
        db,
        society_id=soc_id,
        voucher_type=voucher_type,
        journal_date=_to_date(doc["entry_date"]),
        narration=doc["narration"],
        lines=lines,
        source_module=source_module,
        source_id=ie_oid,
        actor=doc.get("created_by") or actor,
        approved_by=actor,
        allow_control_accounts=True,
        session=s,
    )

    now = datetime.now(timezone.utc)
    upd = await db.income_expenses.update_one(
        tenant_query(soc_id, {"_id": ie_oid, "status": doc["status"], "version": int(doc.get("version", 0))}),
        {
            "$set": {
                "status": "Posted",
                "journal_entry_id": ObjectId(je["id"]),
                "approved_by": actor,
                "posted_at": now,
                "updated_at": now,
            },
            "$inc": {"version": 1},
        },
        session=s,
    )
    if getattr(upd, "modified_count", 0) != 1:
        raise DuplicateResourceError("Income/Expense entry state changed concurrently.")
    updated = await db.income_expenses.find_one(tenant_query(soc_id, {"_id": ie_oid}), session=s)
    await write_audit_log(
        db,
        action="accounting.income_expense.posted",
        entity_type="income_expenses",
        entity_id=ie_oid,
        actor=actor,
        metadata={"entry_type": doc["entry_type"], "amount": str(amt), "journal_entry_id": je["id"]},
        session=s,
        society_id=soc_id,
    )
    return _serialize_income_expense(updated)


async def approve_income_expense(
    db: AsyncDatabase, society_id: Optional[ObjectId], entry_id: str, actor: str = "admin"
) -> dict:
    soc_id = _require_society(society_id)
    ie_oid = _parse_oid(entry_id, "entry_id")
    if isinstance(db, AsyncDatabase):
        try:
            return await run_in_transaction(
                db.client, lambda s: _post_income_expense_tx(db, soc_id, ie_oid, require_approval=True, actor=actor, s=s)
            )
        except DuplicateResourceError:
            found = await db.income_expenses.find_one(tenant_query(soc_id, {"_id": ie_oid}))
            if found and found.get("status") in ("Posted", "Reversed"):
                exp_src = "income" if found["entry_type"] == "Income" else ("vendor_payment" if found.get("vendor_invoice_id") else "expense")
                exp_vt = "Receipt" if found["entry_type"] == "Income" else "Payment"
                await _verify_linked_journal(
                    db, soc_id, found, expected_source_module=exp_src, expected_voucher_type=exp_vt
                )
                return _serialize_income_expense(found)
            raise
    return await _post_income_expense_tx(db, soc_id, ie_oid, require_approval=True, actor=actor, s=None)


async def post_income_expense(
    db: AsyncDatabase, society_id: Optional[ObjectId], entry_id: str, actor: str = "admin"
) -> dict:
    soc_id = _require_society(society_id)
    ie_oid = _parse_oid(entry_id, "entry_id")
    if isinstance(db, AsyncDatabase):
        try:
            return await run_in_transaction(
                db.client, lambda s: _post_income_expense_tx(db, soc_id, ie_oid, require_approval=False, actor=actor, s=s)
            )
        except DuplicateResourceError:
            found = await db.income_expenses.find_one(tenant_query(soc_id, {"_id": ie_oid}))
            if found and found.get("status") in ("Posted", "Reversed"):
                exp_src = "income" if found["entry_type"] == "Income" else ("vendor_payment" if found.get("vendor_invoice_id") else "expense")
                exp_vt = "Receipt" if found["entry_type"] == "Income" else "Payment"
                await _verify_linked_journal(
                    db, soc_id, found, expected_source_module=exp_src, expected_voucher_type=exp_vt
                )
                return _serialize_income_expense(found)
            raise
    return await _post_income_expense_tx(db, soc_id, ie_oid, require_approval=False, actor=actor, s=None)


async def reject_income_expense(
    db: AsyncDatabase, society_id: Optional[ObjectId], entry_id: str, reason: Optional[str], actor: str = "admin"
) -> dict:
    soc_id = _require_society(society_id)
    ie_oid = _parse_oid(entry_id, "entry_id")
    if not reason or len(reason.strip()) < 3:
        raise ValueError("Rejection reason (at least 3 characters) is required.")

    async def _tx(s: Optional[AsyncClientSession]) -> dict:
        doc = await db.income_expenses.find_one(tenant_query(soc_id, {"_id": ie_oid}), session=s)
        if not doc:
            raise LookupError("Income/Expense entry not found.")
        if doc.get("status") not in ("Draft", "Pending_Approval"):
            raise ValueError("Only Draft or Pending_Approval entries can be rejected.")

        upd = await db.income_expenses.update_one(
            tenant_query(soc_id, {"_id": ie_oid, "status": doc["status"], "version": int(doc.get("version", 0))}),
            {
                "$set": {
                    "status": "Rejected",
                    "rejected_by": actor,
                    "rejection_reason": reason.strip(),
                    "updated_at": datetime.now(timezone.utc),
                },
                "$inc": {"version": 1},
            },
            session=s,
        )
        if getattr(upd, "modified_count", 0) != 1:
            raise DuplicateResourceError("Income/Expense entry state changed concurrently during rejection.")
        updated = await db.income_expenses.find_one(tenant_query(soc_id, {"_id": ie_oid}), session=s)
        await write_audit_log(
            db,
            action="accounting.income_expense.rejected",
            entity_type="income_expenses",
            entity_id=ie_oid,
            actor=actor,
            metadata={"reason": reason.strip()},
            session=s,
            society_id=soc_id,
        )
        return _serialize_income_expense(updated)

    if isinstance(db, AsyncDatabase):
        return await run_in_transaction(db.client, _tx)
    return await _tx(None)


async def reverse_income_expense(
    db: AsyncDatabase,
    society_id: Optional[ObjectId],
    entry_id: str,
    *,
    idempotency_key: str,
    reason: str,
    reversal_date: Optional[date] = None,
    actor: str = "admin",
) -> dict:
    soc_id = _require_society(society_id)
    ie_oid = _parse_oid(entry_id, "entry_id")

    async def _tx(s: Optional[AsyncClientSession]) -> dict:
        other_rev = await db.income_expenses.find_one(
            tenant_query(soc_id, {"reversal_idempotency_key": idempotency_key, "_id": {"$ne": ie_oid}}),
            session=s,
        )
        if other_rev:
            raise DuplicateResourceError("Reversal idempotency key is already used for a different entry.")

        doc = await db.income_expenses.find_one(tenant_query(soc_id, {"_id": ie_oid}), session=s)
        if not doc:
            raise LookupError("Income/Expense entry not found.")

        if doc.get("status") == "Reversed":
            if doc.get("reversal_idempotency_key") == idempotency_key:
                await _verify_linked_reversal_journal(
                    db, soc_id, doc, expected_idempotency_key=idempotency_key, session=s
                )
                return _serialize_income_expense(doc)
            raise DuplicateResourceError("Entry has already been reversed.")

        if doc.get("status") != "Posted":
            raise ValueError("Only Posted entries can be reversed.")

        rev_je = await reverse_journal_entry(
            db,
            soc_id,
            str(doc["journal_entry_id"]),
            idempotency_key=idempotency_key,
            reason=reason,
            reversal_date=reversal_date,
            actor=actor,
            session=s,
        )

        if doc.get("vendor_invoice_id"):
            vi_oid = doc["vendor_invoice_id"]
            vi = await db.vendor_invoices.find_one(tenant_query(soc_id, {"_id": vi_oid}), session=s)
            if vi:
                amt = round_currency(to_decimal(doc["amount"]))
                prev_paid = round_currency(to_decimal(vi.get("paid_amount", "0.00")))
                new_paid = max(Decimal("0.00"), round_currency(prev_paid - amt))
                new_bal = round_currency(to_decimal(vi["balance_due"]) + amt)
                new_vi_status = "Approved" if new_paid == Decimal("0.00") else "Partially_Paid"
                vi_upd = await db.vendor_invoices.update_one(
                    tenant_query(
                        soc_id,
                        {
                            "_id": vi_oid,
                            "status": vi["status"],
                            "version": int(vi.get("version", 0)),
                        },
                    ),
                    {
                        "$set": {
                            "paid_amount": to_decimal128(new_paid),
                            "balance_due": to_decimal128(new_bal),
                            "status": new_vi_status,
                            "updated_at": datetime.now(timezone.utc),
                        },
                        "$inc": {"version": 1},
                    },
                    session=s,
                )
                if getattr(vi_upd, "modified_count", 0) != 1:
                    raise OptimisticConcurrencyError("Vendor invoice modified concurrently during reversal; retrying.")

        upd = await db.income_expenses.update_one(
            tenant_query(soc_id, {"_id": ie_oid, "status": "Posted", "version": int(doc.get("version", 0))}),
            {
                "$set": {
                    "status": "Reversed",
                    "reversal_journal_entry_id": ObjectId(rev_je["id"]),
                    "reversal_idempotency_key": idempotency_key,
                    "updated_at": datetime.now(timezone.utc),
                },
                "$inc": {"version": 1},
            },
            session=s,
        )
        if getattr(upd, "modified_count", 0) != 1:
            raise DuplicateResourceError("Entry was already reversed concurrently.")
        updated = await db.income_expenses.find_one(tenant_query(soc_id, {"_id": ie_oid}), session=s)
        await write_audit_log(
            db,
            action="accounting.income_expense.reversed",
            entity_type="income_expenses",
            entity_id=ie_oid,
            actor=actor,
            metadata={"entry_type": doc["entry_type"], "reversal_journal_entry_id": rev_je["id"], "reason": reason},
            session=s,
            society_id=soc_id,
        )
        return _serialize_income_expense(updated)

    if isinstance(db, AsyncDatabase):
        try:
            return await run_in_transaction(db.client, _tx)
        except DuplicateResourceError:
            found = await db.income_expenses.find_one(tenant_query(soc_id, {"_id": ie_oid}))
            if (
                found
                and found.get("status") == "Reversed"
                and found.get("reversal_idempotency_key") == idempotency_key
            ):
                await _verify_linked_reversal_journal(
                    db, soc_id, found, expected_idempotency_key=idempotency_key
                )
                return _serialize_income_expense(found)
            raise
    return await _tx(None)
