import asyncio
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from bson import ObjectId
from bson.decimal128 import Decimal128
import pytest
from pymongo.errors import DuplicateKeyError

from app.db.decimal_utils import to_decimal, to_decimal128
from app.db.tx_utils import run_in_transaction
from app.schemas.billing import BillGenerateRequest, ChargeLineItem
from app.schemas.payment import ManualAllocationInput, PaymentCreateRequest
from app.services.billing_service import generate_bill
from app.services.payment_service import record_payment


def _unique_synthetic_year(run_tag: str) -> int:
    """Derive a valid synthetic year (2080-2099, within BillGenerateRequest <= 2100)."""
    return 2080 + (int(run_tag.split("_")[1][:4], 16) % 20)


async def test_integration_indexes_and_duplicate_rejection(mongo_test_db):
    db, _, run_tag, tracked = mongo_test_db
    now = datetime.now(timezone.utc)
    flat_no = f"ITEST-{run_tag}".upper()
    syn_year = _unique_synthetic_year(run_tag)

    f_res = await db.flats.insert_one({"flat_number": flat_no, "status": "occupied", "created_at": now})
    tracked["flats"].append(f_res.inserted_id)

    # Duplicate flat_number rejected by unique index
    with pytest.raises(DuplicateKeyError):
        await db.flats.insert_one({"flat_number": flat_no, "status": "occupied", "created_at": now})

    # Generate bill & verify duplicate (flat_id, period_year, period_month) rejected
    tracked["counters"].append(f"bill_{syn_year}_01")
    bill = await generate_bill(
        db,
        BillGenerateRequest(
            flat_id=str(f_res.inserted_id),
            period_year=syn_year,
            period_month=1,
            bill_date=date(syn_year, 1, 1),
            previous_outstanding_principal=Decimal("1000.00"),
            line_items=[ChargeLineItem(code="maintenance_charges", description="Maintenance Charges", amount=Decimal("750.00"))],
        ),
    )
    tracked["bills"].append(bill["_id"])
    for al in await db.audit_logs.find({"entity_id": bill["_id"]}).to_list(length=10):
        tracked["audit_logs"].append(al["_id"])

    with pytest.raises(DuplicateKeyError):
        await db.bills.insert_one({
            "bill_number": f"DUP-{run_tag}",
            "flat_id": f_res.inserted_id,
            "period_year": syn_year,
            "period_month": 1,
        })


async def test_integration_acid_transaction_rollback_leaves_no_partial_writes(mongo_test_db):
    db, client, run_tag, tracked = mongo_test_db
    flat_oid = ObjectId()
    bill_oid = ObjectId()
    tracked["flats"].append(flat_oid)
    tracked["bills"].append(bill_oid)
    syn_year = _unique_synthetic_year(run_tag)

    await db.flats.insert_one({"_id": flat_oid, "flat_number": f"RB-{run_tag}", "status": "occupied", "created_at": datetime.now(timezone.utc)})
    await db.bills.insert_one({
        "_id": bill_oid,
        "bill_number": f"RB-{run_tag}",
        "flat_id": flat_oid,
        "period_year": syn_year,
        "period_month": 2,
        "previous_outstanding_principal": to_decimal128("500.00"),
        "version": 1,
    })

    class _SimulatedMidTxAbort(RuntimeError):
        pass

    async def _aborted_tx(session):
        await db.payments.insert_one(
            {
                "idempotency_key": f"rb-key-{run_tag}",
                "flat_id": flat_oid,
                "bill_id": bill_oid,
                "amount": to_decimal128("100.00"),
            },
            session=session,
        )
        await db.bills.update_one(
            {"_id": bill_oid},
            {"$set": {"previous_outstanding_principal": to_decimal128("400.00")}},
            session=session,
        )
        raise _SimulatedMidTxAbort("deliberate abort")

    with pytest.raises(_SimulatedMidTxAbort):
        await run_in_transaction(client, _aborted_tx, max_retries=1)

    # Verify zero partial writes persisted
    assert await db.payments.find_one({"idempotency_key": f"rb-key-{run_tag}"}) is None
    bill_after = await db.bills.find_one({"_id": bill_oid})
    assert isinstance(bill_after["previous_outstanding_principal"], Decimal128)
    assert bill_after["previous_outstanding_principal"].to_decimal() == Decimal("500.00")


async def test_integration_decimal128_roundtrip_and_concurrent_payments(mongo_test_db):
    db, _, run_tag, tracked = mongo_test_db
    flat_oid = ObjectId()
    tracked["flats"].append(flat_oid)
    syn_year = _unique_synthetic_year(run_tag)
    tracked["counters"].append(f"bill_{syn_year}_03")
    tracked["counters"].append(f"receipt_{syn_year}")

    await db.flats.insert_one({"_id": flat_oid, "flat_number": f"CC-{run_tag}", "status": "occupied", "created_at": datetime.now(timezone.utc)})

    bill = await generate_bill(
        db,
        BillGenerateRequest(
            flat_id=str(flat_oid),
            period_year=syn_year,
            period_month=3,
            bill_date=date(syn_year, 3, 1),
            previous_outstanding_principal=Decimal("5000.00"),
            line_items=[ChargeLineItem(code="maintenance_charges", description="Maintenance Charges", amount=Decimal("750.00"))],
        ),
    )
    tracked["bills"].append(bill["_id"])

    req1 = PaymentCreateRequest(
        idempotency_key=f"cc-1-{run_tag}",
        flat_id=str(flat_oid),
        bill_id=str(bill["_id"]),
        effective_payment_date=date(syn_year, 3, 5),
        amount=Decimal("1000.50"),
        payment_mode="NEFT",
        manual_allocation=ManualAllocationInput(principal_amount=Decimal("1000.50")),
    )
    req2 = PaymentCreateRequest(
        idempotency_key=f"cc-2-{run_tag}",
        flat_id=str(flat_oid),
        bill_id=str(bill["_id"]),
        effective_payment_date=date(syn_year, 3, 6),
        amount=Decimal("500.25"),
        payment_mode="UPI",
        manual_allocation=ManualAllocationInput(principal_amount=Decimal("500.25")),
    )

    p1, p2 = await asyncio.gather(record_payment(db, req1), record_payment(db, req2))
    assert p1["receipt_number"] != p2["receipt_number"]

    # Track created payments, allocations, receipts, and audit logs for cleanup
    entity_ids = [bill["_id"]]
    for p in await db.payments.find({"bill_id": bill["_id"]}).to_list(length=10):
        tracked["payments"].append(p["_id"])
        entity_ids.append(p["_id"])
    for a in await db.payment_allocations.find({"bill_id": bill["_id"]}).to_list(length=10):
        tracked["payment_allocations"].append(a["_id"])
    for r in await db.receipts.find({"bill_id": bill["_id"]}).to_list(length=10):
        tracked["receipts"].append(r["_id"])
    for al in await db.audit_logs.find({"entity_id": {"$in": entity_ids}}).to_list(length=20):
        tracked["audit_logs"].append(al["_id"])

    updated_bill = await db.bills.find_one({"_id": bill["_id"]})
    assert isinstance(updated_bill["previous_outstanding_principal"], Decimal128)
    assert isinstance(updated_bill["total_payable"], Decimal128)
    assert isinstance(updated_bill["balance_due"], Decimal128)
    assert updated_bill["previous_outstanding_principal"].to_decimal() == Decimal("3499.25")
    assert to_decimal(updated_bill["previous_outstanding_principal"]) == Decimal("3499.25")


async def test_integration_historical_reconciliation_atomic_and_concurrent(mongo_test_db):
    db, _, run_tag, tracked = mongo_test_db
    flat_oid = ObjectId()
    bill_oid = ObjectId()
    p1_oid = ObjectId()
    p2_oid = ObjectId()
    now = datetime.now(timezone.utc)
    syn_year = _unique_synthetic_year(run_tag)

    tracked["flats"].append(flat_oid)
    tracked["bills"].append(bill_oid)
    tracked["payments"].extend([p1_oid, p2_oid])

    await db.flats.insert_one({"_id": flat_oid, "flat_number": f"HR-{run_tag}", "status": "occupied", "created_at": now})
    await db.bills.insert_one({
        "_id": bill_oid,
        "bill_number": f"HR-{run_tag}",
        "flat_id": flat_oid,
        "period_year": syn_year,
        "period_month": 4,
        "bill_month_label": "April",
        "bill_date": now,
        "line_items": [{"code": "maintenance_charges", "description": "Maintenance Charges", "amount": to_decimal128("800.00")}],
        "previous_outstanding_principal": to_decimal128("1000.00"),
        "current_charges": to_decimal128("800.00"),
        "imported_historical_interest": to_decimal128("50.00"),
        "accumulated_interest": to_decimal128("50.00"),
        "total_payable": to_decimal128("1850.00"),
        "paid_principal": to_decimal128("0.00"),
        "paid_interest": to_decimal128("0.00"),
        "paid_current_charges": to_decimal128("0.00"),
        "paid_amount": to_decimal128("700.00"),
        "unallocated_paid_amount": to_decimal128("700.00"),
        "balance_due": None,
        "balance_reconciled": False,
        "distribution_status": "undistributed",
        "status": "unreconciled_historical",
        "version": 1,
    })

    for pid, amt, is_dup, rcpt in [(p1_oid, "400.00", False, f"HR1-{run_tag}"), (p2_oid, "300.00", True, f"HR2-{run_tag}")]:
        await db.payments.insert_one({
            "_id": pid,
            "entry_type": "historical_import",
            "flat_id": flat_oid,
            "bill_id": bill_oid,
            "effective_payment_date": now,
            "recorded_at": now,
            "amount": to_decimal128(amt),
            "payment_mode": "NEFT",
            "allocation_mode": "UNALLOCATED_HISTORICAL",
            "allocation_status": "unallocated",
            "possible_duplicate": is_dup,
            "duplicate_review_status": "pending_review" if is_dup else "not_applicable",
            "needs_admin_review": True,
            "policy_version": 0,
            "receipt_number": rcpt,
        })

    from app.schemas.payment import HistoricalAllocationRequest, HistoricalDuplicateResolutionRequest
    from app.services.reconciliation_service import allocate_historical_payment, resolve_historical_duplicate

    # Concurrent duplicate resolution + allocation on different payments of same bill
    res_dup, res_alloc = await asyncio.gather(
        resolve_historical_duplicate(
            db,
            str(p2_oid),
            HistoricalDuplicateResolutionRequest(
                idempotency_key=f"hr-dup-{run_tag}",
                decision="void_duplicate",
                reason="Verified duplicate",
            ),
        ),
        allocate_historical_payment(
            db,
            str(p1_oid),
            HistoricalAllocationRequest(
                idempotency_key=f"hr-alloc-{run_tag}",
                reason="Verified register",
                manual_allocation=ManualAllocationInput(
                    principal_amount=Decimal("250.00"),
                    interest_amount=Decimal("50.00"),
                    current_charges_amount=Decimal("100.00"),
                ),
            ),
        ),
    )

    # Track allocations, operations, and audit logs for cleanup
    for a in await db.payment_allocations.find({"bill_id": bill_oid}).to_list(length=10):
        tracked["payment_allocations"].append(a["_id"])
    for op in await db.reconciliation_operations.find({"bill_id": bill_oid}).to_list(length=10):
        tracked.setdefault("reconciliation_operations", []).append(op["_id"])
    for al in await db.audit_logs.find({"entity_id": {"$in": [p1_oid, p2_oid]}}).to_list(length=10):
        tracked["audit_logs"].append(al["_id"])

    final_bill = await db.bills.find_one({"_id": bill_oid})
    assert final_bill["balance_reconciled"] is True
    assert isinstance(final_bill["balance_due"], Decimal128)
    assert final_bill["balance_due"].to_decimal() == Decimal("1450.00")


async def test_integration_login_rate_limit_atomic_reservation_and_indexes(mongo_test_db):
    from app.services.rate_limit_service import reserve_login_attempt, reset_login_rate_limit

    db, _, run_tag, tracked = mongo_test_db
    rl_key = f"login:ip:itest-{run_tag}"

    # Verify indexes exist on login_rate_limits
    idx_info = await db.login_rate_limits.index_information()
    assert "uniq_login_rate_limit_key" in idx_info
    assert "ttl_login_rate_limit_expires" in idx_info
    assert idx_info["ttl_login_rate_limit_expires"].get("expireAfterSeconds") == 0

    try:
        # 8 concurrent reservation attempts against real MongoDB Atlas
        results = await asyncio.gather(*[reserve_login_attempt(db, rl_key) for _ in range(8)])
        admitted = [r for r in results if r is None]
        blocked = [r for r in results if r is not None]
        assert len(admitted) == 5
        assert len(blocked) == 3
        assert all(sec >= 1 for sec in blocked)

        # Simulate expired window and verify reset
        await db.login_rate_limits.update_one(
            {"key": rl_key},
            {"$set": {"expires_at": datetime.now(timezone.utc) - timedelta(seconds=1)}},
        )
        assert await reserve_login_attempt(db, rl_key) is None

        # Successful login reset clears the counter
        await reset_login_rate_limit(db, rl_key)
        assert await db.login_rate_limits.find_one({"key": rl_key}) is None
    finally:
        doc = await db.login_rate_limits.find_one({"key": rl_key})
        if doc:
            tracked.setdefault("login_rate_limits", []).append(doc["_id"])
