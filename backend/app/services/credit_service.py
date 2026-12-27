import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List
from bson import ObjectId
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.asynchronous.database import AsyncDatabase

from app.db.client import get_client
from app.db.decimal_utils import round_currency, to_decimal, to_decimal128
from app.db.tenant import tenant_query
from app.db.tx_utils import OptimisticConcurrencyError, run_in_transaction
from app.schemas.payment import CreditApplicationRequest, CreditReversalRequest
from app.services.audit_service import write_audit_log
from app.services.journal_posting_service import post_operational_gl_event
from app.services.ledger_service import record_ledger_entry
from app.services.payment_service import IdempotencyConflictError


def _hash_credit_op(operation_type: str, target_id: str, payload: dict) -> str:
    body = {"operation_type": operation_type, "target_id": target_id, **payload}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _compute_eligible_outstanding(bill: dict) -> Decimal:
    rem_p = to_decimal(bill.get("previous_outstanding_principal", "0.00"))
    rem_i = to_decimal(bill.get("accumulated_interest", "0.00"))
    unpaid_c = to_decimal(bill.get("current_charges", "0.00")) - to_decimal(
        bill.get("paid_current_charges", "0.00")
    )
    applied_credit = to_decimal(bill.get("approved_credit_applied", "0.00"))
    return max(Decimal("0.00"), round_currency(rem_p + rem_i + unpaid_c - applied_credit))


async def list_advance_credit_bills(
    db: AsyncDatabase,
    society_id: ObjectId | None = None,
) -> List[Dict[str, Any]]:
    """Return bills with historical advance credits or flagged negative historical interest."""
    bills = await db.bills.find(
        tenant_query(
            society_id,
            {
                "$or": [
                    {"record_type": "HISTORICAL_ADVANCE_CREDIT"},
                    {"negative_interest_review_required": True},
                ]
            },
        )
    ).to_list(length=1000)

    flats_by_id = {f["_id"]: f for f in await db.flats.find(tenant_query(society_id)).to_list(length=500)}
    residents_by_id = {r["_id"]: r for r in await db.residents.find(tenant_query(society_id)).to_list(length=1000)}

    results: List[Dict[str, Any]] = []
    for b in bills:
        flat = flats_by_id.get(b["flat_id"], {})
        res = residents_by_id.get(b.get("resident_id"), {}) if b.get("resident_id") else {}
        txs = await db.credit_transactions.find({"bill_id": b["_id"]}).to_list(length=100)
        reversed_ids = {
            t["reverses_transaction_id"]
            for t in txs
            if t.get("entry_type") == "reversal" and t.get("reverses_transaction_id")
        }

        opening_credit = round_currency(to_decimal(b.get("opening_credit_balance", "0.00")))
        applied_credit = round_currency(to_decimal(b.get("approved_credit_applied", "0.00")))
        remaining_credit = round_currency(
            to_decimal(b.get("remaining_advance_credit", opening_credit - applied_credit))
        )
        eligible = _compute_eligible_outstanding(b)
        legacy = b.get("legacy_excel_fields", {})

        results.append({
            "bill_id": str(b["_id"]),
            "bill_number": b["bill_number"],
            "bill_month_label": b.get("bill_month_label", ""),
            "flat_id": str(b["flat_id"]),
            "flat_number": flat.get("flat_number", ""),
            "resident_name": res.get("full_name", ""),
            "record_type": b.get("record_type", "HISTORICAL_ADVANCE_CREDIT"),
            "previous_outstanding_principal": str(round_currency(to_decimal(b["previous_outstanding_principal"]))),
            "current_charges": str(round_currency(to_decimal(b["current_charges"]))),
            "imported_historical_interest": str(
                round_currency(to_decimal(b.get("imported_historical_interest", "0.00")))
            ),
            "opening_credit_balance": str(opening_credit),
            "approved_credit_applied": str(applied_credit),
            "remaining_advance_credit": str(remaining_credit),
            "eligible_outstanding_charges": str(eligible),
            "balance_due": (
                str(round_currency(to_decimal(b["balance_due"])))
                if b.get("balance_due") is not None
                else None
            ),
            "balance_reconciled": b.get("balance_reconciled", True),
            "status": b["status"],
            "negative_interest_review_required": bool(b.get("negative_interest_review_required", False)),
            "source_opening_balance": legacy.get("source_opening_balance"),
            "source_interest_amount": legacy.get("source_interest_amount"),
            "source_m_total": legacy.get("source_m_total"),
            "source_grand_total": legacy.get("source_grand_total"),
            "transactions": [
                {
                    "id": str(t["_id"]),
                    "entry_type": t["entry_type"],
                    "amount": str(round_currency(to_decimal(t["amount"]))),
                    "reason": t["reason"],
                    "approved_by": t.get("approved_by", "admin"),
                    "created_at": t["created_at"],
                    "is_reversed": t["_id"] in reversed_ids,
                    "reverses_transaction_id": (
                        str(t["reverses_transaction_id"]) if t.get("reverses_transaction_id") else None
                    ),
                }
                for t in txs
            ],
        })
    return results


async def apply_advance_credit(
    db: AsyncDatabase,
    bill_id: str,
    req: CreditApplicationRequest,
    actor: str = "admin",
    society_id: ObjectId | None = None,
) -> Dict[str, Any]:
    """
    Atomically apply an admin-approved portion of a bill's remaining advance credit
    to eligible outstanding charges via an immutable credit_transactions entry.
    """
    if not ObjectId.is_valid(bill_id):
        raise ValueError("Invalid bill ID.")
    bill_oid = ObjectId(bill_id)
    req_hash = _hash_credit_op("apply_credit", bill_id, req.model_dump(mode="json", exclude={"idempotency_key"}))

    existing_tx = await db.credit_transactions.find_one(
        tenant_query(society_id, {"idempotency_key": req.idempotency_key})
    )
    if existing_tx is not None:
        if existing_tx.get("request_hash") == req_hash:
            return existing_tx.get("response_snapshot", {"id": str(existing_tx["_id"])})
        raise IdempotencyConflictError("Idempotency key reused with a different payload.")

    client = get_client()

    async def _tx(session: AsyncClientSession) -> Dict[str, Any]:
        dup = await db.credit_transactions.find_one(
            tenant_query(society_id, {"idempotency_key": req.idempotency_key}), session=session
        )
        if dup is not None:
            if dup.get("request_hash") == req_hash:
                return dup.get("response_snapshot", {"id": str(dup["_id"])})
            raise IdempotencyConflictError("Idempotency key reused with a different payload.")

        bill = await db.bills.find_one(tenant_query(society_id, {"_id": bill_oid}), session=session)
        if not bill:
            raise ValueError("Bill not found.")

        bill_version = int(bill.get("version", 0))
        apply_amt = round_currency(req.amount)
        if apply_amt <= Decimal("0.00"):
            raise ValueError("Credit application amount must be greater than zero.")

        remaining_credit = round_currency(to_decimal(bill.get("remaining_advance_credit", "0.00")))
        if apply_amt > remaining_credit:
            raise ValueError(
                f"Requested credit ({apply_amt}) exceeds remaining advance credit ({remaining_credit})."
            )

        eligible = _compute_eligible_outstanding(bill)
        if apply_amt > eligible:
            raise ValueError(
                f"Requested credit ({apply_amt}) exceeds eligible outstanding charges ({eligible})."
            )

        now_utc = datetime.now(timezone.utc)
        new_applied = round_currency(to_decimal(bill.get("approved_credit_applied", "0.00")) + apply_amt)
        new_remaining_credit = round_currency(remaining_credit - apply_amt)

        reconciled = bill.get("balance_reconciled", True) is not False
        if reconciled:
            new_balance_due = max(Decimal("0.00"), round_currency(eligible - apply_amt))
            paid_amt = to_decimal(bill.get("paid_amount", "0.00"))
            new_status = (
                "paid"
                if new_balance_due <= Decimal("0.00")
                else ("partial" if (paid_amt > Decimal("0.00") or new_applied > Decimal("0.00")) else "undistributed")
            )
            balance_due_bson = to_decimal128(new_balance_due)
        else:
            new_balance_due = None
            new_status = bill["status"]
            balance_due_bson = None

        upd = await db.bills.update_one(
            {"_id": bill_oid, "version": bill_version},
            {
                "$set": {
                    "approved_credit_applied": to_decimal128(new_applied),
                    "remaining_advance_credit": to_decimal128(new_remaining_credit),
                    "balance_due": balance_due_bson,
                    "status": new_status,
                    "updated_at": now_utc,
                },
                "$inc": {"version": 1},
            },
            session=session,
        )
        if upd.matched_count == 0:
            raise OptimisticConcurrencyError("Bill was modified concurrently; retrying.")

        tx_oid = ObjectId()
        snapshot = {
            "transaction_id": str(tx_oid),
            "bill_id": bill_id,
            "entry_type": "application",
            "applied_amount": str(apply_amt),
            "approved_credit_applied": str(new_applied),
            "remaining_advance_credit": str(new_remaining_credit),
            "balance_due": str(new_balance_due) if new_balance_due is not None else None,
            "status": new_status,
        }
        eff_society_id = society_id if society_id is not None else bill.get("society_id")
        tx_doc = {
            "_id": tx_oid,
            "bill_id": bill_oid,
            "flat_id": bill["flat_id"],
            "entry_type": "application",
            "amount": to_decimal128(apply_amt),
            "reason": req.reason,
            "approved_by": actor,
            "idempotency_key": req.idempotency_key,
            "request_hash": req_hash,
            "response_snapshot": snapshot,
            "created_at": now_utc,
        }
        if eff_society_id is not None:
            tx_doc["society_id"] = eff_society_id
        await db.credit_transactions.insert_one(tx_doc, session=session)
        await record_ledger_entry(
            db,
            society_id=eff_society_id,
            flat_id=bill["flat_id"],
            resident_id=bill.get("resident_id"),
            transaction_date=now_utc,
            entry_type="credit_application",
            source_type="credit_transaction",
            source_id=tx_oid,
            description=f"Advance Credit Applied ({req.reason})",
            credit=apply_amt,
            reference_number=bill.get("bill_number"),
            metadata={"bill_id": str(bill_oid), "credit_tx_id": str(tx_oid)},
            session=session,
        )
        await post_operational_gl_event(
            db,
            society_id=eff_society_id,
            event_date=now_utc.date(),
            voucher_type="Journal",
            narration=f"Advance Credit Applied ({req.reason})",
            debit_event_key="advance_credit_liability",
            credit_event_key="member_receivables_control",
            amount=apply_amt,
            source_module="credit_application",
            source_id=tx_oid,
            actor=actor,
            party_type="flat",
            party_id=str(bill["flat_id"]),
            reference=bill.get("bill_number"),
            session=session,
        )

        await write_audit_log(
            db,
            action="credit.applied",
            entity_type="credit_transaction",
            entity_id=tx_oid,
            metadata={
                "flat_id": bill["flat_id"],
                "bill_id": bill_oid,
                "credit_tx_id": tx_oid,
                "amount": str(apply_amt),
                "reason": req.reason,
                "status": new_status,
            },
            actor=actor,
            session=session,
            society_id=eff_society_id,
        )
        return snapshot

    return await run_in_transaction(client, _tx)


async def reverse_advance_credit(
    db: AsyncDatabase,
    tx_id: str,
    req: CreditReversalRequest,
    actor: str = "admin",
    society_id: ObjectId | None = None,
) -> Dict[str, Any]:
    """
    Reverse a prior credit application through a separate immutable reversal entry,
    restoring remaining_advance_credit and bill balance_due atomically.
    """
    if not ObjectId.is_valid(tx_id):
        raise ValueError("Invalid credit transaction ID.")
    orig_tx_oid = ObjectId(tx_id)
    req_hash = _hash_credit_op("reverse_credit", tx_id, req.model_dump(mode="json", exclude={"idempotency_key"}))

    existing_op = await db.credit_transactions.find_one(
        tenant_query(society_id, {"idempotency_key": req.idempotency_key})
    )
    if existing_op is not None:
        if existing_op.get("request_hash") == req_hash:
            return existing_op.get("response_snapshot", {"id": str(existing_op["_id"])})
        raise IdempotencyConflictError("Idempotency key reused with a different payload.")

    client = get_client()

    async def _tx(session: AsyncClientSession) -> Dict[str, Any]:
        dup = await db.credit_transactions.find_one(
            tenant_query(society_id, {"idempotency_key": req.idempotency_key}), session=session
        )
        if dup is not None:
            if dup.get("request_hash") == req_hash:
                return dup.get("response_snapshot", {"id": str(dup["_id"])})
            raise IdempotencyConflictError("Idempotency key reused with a different payload.")

        orig_tx = await db.credit_transactions.find_one(
            tenant_query(society_id, {"_id": orig_tx_oid}),
            session=session,
        )
        if not orig_tx or orig_tx.get("entry_type") != "application":
            raise ValueError("Credit application transaction not found.")

        already_reversed = await db.credit_transactions.find_one(
            {"entry_type": "reversal", "reverses_transaction_id": orig_tx_oid},
            session=session,
        )
        if already_reversed is not None:
            raise ValueError("This credit application has already been reversed.")

        bill = await db.bills.find_one({"_id": orig_tx["bill_id"]}, session=session)
        if not bill:
            raise ValueError("Associated bill not found.")

        bill_version = int(bill.get("version", 0))
        rev_amt = round_currency(to_decimal(orig_tx["amount"]))
        now_utc = datetime.now(timezone.utc)

        new_applied = max(
            Decimal("0.00"),
            round_currency(to_decimal(bill.get("approved_credit_applied", "0.00")) - rev_amt),
        )
        new_remaining_credit = round_currency(
            to_decimal(bill.get("remaining_advance_credit", "0.00")) + rev_amt
        )

        reconciled = bill.get("balance_reconciled", True) is not False
        if reconciled:
            rem_p = to_decimal(bill.get("previous_outstanding_principal", "0.00"))
            rem_i = to_decimal(bill.get("accumulated_interest", "0.00"))
            unpaid_c = to_decimal(bill.get("current_charges", "0.00")) - to_decimal(
                bill.get("paid_current_charges", "0.00")
            )
            new_balance_due = max(Decimal("0.00"), round_currency(rem_p + rem_i + unpaid_c - new_applied))
            paid_amt = to_decimal(bill.get("paid_amount", "0.00"))
            new_status = (
                "paid"
                if new_balance_due <= Decimal("0.00")
                else ("partial" if (paid_amt > Decimal("0.00") or new_applied > Decimal("0.00")) else "undistributed")
            )
            balance_due_bson = to_decimal128(new_balance_due)
        else:
            new_balance_due = None
            new_status = bill["status"]
            balance_due_bson = None

        upd = await db.bills.update_one(
            {"_id": bill["_id"], "version": bill_version},
            {
                "$set": {
                    "approved_credit_applied": to_decimal128(new_applied),
                    "remaining_advance_credit": to_decimal128(new_remaining_credit),
                    "balance_due": balance_due_bson,
                    "status": new_status,
                    "updated_at": now_utc,
                },
                "$inc": {"version": 1},
            },
            session=session,
        )
        if upd.matched_count == 0:
            raise OptimisticConcurrencyError("Bill was modified concurrently; retrying.")

        rev_oid = ObjectId()
        snapshot = {
            "transaction_id": str(rev_oid),
            "reverses_transaction_id": tx_id,
            "bill_id": str(bill["_id"]),
            "entry_type": "reversal",
            "reversed_amount": str(rev_amt),
            "approved_credit_applied": str(new_applied),
            "remaining_advance_credit": str(new_remaining_credit),
            "balance_due": str(new_balance_due) if new_balance_due is not None else None,
            "status": new_status,
        }
        eff_society_id = society_id if society_id is not None else bill.get("society_id")
        rev_doc = {
            "_id": rev_oid,
            "bill_id": bill["_id"],
            "flat_id": bill["flat_id"],
            "entry_type": "reversal",
            "reverses_transaction_id": orig_tx_oid,
            "amount": to_decimal128(rev_amt),
            "reason": req.reason,
            "approved_by": actor,
            "idempotency_key": req.idempotency_key,
            "request_hash": req_hash,
            "response_snapshot": snapshot,
            "created_at": now_utc,
        }
        if eff_society_id is not None:
            rev_doc["society_id"] = eff_society_id
        await db.credit_transactions.insert_one(rev_doc, session=session)
        await record_ledger_entry(
            db,
            society_id=eff_society_id,
            flat_id=bill["flat_id"],
            resident_id=bill.get("resident_id"),
            transaction_date=now_utc,
            entry_type="credit_reversal",
            source_type="credit_transaction",
            source_id=rev_oid,
            description=f"Advance Credit Reversal ({req.reason})",
            debit=rev_amt,
            reference_number=bill.get("bill_number"),
            metadata={"bill_id": str(bill["_id"]), "reverses_transaction_id": str(orig_tx_oid)},
            session=session,
        )
        await post_operational_gl_event(
            db,
            society_id=eff_society_id,
            event_date=now_utc.date(),
            voucher_type="Reversal",
            narration=f"Advance Credit Reversal ({req.reason})",
            debit_event_key="member_receivables_control",
            credit_event_key="advance_credit_liability",
            amount=rev_amt,
            source_module="credit_reversal",
            source_id=rev_oid,
            actor=actor,
            party_type="flat",
            party_id=str(bill["flat_id"]),
            reference=bill.get("bill_number"),
            session=session,
        )

        await write_audit_log(
            db,
            action="credit.reversed",
            entity_type="credit_transaction",
            entity_id=rev_oid,
            metadata={
                "flat_id": bill["flat_id"],
                "bill_id": bill["_id"],
                "credit_tx_id": rev_oid,
                "reverses_transaction_id": orig_tx_oid,
                "amount": str(rev_amt),
                "reason": req.reason,
                "status": new_status,
            },
            actor=actor,
            session=session,
            society_id=eff_society_id,
        )
        return snapshot

    return await run_in_transaction(client, _tx)
