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
from app.schemas.payment import (
    HistoricalAllocationRequest,
    HistoricalDuplicateResolutionRequest,
)
from app.services.allocation_strategy import BillBalances, get_allocation_strategy
from app.services.audit_service import write_audit_log
from app.services.payment_service import IdempotencyConflictError


def _hash_op(operation_type: str, payment_id: str, payload: dict) -> str:
    body = {"operation_type": operation_type, "payment_id": payment_id, **payload}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def list_pending_reconciliations(
    db: AsyncDatabase,
    society_id: ObjectId | None = None,
) -> List[Dict[str, Any]]:
    """Return all unreconciled historical bills and their imported historical payments."""
    bills = await db.bills.find(
        tenant_query(
            society_id,
            {"$or": [{"balance_reconciled": False}, {"status": "unreconciled_historical"}]},
        )
    ).to_list(length=1000)

    flats_by_id = {f["_id"]: f for f in await db.flats.find(tenant_query(society_id)).to_list(length=500)}
    residents_by_id = {r["_id"]: r for r in await db.residents.find(tenant_query(society_id)).to_list(length=1000)}

    results: List[Dict[str, Any]] = []
    for b in bills:
        flat = flats_by_id.get(b["flat_id"], {})
        res = residents_by_id.get(b.get("resident_id"), {}) if b.get("resident_id") else {}
        payments = await db.payments.find(
            {"bill_id": b["_id"], "entry_type": "historical_import"}
        ).to_list(length=50)

        rem_p = to_decimal(b["previous_outstanding_principal"])
        rem_i = to_decimal(b.get("accumulated_interest", "0.00"))
        rem_c = to_decimal(b["current_charges"]) - to_decimal(b.get("paid_current_charges", "0.00"))

        results.append({
            "bill_id": str(b["_id"]),
            "bill_number": b["bill_number"],
            "bill_month_label": b.get("bill_month_label", ""),
            "flat_id": str(b["flat_id"]),
            "flat_number": flat.get("flat_number", ""),
            "resident_name": res.get("full_name", ""),
            "total_payable": str(round_currency(to_decimal(b["total_payable"]))),
            "imported_historical_interest": str(
                round_currency(to_decimal(b.get("imported_historical_interest", b.get("accumulated_interest", "0.00"))))
            ),
            "remaining_principal": str(round_currency(rem_p)),
            "remaining_interest": str(round_currency(rem_i)),
            "remaining_current_charges": str(round_currency(rem_c)),
            "paid_principal": str(round_currency(to_decimal(b.get("paid_principal", "0.00")))),
            "paid_interest": str(round_currency(to_decimal(b.get("paid_interest", "0.00")))),
            "paid_current_charges": str(round_currency(to_decimal(b.get("paid_current_charges", "0.00")))),
            "balance_reconciled": b.get("balance_reconciled", False),
            "status": b["status"],
            "payments": [
                {
                    "id": str(p["_id"]),
                    "receipt_number": p["receipt_number"],
                    "effective_payment_date": p["effective_payment_date"].date().isoformat(),
                    "amount": str(round_currency(to_decimal(p["amount"]))),
                    "payment_mode": p["payment_mode"],
                    "reference_number": p.get("reference_number"),
                    "remarks": p.get("remarks"),
                    "allocation_status": p.get("allocation_status", "unallocated"),
                    "possible_duplicate": p.get("possible_duplicate", False),
                    "duplicate_review_status": p.get(
                        "duplicate_review_status",
                        "pending_review" if p.get("possible_duplicate") else "not_applicable",
                    ),
                }
                for p in payments
            ],
        })
    return results


async def _recompute_bill_reconciliation_state(
    db: AsyncDatabase,
    bill: dict,
    now_utc: datetime,
    session: AsyncClientSession,
) -> dict:
    """
    Recompute cumulative allocations and remaining components from immutable
    historical_reconciliation allocations. Complete the bill only when all valid
    historical payments are allocated and all suspected duplicates are resolved.
    """
    bill_oid = bill["_id"]
    bill_version = int(bill.get("version", 0))

    hist_payments = await db.payments.find(
        {"bill_id": bill_oid, "entry_type": "historical_import"},
        session=session,
    ).to_list(length=100)

    unallocated_count = sum(1 for p in hist_payments if p.get("allocation_status") == "unallocated")
    pending_dup_count = sum(
        1
        for p in hist_payments
        if p.get("possible_duplicate") and p.get("duplicate_review_status", "pending_review") == "pending_review"
    )
    unallocated_sum = sum(
        (to_decimal(p["amount"]) for p in hist_payments if p.get("allocation_status") == "unallocated"),
        Decimal("0.00"),
    )

    allocs = await db.payment_allocations.find(
        {"bill_id": bill_oid, "entry_type": "historical_reconciliation"},
        session=session,
    ).to_list(length=500)

    cum_p = Decimal("0.00")
    cum_i = Decimal("0.00")
    cum_c = Decimal("0.00")
    for a in allocs:
        amt = to_decimal(a["amount"])
        if a["bucket"] == "previous_outstanding_principal":
            cum_p += amt
        elif a["bucket"] == "accumulated_interest":
            cum_i += amt
        elif a["bucket"] == "current_charges":
            cum_c += amt

    orig_p = to_decimal(bill.get("opening_principal", bill["previous_outstanding_principal"]))
    orig_i = to_decimal(bill.get("imported_historical_interest", bill.get("accumulated_interest", "0.00")))
    orig_c = to_decimal(bill["current_charges"])

    rem_p = orig_p - cum_p
    rem_i = orig_i - cum_i
    rem_c = orig_c - cum_c
    reconciled_paid = cum_p + cum_i + cum_c

    if rem_p < Decimal("0.00") or rem_i < Decimal("0.00") or rem_c < Decimal("0.00"):
        raise ValueError("Cumulative allocations cannot exceed original bill components.")

    is_complete = (unallocated_count == 0) and (pending_dup_count == 0)
    if is_complete:
        approved_credit = to_decimal(bill.get("approved_credit_applied", "0.00"))
        balance_due = max(Decimal("0.00"), round_currency(rem_p + rem_i + rem_c - approved_credit))
        new_status = (
            "paid"
            if balance_due <= Decimal("0.00")
            else ("partial" if (reconciled_paid > Decimal("0.00") or approved_credit > Decimal("0.00")) else "undistributed")
        )
        balance_due_bson = to_decimal128(balance_due)
        unallocated_bson = to_decimal128("0.00")
    else:
        balance_due = None
        new_status = "unreconciled_historical"
        balance_due_bson = None
        unallocated_bson = to_decimal128(round_currency(unallocated_sum))

    upd = await db.bills.update_one(
        {"_id": bill_oid, "version": bill_version},
        {
            "$set": {
                "opening_principal": to_decimal128(orig_p),
                "previous_outstanding_principal": to_decimal128(rem_p),
                "accumulated_interest": to_decimal128(rem_i),
                "paid_principal": to_decimal128(cum_p),
                "paid_interest": to_decimal128(cum_i),
                "paid_current_charges": to_decimal128(cum_c),
                "paid_amount": to_decimal128(round_currency(reconciled_paid)),
                "unallocated_paid_amount": unallocated_bson,
                "balance_due": balance_due_bson,
                "balance_reconciled": is_complete,
                "status": new_status,
                "updated_at": now_utc,
            },
            "$inc": {"version": 1},
        },
        session=session,
    )
    if upd.matched_count == 0:
        raise OptimisticConcurrencyError("Bill modified concurrently during reconciliation.")

    return {
        "bill_id": str(bill_oid),
        "balance_reconciled": is_complete,
        "balance_due": str(balance_due) if balance_due is not None else None,
        "status": new_status,
        "remaining_principal": str(round_currency(rem_p)),
        "remaining_interest": str(round_currency(rem_i)),
        "remaining_current_charges": str(round_currency(rem_c)),
    }


async def resolve_historical_duplicate(
    db: AsyncDatabase,
    payment_id: str,
    req: HistoricalDuplicateResolutionRequest,
    actor: str = "admin",
    society_id: ObjectId | None = None,
) -> dict:
    if not ObjectId.is_valid(payment_id):
        raise ValueError("Invalid payment ID.")

    op_type = "resolve_duplicate"
    req_hash = _hash_op(op_type, payment_id, req.model_dump(mode="json", exclude={"idempotency_key"}))
    existing_op = await db.reconciliation_operations.find_one(
        tenant_query(society_id, {"idempotency_key": req.idempotency_key})
    )
    if existing_op is not None:
        if existing_op.get("request_hash") == req_hash:
            return existing_op["response_snapshot"]
        raise IdempotencyConflictError("Idempotency key reused with a different payload.")

    client = get_client()
    pay_oid = ObjectId(payment_id)

    async def _tx(session: AsyncClientSession) -> dict:
        dup_op = await db.reconciliation_operations.find_one(
            tenant_query(society_id, {"idempotency_key": req.idempotency_key}), session=session
        )
        if dup_op is not None:
            if dup_op.get("request_hash") == req_hash:
                return dup_op["response_snapshot"]
            raise IdempotencyConflictError("Idempotency key reused with a different payload.")

        now_utc = datetime.now(timezone.utc)
        pay = await db.payments.find_one(tenant_query(society_id, {"_id": pay_oid}), session=session)
        if not pay or pay.get("entry_type") != "historical_import":
            raise ValueError("Historical payment not found.")
        if not pay.get("possible_duplicate") or pay.get("duplicate_review_status", "pending_review") != "pending_review":
            raise ValueError("Payment is not pending duplicate resolution.")

        bill = await db.bills.find_one({"_id": pay["bill_id"]}, session=session)
        if not bill:
            raise ValueError("Associated bill not found.")

        if req.decision == "confirm_valid":
            pay_updates = {
                "possible_duplicate": False,
                "duplicate_review_status": "confirmed_valid",
                "duplicate_reviewed_by": actor,
                "duplicate_reviewed_at": now_utc,
                "duplicate_review_reason": req.reason,
            }
        else:
            pay_updates = {
                "allocation_status": "voided_duplicate",
                "duplicate_review_status": "voided_duplicate",
                "needs_admin_review": False,
                "voided_by": actor,
                "voided_at": now_utc,
                "void_reason": req.reason,
            }

        await db.payments.update_one({"_id": pay_oid}, {"$set": pay_updates}, session=session)
        bill_state = await _recompute_bill_reconciliation_state(db, bill, now_utc, session)

        response = {
            "payment_id": payment_id,
            "decision": req.decision,
            "allocation_status": pay_updates.get("allocation_status", pay.get("allocation_status")),
            **bill_state,
        }

        eff_society_id = society_id if society_id is not None else bill.get("society_id")
        op_doc = {
            "operation_type": op_type,
            "idempotency_key": req.idempotency_key,
            "request_hash": req_hash,
            "payment_id": pay_oid,
            "bill_id": bill["_id"],
            "flat_id": bill["flat_id"],
            "actor": actor,
            "response_snapshot": response,
            "created_at": now_utc,
        }
        if eff_society_id is not None:
            op_doc["society_id"] = eff_society_id
        await db.reconciliation_operations.insert_one(op_doc, session=session)
        await write_audit_log(
            db,
            action="historical_payment.duplicate_resolved",
            entity_type="payment",
            entity_id=pay_oid,
            metadata={
                "flat_id": bill["flat_id"],
                "bill_id": bill["_id"],
                "payment_id": pay_oid,
                "decision": req.decision,
                "reason": req.reason,
                "balance_reconciled": bill_state["balance_reconciled"],
                "status": bill_state["status"],
            },
            actor=actor,
            session=session,
            society_id=eff_society_id,
        )
        return response

    return await run_in_transaction(client, _tx)


async def allocate_historical_payment(
    db: AsyncDatabase,
    payment_id: str,
    req: HistoricalAllocationRequest,
    actor: str = "admin",
    society_id: ObjectId | None = None,
) -> dict:
    if not ObjectId.is_valid(payment_id):
        raise ValueError("Invalid payment ID.")

    op_type = "allocate_historical_payment"
    req_hash = _hash_op(op_type, payment_id, req.model_dump(mode="json", exclude={"idempotency_key"}))
    existing_op = await db.reconciliation_operations.find_one(
        tenant_query(society_id, {"idempotency_key": req.idempotency_key})
    )
    if existing_op is not None:
        if existing_op.get("request_hash") == req_hash:
            return existing_op["response_snapshot"]
        raise IdempotencyConflictError("Idempotency key reused with a different payload.")

    client = get_client()
    pay_oid = ObjectId(payment_id)

    async def _tx(session: AsyncClientSession) -> dict:
        dup_op = await db.reconciliation_operations.find_one(
            tenant_query(society_id, {"idempotency_key": req.idempotency_key}), session=session
        )
        if dup_op is not None:
            if dup_op.get("request_hash") == req_hash:
                return dup_op["response_snapshot"]
            raise IdempotencyConflictError("Idempotency key reused with a different payload.")

        now_utc = datetime.now(timezone.utc)
        pay = await db.payments.find_one(tenant_query(society_id, {"_id": pay_oid}), session=session)
        if not pay or pay.get("entry_type") != "historical_import":
            raise ValueError("Historical payment not found.")
        if pay.get("allocation_status") == "voided_duplicate":
            raise ValueError("Cannot allocate a voided duplicate payment.")
        if pay.get("allocation_status") == "reconciled":
            raise ValueError("Historical payment has already been allocated.")
        if pay.get("possible_duplicate") and pay.get("duplicate_review_status", "pending_review") == "pending_review":
            raise ValueError("Resolve suspected duplicate status before allocating this payment.")

        bill = await db.bills.find_one({"_id": pay["bill_id"]}, session=session)
        if not bill:
            raise ValueError("Associated bill not found.")
        if bill.get("balance_reconciled") is True:
            raise ValueError("Bill is already reconciled.")

        pay_amount = to_decimal(pay["amount"])
        balances = BillBalances(
            previous_outstanding_principal=to_decimal(bill["previous_outstanding_principal"]),
            accumulated_interest=to_decimal(bill.get("accumulated_interest", "0.00")),
            unpaid_current_charges=to_decimal(bill["current_charges"]) - to_decimal(bill.get("paid_current_charges", "0.00")),
        )
        strategy = get_allocation_strategy("MANUAL")
        alloc_result = strategy.allocate(
            payment_amount=pay_amount,
            balances=balances,
            manual_input=req.manual_allocation,
        )

        for line in alloc_result.lines:
            await db.payment_allocations.insert_one(
                {
                    "payment_id": pay_oid,
                    "bill_id": bill["_id"],
                    "flat_id": bill["flat_id"],
                    "entry_type": "historical_reconciliation",
                    "bucket": line.bucket,
                    "amount": to_decimal128(line.amount),
                    "allocation_mode": "MANUAL_RECONCILIATION",
                    "policy_version": 1,
                    "reconciled_by": actor,
                    "reason": req.reason,
                    "created_at": now_utc,
                },
                session=session,
            )

        await db.payments.update_one(
            {"_id": pay_oid},
            {
                "$set": {
                    "allocation_status": "reconciled",
                    "needs_admin_review": False,
                    "reconciled_by": actor,
                    "reconciled_at": now_utc,
                    "reconciliation_reason": req.reason,
                }
            },
            session=session,
        )

        bill_state = await _recompute_bill_reconciliation_state(db, bill, now_utc, session)
        response = {
            "payment_id": payment_id,
            "allocation_status": "reconciled",
            **bill_state,
        }

        eff_society_id = society_id if society_id is not None else bill.get("society_id")
        op_doc = {
            "operation_type": op_type,
            "idempotency_key": req.idempotency_key,
            "request_hash": req_hash,
            "payment_id": pay_oid,
            "bill_id": bill["_id"],
            "flat_id": bill["flat_id"],
            "actor": actor,
            "response_snapshot": response,
            "created_at": now_utc,
        }
        if eff_society_id is not None:
            op_doc["society_id"] = eff_society_id
        await db.reconciliation_operations.insert_one(op_doc, session=session)
        await write_audit_log(
            db,
            action="historical_payment.allocated",
            entity_type="payment",
            entity_id=pay_oid,
            metadata={
                "flat_id": bill["flat_id"],
                "bill_id": bill["_id"],
                "payment_id": pay_oid,
                "amount": str(round_currency(pay_amount)),
                "reason": req.reason,
                "balance_reconciled": bill_state["balance_reconciled"],
                "status": bill_state["status"],
            },
            actor=actor,
            session=session,
            society_id=eff_society_id,
        )
        return response

    return await run_in_transaction(client, _tx)
