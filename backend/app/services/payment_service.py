import asyncio
import hashlib
import json
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.asynchronous.database import AsyncDatabase

from app.db.client import get_client
from app.db.decimal_utils import round_currency, to_decimal, to_decimal128
from app.db.tenant import tenant_counter_id, tenant_query, tenant_storage_key
from app.db.tx_utils import OptimisticConcurrencyError, run_in_transaction
from app.schemas.payment import PaymentCreateRequest, PaymentReversalRequest
from app.services.allocation_strategy import BillBalances, get_allocation_strategy
from app.services.audit_service import write_audit_log
from app.services.journal_posting_service import post_operational_gl_event, reverse_journal_entry
from app.services.ledger_service import record_ledger_entry
from app.services.document_service import (
    convert_docx_bytes_to_pdf,
    generate_standalone_receipt_docx,
)
from app.services.interest_engine import (
    calculate_backdated_reconciliation,
    calculate_daily_simple_interest,
)
from app.services.storage_service import StorageService
from app.utils.amount_in_words import amount_in_words


class IdempotencyConflictError(Exception):
    """Raised when an idempotency key is reused with a different request payload."""


def _to_utc_date_dt(d: date) -> datetime:
    return datetime.combine(d, time.min, tzinfo=timezone.utc)


def _from_dt_to_date(val) -> date | None:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.date()
    return val


def _hash_payment_request(req: PaymentCreateRequest) -> str:
    payload = req.model_dump(mode="json", exclude={"idempotency_key"})
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _hash_reversal_request(payment_id: str, req: PaymentReversalRequest) -> str:
    payload = {
        "payment_id": payment_id,
        "reason": req.reason,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def _next_receipt_number(
    db: AsyncDatabase,
    year: int,
    session: AsyncClientSession,
    society_id: ObjectId | None = None,
) -> str:
    counter_id = tenant_counter_id(society_id, f"receipt_{year}")
    res = await db.counters.find_one_and_update(
        {"_id": counter_id},
        {"$inc": {"seq": 1}, "$set": {"updated_at": datetime.now(timezone.utc)}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
        session=session,
    )
    return f"RCPT-{year}-{res['seq']:05d}"


async def record_payment(
    db: AsyncDatabase,
    req: PaymentCreateRequest,
    actor: str = "admin",
    society_id: ObjectId | None = None,
) -> dict:
    """
    Record an immutable payment with idempotency, backdated interest reconciliation,
    sub-paise residual handling, optimistic concurrency, and atomic receipt generation.
    """
    req_hash = _hash_payment_request(req)
    existing = await db.payments.find_one(tenant_query(society_id, {"idempotency_key": req.idempotency_key}))
    if existing is not None:
        if existing.get("request_hash") == req_hash:
            existing["id"] = str(existing["_id"])
            return existing
        raise IdempotencyConflictError("Idempotency key reused with a different payload.")

    client = get_client()
    bill_oid = ObjectId(req.bill_id)
    flat_oid = ObjectId(req.flat_id)

    async def _tx(session: AsyncClientSession) -> dict:
        # Re-check idempotency inside transaction for concurrent requests
        dup = await db.payments.find_one(
            tenant_query(society_id, {"idempotency_key": req.idempotency_key}), session=session
        )
        if dup is not None:
            if dup.get("request_hash") == req_hash:
                dup["id"] = str(dup["_id"])
                return dup
            raise IdempotencyConflictError("Idempotency key reused with a different payload.")

        now_utc = datetime.now(timezone.utc)
        settings_doc = await db.billing_settings.find_one({"code": "default"}, session=session)
        allocation_mode = (settings_doc or {}).get("allocation_mode", "MANUAL")
        policy_version = int((settings_doc or {}).get("policy_version", 1))

        bill = await db.bills.find_one(
            tenant_query(society_id, {"_id": bill_oid, "flat_id": flat_oid}),
            session=session,
        )
        if not bill:
            raise ValueError("Bill not found for the specified flat.")
        if bill.get("balance_reconciled") is False or bill.get("status") == "unreconciled_historical":
            raise ValueError("Cannot record a new payment on an unreconciled historical bill.")

        bill_version = int(bill.get("version", 0))
        old_principal = to_decimal(bill["previous_outstanding_principal"])
        principal = old_principal
        accumulated_interest = to_decimal(bill["accumulated_interest"])
        total_accrued_interest = to_decimal(bill.get("total_accrued_interest", bill["accumulated_interest"]))
        current_charges = to_decimal(bill["current_charges"])
        paid_current_charges = to_decimal(bill.get("paid_current_charges", "0.00"))
        paid_principal = to_decimal(bill.get("paid_principal", "0.00"))
        paid_interest = to_decimal(bill.get("paid_interest", "0.00"))
        paid_amount = to_decimal(bill.get("paid_amount", "0.00"))

        accrual_start_dt = _from_dt_to_date(bill.get("interest_accrual_start_date"))
        last_accrued_dt = _from_dt_to_date(bill.get("last_interest_accrued_through_date"))
        cutoff_date = req.effective_payment_date - timedelta(days=1)

        # Step 1: Forward accrual up to effective_payment_date - 1 day (if not already accrued that far)
        accrual = calculate_daily_simple_interest(
            outstanding_principal=principal,
            interest_accrual_start_date=accrual_start_dt,
            last_accrued_through_date=last_accrued_dt,
            as_of_date=cutoff_date,
        )
        eff_society_id = society_id if society_id is not None else bill.get("society_id")
        if accrual is not None:
            int_res = await db.interest_ledger.insert_one(
                {
                    "bill_id": bill_oid,
                    "flat_id": flat_oid,
                    "entry_type": "accrual",
                    "period_start_date": _to_utc_date_dt(accrual.period_start_date),
                    "period_end_date": _to_utc_date_dt(accrual.period_end_date),
                    "eligible_overdue_days": accrual.eligible_overdue_days,
                    "outstanding_principal_snapshot": to_decimal128(accrual.principal_snapshot),
                    "annual_rate": to_decimal128("0.12"),
                    "day_count_basis": 360,
                    "calculated_interest": to_decimal128(accrual.raw_interest),
                    "rounded_interest": to_decimal128(accrual.rounded_interest),
                    "trigger_type": "payment_cutoff",
                    "posted_at": now_utc,
                },
                session=session,
            )
            if accrual.rounded_interest > Decimal("0.00"):
                await post_operational_gl_event(
                    db,
                    society_id=eff_society_id,
                    event_date=cutoff_date,
                    voucher_type="Billing",
                    narration=f"Interest Accrual on Bill {bill.get('bill_number', str(bill_oid))}",
                    debit_event_key="member_receivables_control",
                    credit_event_key="interest_income",
                    amount=accrual.rounded_interest,
                    source_module="interest",
                    source_id=int_res.inserted_id,
                    actor=actor,
                    party_type="flat",
                    party_id=str(flat_oid),
                    reference=bill.get("bill_number"),
                    session=session,
                )
            accumulated_interest += accrual.raw_interest
            total_accrued_interest += accrual.raw_interest
            last_accrued_dt = accrual.period_end_date

        # Step 2: Validate & compute allocation via Strategy (preserving sub-paise residual)
        approved_credit = to_decimal(bill.get("approved_credit_applied", "0.00"))
        unpaid_current = max(Decimal("0.00"), current_charges - paid_current_charges - approved_credit)
        balances = BillBalances(
            previous_outstanding_principal=principal,
            accumulated_interest=accumulated_interest,
            unpaid_current_charges=unpaid_current,
        )
        strategy = get_allocation_strategy(allocation_mode)
        alloc_result = strategy.allocate(
            payment_amount=req.amount,
            balances=balances,
            manual_input=req.manual_allocation,
        )

        # Step 3: Insert immutable payment
        eff_society_id = society_id if society_id is not None else bill.get("society_id")
        receipt_number = await _next_receipt_number(
            db, req.effective_payment_date.year, session, society_id=eff_society_id
        )
        payment_doc = {
            "idempotency_key": req.idempotency_key,
            "request_hash": req_hash,
            "entry_type": "payment",
            "flat_id": flat_oid,
            "bill_id": bill_oid,
            "effective_payment_date": _to_utc_date_dt(req.effective_payment_date),
            "recorded_at": now_utc,
            "recorded_by": actor,
            "amount": to_decimal128(req.amount),
            "payment_mode": req.payment_mode,
            "reference_number": req.reference_number,
            "remarks": req.remarks,
            "allocation_mode": allocation_mode,
            "policy_version": policy_version,
            "receipt_number": receipt_number,
        }
        if eff_society_id is not None:
            payment_doc["society_id"] = eff_society_id
        pay_res = await db.payments.insert_one(payment_doc, session=session)
        payment_oid = pay_res.inserted_id

        # Step 4: Insert immutable payment_allocations & apply to balances
        principal_reduction = Decimal("0.00")
        for line in alloc_result.lines:
            alloc_doc = {
                "payment_id": payment_oid,
                "bill_id": bill_oid,
                "flat_id": flat_oid,
                "entry_type": "allocation",
                "bucket": line.bucket,
                "amount": to_decimal128(line.amount),
                "allocation_mode": allocation_mode,
                "policy_version": policy_version,
                "created_at": now_utc,
            }
            if line.bucket == "accumulated_interest" and alloc_result.interest_rounding_residual != Decimal("0"):
                alloc_doc["rounding_residual"] = to_decimal128(alloc_result.interest_rounding_residual)

            await db.payment_allocations.insert_one(alloc_doc, session=session)

            if line.bucket == "previous_outstanding_principal":
                principal -= line.amount
                paid_principal += line.amount
                principal_reduction += line.amount
            elif line.bucket == "accumulated_interest":
                accumulated_interest -= (line.amount + alloc_result.interest_rounding_residual)
                paid_interest += line.amount
            elif line.bucket == "current_charges":
                paid_current_charges += line.amount

        # Step 5: Backdated payment interest reconciliation (if interest was already posted >= effective_payment_date)
        reconciliation = calculate_backdated_reconciliation(
            old_principal=old_principal,
            new_principal=principal,
            interest_accrual_start_date=accrual_start_dt,
            last_accrued_through_date=last_accrued_dt,
            effective_payment_date=req.effective_payment_date,
        )
        if reconciliation is not None:
            await db.interest_ledger.insert_one(
                {
                    "bill_id": bill_oid,
                    "flat_id": flat_oid,
                    "entry_type": "reconciliation_reversal",
                    "trigger_reference_id": payment_oid,
                    "period_start_date": _to_utc_date_dt(reconciliation.period_start_date),
                    "period_end_date": _to_utc_date_dt(reconciliation.period_end_date),
                    "eligible_overdue_days": reconciliation.affected_days,
                    "outstanding_principal_snapshot": to_decimal128(reconciliation.old_principal),
                    "annual_rate": to_decimal128("0.12"),
                    "day_count_basis": 360,
                    "calculated_interest": to_decimal128(reconciliation.reversal_amount),
                    "rounded_interest": to_decimal128(round_currency(reconciliation.reversal_amount)),
                    "trigger_type": "backdated_payment_reconciliation",
                    "posted_at": now_utc,
                },
                session=session,
            )
            if reconciliation.recalculated_amount > Decimal("0"):
                await db.interest_ledger.insert_one(
                    {
                        "bill_id": bill_oid,
                        "flat_id": flat_oid,
                        "entry_type": "reconciliation_recalculation",
                        "trigger_reference_id": payment_oid,
                        "period_start_date": _to_utc_date_dt(reconciliation.period_start_date),
                        "period_end_date": _to_utc_date_dt(reconciliation.period_end_date),
                        "eligible_overdue_days": reconciliation.affected_days,
                        "outstanding_principal_snapshot": to_decimal128(reconciliation.new_principal),
                        "annual_rate": to_decimal128("0.12"),
                        "day_count_basis": 360,
                        "calculated_interest": to_decimal128(reconciliation.recalculated_amount),
                        "rounded_interest": to_decimal128(round_currency(reconciliation.recalculated_amount)),
                        "trigger_type": "backdated_payment_reconciliation",
                        "posted_at": now_utc,
                    },
                    session=session,
                )
            accumulated_interest += reconciliation.net_adjustment
            total_accrued_interest += reconciliation.net_adjustment

        paid_amount += req.amount
        unpaid_current_after = max(Decimal("0.00"), current_charges - paid_current_charges - approved_credit)
        balance_due = max(Decimal("0.00"), round_currency(principal + accumulated_interest + unpaid_current_after))
        total_payable = round_currency(paid_amount + approved_credit + balance_due)
        new_status = "paid" if balance_due <= Decimal("0.00") else "partial"

        # Step 6: Optimistic concurrency update on bills
        upd = await db.bills.update_one(
            tenant_query(eff_society_id, {"_id": bill_oid, "version": bill_version}),
            {
                "$set": {
                    "previous_outstanding_principal": to_decimal128(principal),
                    "accumulated_interest": to_decimal128(accumulated_interest),
                    "total_accrued_interest": to_decimal128(total_accrued_interest),
                    "paid_principal": to_decimal128(paid_principal),
                    "paid_interest": to_decimal128(paid_interest),
                    "paid_current_charges": to_decimal128(paid_current_charges),
                    "paid_amount": to_decimal128(paid_amount),
                    "total_payable": to_decimal128(total_payable),
                    "balance_due": to_decimal128(balance_due),
                    "amount_in_words": amount_in_words(total_payable),
                    "last_interest_accrued_through_date": (
                        _to_utc_date_dt(last_accrued_dt) if last_accrued_dt else None
                    ),
                    "status": new_status,
                    "updated_at": now_utc,
                },
                "$inc": {"version": 1},
            },
            session=session,
        )
        if upd.matched_count == 0:
            raise OptimisticConcurrencyError("Bill was modified concurrently; retrying.")

        # Step 7: Insert receipt
        await db.receipts.insert_one(
            {
                "receipt_number": receipt_number,
                "payment_id": payment_oid,
                "flat_id": flat_oid,
                "bill_id": bill_oid,
                "issued_date": _to_utc_date_dt(req.effective_payment_date),
                "amount": to_decimal128(req.amount),
                "docx_storage_key": None,
                "pdf_storage_key": None,
                "created_at": now_utc,
            },
            session=session,
        )

        # Step 8: Allowlisted audit log
        audit_meta = {
            "flat_id": flat_oid,
            "bill_id": bill_oid,
            "payment_id": payment_oid,
            "receipt_number": receipt_number,
            "amount": str(req.amount),
            "allocation_mode": allocation_mode,
            "policy_version": policy_version,
            "status": new_status,
        }
        if alloc_result.interest_rounding_residual != Decimal("0"):
            audit_meta["rounding_residual"] = str(alloc_result.interest_rounding_residual)

        await write_audit_log(
            db,
            action="payment.recorded",
            entity_type="payment",
            entity_id=payment_oid,
            metadata=audit_meta,
            actor=actor,
            session=session,
            society_id=eff_society_id,
        )
        await record_ledger_entry(
            db,
            society_id=eff_society_id,
            flat_id=flat_oid,
            resident_id=bill.get("resident_id"),
            transaction_date=req.effective_payment_date,
            entry_type="payment",
            source_type="payment",
            source_id=payment_oid,
            description=f"Payment Received ({req.payment_mode})",
            credit=round_currency(req.amount),
            reference_number=receipt_number,
            metadata={"bill_id": str(bill_oid), "payment_mode": req.payment_mode},
            session=session,
        )
        await post_operational_gl_event(
            db,
            society_id=eff_society_id,
            event_date=req.effective_payment_date,
            voucher_type="Receipt",
            narration=f"Payment Receipt {receipt_number} ({req.payment_mode})",
            debit_event_key="cash" if req.payment_mode == "Cash" else "bank",
            credit_event_key="member_receivables_control",
            amount=round_currency(req.amount),
            source_module="payment",
            source_id=payment_oid,
            actor=actor,
            party_type="flat",
            party_id=str(flat_oid),
            reference=receipt_number,
            session=session,
        )

        payment_doc["id"] = str(payment_oid)
        return payment_doc

    return await run_in_transaction(client, _tx)


async def reverse_payment(
    db: AsyncDatabase,
    payment_id: str,
    req: PaymentReversalRequest,
    actor: str = "admin",
    as_of_date: date | None = None,
    society_id: ObjectId | None = None,
) -> dict:
    """
    Create an immutable offsetting reversal entry for an existing payment.
    Never modifies or deletes original payment, allocation, or interest ledger records.
    """
    req_hash = _hash_reversal_request(payment_id, req)
    existing_rev = await db.payments.find_one(tenant_query(society_id, {"idempotency_key": req.idempotency_key}))
    if existing_rev is not None:
        if existing_rev.get("request_hash") == req_hash:
            existing_rev["id"] = str(existing_rev["_id"])
            return existing_rev
        raise IdempotencyConflictError("Idempotency key reused with a different payload.")

    client = get_client()
    if not ObjectId.is_valid(payment_id):
        raise ValueError("Invalid payment ID.")
    orig_oid = ObjectId(payment_id)

    async def _tx(session: AsyncClientSession) -> dict:
        dup = await db.payments.find_one(
            tenant_query(society_id, {"idempotency_key": req.idempotency_key}), session=session
        )
        if dup is not None:
            if dup.get("request_hash") == req_hash:
                dup["id"] = str(dup["_id"])
                return dup
            raise IdempotencyConflictError("Idempotency key reused with a different payload.")

        now_utc = datetime.now(timezone.utc)
        orig = await db.payments.find_one(tenant_query(society_id, {"_id": orig_oid}), session=session)
        if not orig or (
            orig.get("entry_type") != "payment"
            and not (
                orig.get("entry_type") == "historical_import"
                and orig.get("allocation_status") == "reconciled"
            )
        ):
            raise ValueError("Original payment not found.")

        eff_society_id = society_id if society_id is not None else orig.get("society_id")

        already_reversed = await db.payments.find_one(
            tenant_query(eff_society_id, {"entry_type": "reversal", "reverses_payment_id": orig_oid}),
            session=session,
        )
        if already_reversed:
            raise ValueError("Payment has already been reversed.")

        bill_oid = orig["bill_id"]
        flat_oid = orig["flat_id"]
        bill = await db.bills.find_one(tenant_query(eff_society_id, {"_id": bill_oid}), session=session)
        if not bill:
            raise ValueError("Associated bill not found.")
        bill_version = int(bill.get("version", 0))

        orig_amount = to_decimal(orig["amount"])
        reversal_doc = {
            "idempotency_key": req.idempotency_key,
            "request_hash": req_hash,
            "entry_type": "reversal",
            "reverses_payment_id": orig_oid,
            "reason": req.reason,
            "flat_id": flat_oid,
            "bill_id": bill_oid,
            "effective_payment_date": orig["effective_payment_date"],
            "recorded_at": now_utc,
            "recorded_by": actor,
            "amount": to_decimal128(-orig_amount),
            "payment_mode": orig["payment_mode"],
            "allocation_mode": orig["allocation_mode"],
            "policy_version": orig["policy_version"],
            "receipt_number": f"REV-{orig['receipt_number']}",
        }
        if eff_society_id is not None:
            reversal_doc["society_id"] = eff_society_id
        rev_res = await db.payments.insert_one(reversal_doc, session=session)
        rev_oid = rev_res.inserted_id

        principal = to_decimal(bill["previous_outstanding_principal"])
        accumulated_interest = to_decimal(bill["accumulated_interest"])
        total_accrued_interest = to_decimal(bill.get("total_accrued_interest", bill["accumulated_interest"]))
        current_charges = to_decimal(bill["current_charges"])
        paid_principal = to_decimal(bill.get("paid_principal", "0.00"))
        paid_interest = to_decimal(bill.get("paid_interest", "0.00"))
        paid_current_charges = to_decimal(bill.get("paid_current_charges", "0.00"))
        paid_amount = to_decimal(bill.get("paid_amount", "0.00"))

        orig_allocs = await db.payment_allocations.find(
            {"payment_id": orig_oid, "bill_id": bill_oid}, session=session
        ).to_list(length=10)
        for alloc in orig_allocs:
            amt = to_decimal(alloc["amount"])
            residual = to_decimal(alloc.get("rounding_residual", "0.00"))
            await db.payment_allocations.insert_one(
                {
                    "payment_id": rev_oid,
                    "reverses_payment_id": orig_oid,
                    "bill_id": bill_oid,
                    "flat_id": flat_oid,
                    "entry_type": "reversal_allocation",
                    "bucket": alloc["bucket"],
                    "amount": to_decimal128(-amt),
                    "rounding_residual": to_decimal128(-residual),
                    "allocation_mode": orig["allocation_mode"],
                    "policy_version": orig["policy_version"],
                    "created_at": now_utc,
                },
                session=session,
            )
            if alloc["bucket"] == "previous_outstanding_principal":
                principal += amt
                paid_principal -= amt
            elif alloc["bucket"] == "accumulated_interest":
                accumulated_interest += (amt + residual)
                paid_interest -= amt
            elif alloc["bucket"] == "current_charges":
                paid_current_charges -= amt

        # Offset any backdated reconciliation ledger entries created by the original payment
        recon_entries = await db.interest_ledger.find(
            {"trigger_reference_id": orig_oid, "bill_id": bill_oid},
            session=session,
        ).to_list(length=20)
        for idx, entry in enumerate(recon_entries):
            offset_amt = -to_decimal(entry["calculated_interest"])
            await db.interest_ledger.insert_one(
                {
                    "bill_id": bill_oid,
                    "flat_id": flat_oid,
                    "entry_type": f"reversal_{entry['entry_type']}_{idx}",
                    "trigger_reference_id": rev_oid,
                    "period_start_date": entry["period_start_date"],
                    "period_end_date": entry["period_end_date"],
                    "eligible_overdue_days": entry["eligible_overdue_days"],
                    "outstanding_principal_snapshot": entry["outstanding_principal_snapshot"],
                    "annual_rate": entry["annual_rate"],
                    "day_count_basis": entry["day_count_basis"],
                    "calculated_interest": to_decimal128(offset_amt),
                    "rounded_interest": to_decimal128(round_currency(offset_amt)),
                    "trigger_type": "payment_reversal",
                    "posted_at": now_utc,
                },
                session=session,
            )
            accumulated_interest += offset_amt
            total_accrued_interest += offset_amt

        paid_amount -= orig_amount
        approved_credit = to_decimal(bill.get("approved_credit_applied", "0.00"))
        unpaid_current = max(Decimal("0.00"), current_charges - paid_current_charges - approved_credit)
        balance_due = max(Decimal("0.00"), round_currency(principal + accumulated_interest + unpaid_current))
        total_payable = round_currency(paid_amount + approved_credit + balance_due)

        check_date = as_of_date or date.today()
        due_dt = _from_dt_to_date(bill.get("due_date"))
        dist_dt = _from_dt_to_date(bill.get("distribution_date"))
        if balance_due <= Decimal("0.00"):
            new_status = "paid"
        elif paid_amount > Decimal("0.00"):
            new_status = "partial"
        elif dist_dt is None or due_dt is None or bill.get("distribution_status") == "undistributed":
            new_status = "undistributed"
        elif bill.get("last_interest_accrued_through_date") is not None or check_date > due_dt:
            new_status = "overdue"
        else:
            new_status = "within_deadline"

        upd = await db.bills.update_one(
            tenant_query(eff_society_id, {"_id": bill_oid, "version": bill_version}),
            {
                "$set": {
                    "previous_outstanding_principal": to_decimal128(principal),
                    "accumulated_interest": to_decimal128(accumulated_interest),
                    "total_accrued_interest": to_decimal128(total_accrued_interest),
                    "paid_principal": to_decimal128(paid_principal),
                    "paid_interest": to_decimal128(paid_interest),
                    "paid_current_charges": to_decimal128(paid_current_charges),
                    "paid_amount": to_decimal128(paid_amount),
                    "total_payable": to_decimal128(total_payable),
                    "balance_due": to_decimal128(balance_due),
                    "amount_in_words": amount_in_words(total_payable),
                    "status": new_status,
                    "updated_at": now_utc,
                },
                "$inc": {"version": 1},
            },
            session=session,
        )
        if upd.matched_count == 0:
            raise OptimisticConcurrencyError("Bill was modified concurrently during reversal; retrying.")

        await write_audit_log(
            db,
            action="payment.reversed",
            entity_type="payment",
            entity_id=rev_oid,
            metadata={
                "flat_id": flat_oid,
                "bill_id": bill_oid,
                "payment_id": rev_oid,
                "reverses_payment_id": orig_oid,
                "amount": str(-orig_amount),
                "reason": req.reason,
                "status": new_status,
            },
            actor=actor,
            session=session,
            society_id=society_id if society_id is not None else orig.get("society_id"),
        )
        await record_ledger_entry(
            db,
            society_id=society_id if society_id is not None else orig.get("society_id"),
            flat_id=flat_oid,
            resident_id=bill.get("resident_id"),
            transaction_date=now_utc,
            entry_type="payment_reversal",
            source_type="payment_reversal",
            source_id=rev_oid,
            description=f"Payment Reversal ({orig['receipt_number']}: {req.reason})",
            debit=round_currency(orig_amount),
            reference_number=reversal_doc["receipt_number"],
            metadata={"reverses_payment_id": str(orig_oid), "bill_id": str(bill_oid)},
            session=session,
        )
        eff_rev_soc_id = society_id if society_id is not None else orig.get("society_id")
        if eff_rev_soc_id is not None and hasattr(db, "journal_entries"):
            import inspect
            orig_je_res = db.journal_entries.find_one(
                tenant_query(
                    eff_rev_soc_id,
                    {
                        "source_module": "payment",
                        "source_id": orig_oid,
                        "voucher_type": "Receipt",
                        "status": "Posted",
                    },
                ),
                session=session,
            )
            orig_je = await orig_je_res if inspect.isawaitable(orig_je_res) else None
            if orig_je is not None:
                await reverse_journal_entry(
                    db,
                    eff_rev_soc_id,
                    str(orig_je["_id"]),
                    idempotency_key=f"pay-rev:{req.idempotency_key}",
                    reason=req.reason,
                    reversal_date=now_utc.date(),
                    actor=actor,
                    session=session,
                )

        reversal_doc["id"] = str(rev_oid)
        return reversal_doc

    return await run_in_transaction(client, _tx)


async def render_and_store_receipt_document(
    db: AsyncDatabase,
    payment_id: str,
    fmt: str = "docx",
    society_id: ObjectId | None = None,
) -> tuple[bytes, str]:
    """Generate standalone receipt DOCX or PDF from immutable payment & allocation records."""
    if not ObjectId.is_valid(payment_id):
        raise ValueError("Invalid payment ID.")
    payment_oid = ObjectId(payment_id)
    payment = await db.payments.find_one(tenant_query(society_id, {"_id": payment_oid}))
    if not payment or payment.get("entry_type") != "payment":
        raise ValueError("Payment not found.")
    eff_society_id = society_id if society_id is not None else payment.get("society_id")

    receipt = await db.receipts.find_one({"payment_id": payment_oid})
    if not receipt:
        raise ValueError("Receipt not found for payment.")

    bill = await db.bills.find_one({"_id": payment["bill_id"], "flat_id": payment["flat_id"]})
    if not bill:
        raise ValueError("Associated bill not found.")
    flat = await db.flats.find_one({"_id": payment["flat_id"]})
    if not flat:
        raise ValueError("Associated flat not found.")

    resident = None
    if bill.get("resident_id"):
        resident = await db.residents.find_one({"_id": bill["resident_id"], "flat_id": flat["_id"]})
    if resident is None:
        resident = await db.residents.find_one({"flat_id": flat["_id"], "is_active": True, "is_primary": True})

    allocations = await db.payment_allocations.find({"payment_id": payment_oid}).to_list(length=10)
    docx_bytes = await asyncio.to_thread(
        generate_standalone_receipt_docx, receipt, payment, allocations, bill, flat, resident
    )

    storage = StorageService()
    docx_key = tenant_storage_key(eff_society_id, f"receipts/{receipt['receipt_number']}_{payment_id}.docx")
    await asyncio.to_thread(
        storage.put_bytes,
        docx_key,
        docx_bytes,
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    update_fields: dict = {"docx_storage_key": docx_key}

    if fmt == "pdf":
        pdf_bytes = await asyncio.to_thread(convert_docx_bytes_to_pdf, docx_bytes)
        pdf_key = f"receipts/{receipt['receipt_number']}_{payment_id}.pdf"
        await asyncio.to_thread(storage.put_bytes, pdf_key, pdf_bytes, "application/pdf")
        update_fields["pdf_storage_key"] = pdf_key
        await db.receipts.update_one({"_id": receipt["_id"]}, {"$set": update_fields})
        await write_audit_log(
            db,
            action="receipt.pdf_generated",
            entity_type="receipt",
            entity_id=receipt["_id"],
            metadata={"flat_id": flat["_id"], "payment_id": payment_oid, "receipt_number": receipt["receipt_number"]},
            society_id=eff_society_id,
        )
        return pdf_bytes, f"Receipt_{receipt['receipt_number']}.pdf"

    await db.receipts.update_one({"_id": receipt["_id"]}, {"$set": update_fields})
    await write_audit_log(
        db,
        action="receipt.docx_generated",
        entity_type="receipt",
        entity_id=receipt["_id"],
        metadata={"flat_id": flat["_id"], "payment_id": payment_oid, "receipt_number": receipt["receipt_number"]},
        society_id=eff_society_id,
    )
    return docx_bytes, f"Receipt_{receipt['receipt_number']}.docx"
