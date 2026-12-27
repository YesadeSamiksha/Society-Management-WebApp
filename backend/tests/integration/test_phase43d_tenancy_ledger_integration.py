import asyncio
from datetime import date, datetime, timezone
from decimal import Decimal
import pytest
from bson import ObjectId
from bson.decimal128 import Decimal128

from app.schemas.billing import BillGenerateRequest, ChargeLineItem
from app.schemas.payment import (
    CreditApplicationRequest,
    CreditReversalRequest,
    ManualAllocationInput,
    PaymentCreateRequest,
    PaymentReversalRequest,
)
from pymongo.errors import DuplicateKeyError
from app.db.decimal_utils import to_decimal128
from app.db.migrations.m001_multi_society_foundation import (
    check_bill_number_index_readiness,
    run_m001_migration,
)
from app.services import billing_service, payment_service
from app.services.billing_service import generate_bill
from app.services.credit_service import apply_advance_credit, reverse_advance_credit
from app.services.ledger_service import get_outstanding_dues, list_member_ledger
from app.services.payment_service import record_payment, reverse_payment


def _unique_synthetic_year(run_tag: str) -> int:
    return 2050 + (int(run_tag[-4:], 16) % 45)


async def _cleanup_bill_artifacts(db, tracked, bill_id: ObjectId, society_id: ObjectId) -> None:
    entity_ids = [bill_id]
    for p in await db.payments.find({"society_id": society_id, "bill_id": bill_id}).to_list(length=50):
        tracked["payments"].append(p["_id"])
        entity_ids.append(p["_id"])
    for a in await db.payment_allocations.find({"society_id": society_id, "bill_id": bill_id}).to_list(length=50):
        tracked["payment_allocations"].append(a["_id"])
    for r in await db.receipts.find({"society_id": society_id, "bill_id": bill_id}).to_list(length=50):
        tracked["receipts"].append(r["_id"])
    for ct in await db.credit_transactions.find({"society_id": society_id, "bill_id": bill_id}).to_list(length=50):
        tracked.setdefault("credit_transactions", []).append(ct["_id"])
        entity_ids.append(ct["_id"])
    for ml in await db.member_ledger_entries.find({"society_id": society_id}).to_list(length=100):
        tracked.setdefault("member_ledger_entries", []).append(ml["_id"])
    for al in await db.audit_logs.find({"society_id": society_id}).to_list(length=100):
        tracked["audit_logs"].append(al["_id"])


async def test_integration_bill_payment_credit_and_reversals_ledger_atomicity(mongo_test_db):
    db, _, run_tag, tracked = mongo_test_db
    soc_id = ObjectId()
    flat_id = ObjectId()
    syn_year = _unique_synthetic_year(run_tag)
    now = datetime.now(timezone.utc)

    tracked.setdefault("societies", []).append(soc_id)
    tracked["flats"].append(flat_id)
    tracked["counters"].extend([
        f"{soc_id}:bill_{syn_year}_01",
        f"{soc_id}:receipt_{syn_year}",
    ])

    await db.societies.insert_one({
        "_id": soc_id,
        "code": f"SOC-{run_tag}",
        "name": f"Test Society {run_tag}",
        "financial_year_start": "04-01",
        "status": "Active",
        "created_at": now,
        "updated_at": now,
    })
    await db.flats.insert_one({
        "_id": flat_id,
        "society_id": soc_id,
        "flat_number": f"L-{run_tag}",
        "wing": "A",
        "status": "occupied",
        "created_at": now,
    })

    # 1. Bill generation -> ledger debit
    bill = await generate_bill(
        db,
        BillGenerateRequest(
            flat_id=str(flat_id),
            period_year=syn_year,
            period_month=1,
            bill_date=date(syn_year, 1, 1),
            previous_outstanding_principal=Decimal("500.00"),
            line_items=[ChargeLineItem(code="maintenance", description="Maintenance", amount=Decimal("1000.00"))],
        ),
        society_id=soc_id,
    )
    bill_id = bill["_id"]
    tracked["bills"].append(bill_id)

    bill_ledger = await db.member_ledger_entries.find_one({
        "society_id": soc_id,
        "source_type": "bill",
        "source_id": bill_id,
        "entry_type": "bill",
    })
    assert bill_ledger is not None
    assert isinstance(bill_ledger["debit"], Decimal128)
    assert bill_ledger["debit"].to_decimal() == Decimal("1000.00")

    # 2. Partial payment (600.00) + second payment (400.00) -> ledger credits
    p1 = await record_payment(
        db,
        PaymentCreateRequest(
            idempotency_key=f"p1-{run_tag}",
            flat_id=str(flat_id),
            bill_id=str(bill_id),
            effective_payment_date=date(syn_year, 1, 5),
            amount=Decimal("600.00"),
            payment_mode="NEFT",
            manual_allocation=ManualAllocationInput(current_charges_amount=Decimal("600.00")),
        ),
        society_id=soc_id,
    )
    p2 = await record_payment(
        db,
        PaymentCreateRequest(
            idempotency_key=f"p2-{run_tag}",
            flat_id=str(flat_id),
            bill_id=str(bill_id),
            effective_payment_date=date(syn_year, 1, 6),
            amount=Decimal("400.00"),
            payment_mode="UPI",
            manual_allocation=ManualAllocationInput(current_charges_amount=Decimal("400.00")),
        ),
        society_id=soc_id,
    )
    b_after_pay = await db.bills.find_one({"_id": bill_id})
    assert b_after_pay["balance_due"].to_decimal() == Decimal("500.00")

    # 3. Payment reversal -> compensating debit entry
    rev_res = await reverse_payment(
        db,
        str(p2["_id"]),
        PaymentReversalRequest(
            idempotency_key=f"rev-p2-{run_tag}",
            reason="Cheque bounce test",
        ),
        actor="admin_test",
        society_id=soc_id,
    )
    rev_entry = await db.member_ledger_entries.find_one({
        "society_id": soc_id,
        "source_type": "payment_reversal",
        "source_id": rev_res["_id"],
        "entry_type": "payment_reversal",
    })
    assert rev_entry is not None
    assert rev_entry["debit"].to_decimal() == Decimal("400.00")

    # 4. Advance credit application & reversal
    await db.bills.update_one(
        {"_id": bill_id},
        {
            "$set": {
                "opening_credit_balance": to_decimal128("300.00"),
                "remaining_advance_credit": to_decimal128("300.00"),
            }
        },
    )
    credit_res = await apply_advance_credit(
        db,
        str(bill_id),
        CreditApplicationRequest(
            idempotency_key=f"cred-app-{run_tag}",
            amount=Decimal("200.00"),
            reason="Apply verified opening credit",
        ),
        actor="admin_test",
        society_id=soc_id,
    )
    assert credit_res["remaining_advance_credit"] == "100.00"
    assert credit_res["balance_due"] == "700.00"

    cred_tx = await db.credit_transactions.find_one({"society_id": soc_id, "idempotency_key": f"cred-app-{run_tag}"})
    assert cred_tx is not None
    cred_ledger = await db.member_ledger_entries.find_one({
        "society_id": soc_id,
        "source_type": "credit_transaction",
        "source_id": cred_tx["_id"],
        "entry_type": "credit_application",
    })
    assert cred_ledger is not None
    assert cred_ledger["credit"].to_decimal() == Decimal("200.00")

    rev_cred_res = await reverse_advance_credit(
        db,
        str(cred_tx["_id"]),
        CreditReversalRequest(
            idempotency_key=f"cred-rev-{run_tag}",
            reason="Reverse test credit application",
        ),
        actor="admin_test",
        society_id=soc_id,
    )
    assert rev_cred_res["remaining_advance_credit"] == "300.00"
    assert rev_cred_res["balance_due"] == "900.00"

    # 5. Unified ledger + dues totals
    ledger_page = await list_member_ledger(db, society_id=soc_id, flat_id=str(flat_id))
    assert ledger_page["total"] == 6
    assert ledger_page["closing_balance"] == "400.00"

    dues = await get_outstanding_dues(db, society_id=soc_id, flat_id=str(flat_id))
    assert dues["grand_total_outstanding"] == "900.00"

    await _cleanup_bill_artifacts(db, tracked, bill_id, soc_id)


async def test_integration_ledger_write_failure_rolls_back_bill_and_payment(mongo_test_db, monkeypatch):
    db, _, run_tag, tracked = mongo_test_db
    soc_id = ObjectId()
    flat_id = ObjectId()
    syn_year = _unique_synthetic_year(run_tag)
    now = datetime.now(timezone.utc)

    tracked.setdefault("societies", []).append(soc_id)
    tracked["flats"].append(flat_id)
    tracked["counters"].extend([
        f"{soc_id}:bill_{syn_year}_02",
        f"{soc_id}:receipt_{syn_year}",
    ])

    await db.societies.insert_one({
        "_id": soc_id,
        "code": f"RB-{run_tag}",
        "name": f"Rollback Society {run_tag}",
        "financial_year_start": "04-01",
        "status": "Active",
        "created_at": now,
        "updated_at": now,
    })
    await db.flats.insert_one({
        "_id": flat_id,
        "society_id": soc_id,
        "flat_number": f"RB-{run_tag}",
        "status": "occupied",
        "created_at": now,
    })

    # Fail inside bill transaction when writing ledger
    async def _fail_ledger(*args, **kwargs):
        raise RuntimeError("simulated ledger failure")

    monkeypatch.setattr(billing_service, "record_ledger_entry", _fail_ledger)
    with pytest.raises(RuntimeError, match="simulated ledger failure"):
        await generate_bill(
            db,
            BillGenerateRequest(
                flat_id=str(flat_id),
                period_year=syn_year,
                period_month=2,
                bill_date=date(syn_year, 2, 1),
                previous_outstanding_principal=Decimal("0.00"),
                line_items=[ChargeLineItem(code="maintenance", description="Maintenance", amount=Decimal("500.00"))],
            ),
            society_id=soc_id,
        )

    assert await db.bills.count_documents({"society_id": soc_id}) == 0
    assert await db.member_ledger_entries.count_documents({"society_id": soc_id}) == 0

    # Restore bill ledger, create valid bill, then fail payment ledger
    monkeypatch.undo()
    bill = await generate_bill(
        db,
        BillGenerateRequest(
            flat_id=str(flat_id),
            period_year=syn_year,
            period_month=2,
            bill_date=date(syn_year, 2, 1),
            previous_outstanding_principal=Decimal("0.00"),
            line_items=[ChargeLineItem(code="maintenance", description="Maintenance", amount=Decimal("500.00"))],
        ),
        society_id=soc_id,
    )
    tracked["bills"].append(bill["_id"])

    monkeypatch.setattr(payment_service, "record_ledger_entry", _fail_ledger)
    with pytest.raises(RuntimeError, match="simulated ledger failure"):
        await record_payment(
            db,
            PaymentCreateRequest(
                idempotency_key=f"rb-pay-{run_tag}",
                flat_id=str(flat_id),
                bill_id=str(bill["_id"]),
                effective_payment_date=date(syn_year, 2, 5),
                amount=Decimal("200.00"),
                payment_mode="NEFT",
                manual_allocation=ManualAllocationInput(current_charges_amount=Decimal("200.00")),
            ),
            society_id=soc_id,
        )

    assert await db.payments.count_documents({"society_id": soc_id}) == 0
    assert await db.payment_allocations.count_documents({"society_id": soc_id}) == 0
    assert await db.receipts.count_documents({"society_id": soc_id}) == 0
    assert await db.member_ledger_entries.count_documents({"society_id": soc_id}) == 1
    bill_after = await db.bills.find_one({"_id": bill["_id"]})
    assert bill_after["balance_due"].to_decimal() == Decimal("500.00")

    await _cleanup_bill_artifacts(db, tracked, bill["_id"], soc_id)


async def test_integration_idempotency_and_concurrent_bill_ledger(mongo_test_db):
    db, _, run_tag, tracked = mongo_test_db
    soc_id = ObjectId()
    f1_id = ObjectId()
    f2_id = ObjectId()
    syn_year = _unique_synthetic_year(run_tag)
    now = datetime.now(timezone.utc)

    tracked.setdefault("societies", []).append(soc_id)
    tracked["flats"].extend([f1_id, f2_id])
    tracked["counters"].extend([
        f"{soc_id}:bill_{syn_year}_04",
        f"{soc_id}:receipt_{syn_year}",
    ])

    await db.societies.insert_one({
        "_id": soc_id,
        "code": f"CON-{run_tag}",
        "name": f"Concurrent Society {run_tag}",
        "financial_year_start": "04-01",
        "status": "Active",
        "created_at": now,
        "updated_at": now,
    })
    await db.flats.insert_many([
        {"_id": f1_id, "society_id": soc_id, "flat_number": f"C1-{run_tag}", "status": "occupied", "created_at": now},
        {"_id": f2_id, "society_id": soc_id, "flat_number": f"C2-{run_tag}", "status": "occupied", "created_at": now},
    ])

    b1, b2 = await asyncio.gather(
        generate_bill(
            db,
            BillGenerateRequest(
                flat_id=str(f1_id),
                period_year=syn_year,
                period_month=4,
                bill_date=date(syn_year, 4, 1),
                previous_outstanding_principal=Decimal("0.00"),
                line_items=[ChargeLineItem(code="maintenance", description="Maintenance", amount=Decimal("800.00"))],
            ),
            society_id=soc_id,
        ),
        generate_bill(
            db,
            BillGenerateRequest(
                flat_id=str(f2_id),
                period_year=syn_year,
                period_month=4,
                bill_date=date(syn_year, 4, 1),
                previous_outstanding_principal=Decimal("0.00"),
                line_items=[ChargeLineItem(code="maintenance", description="Maintenance", amount=Decimal("900.00"))],
            ),
            society_id=soc_id,
        ),
    )
    tracked["bills"].extend([b1["_id"], b2["_id"]])
    assert b1["bill_number"] != b2["bill_number"]
    assert await db.member_ledger_entries.count_documents({"society_id": soc_id, "entry_type": "bill"}) == 2

    pay_req = PaymentCreateRequest(
        idempotency_key=f"idem-{run_tag}",
        flat_id=str(f1_id),
        bill_id=str(b1["_id"]),
        effective_payment_date=date(syn_year, 4, 5),
        amount=Decimal("300.00"),
        payment_mode="NEFT",
        manual_allocation=ManualAllocationInput(current_charges_amount=Decimal("300.00")),
    )
    first_pay = await record_payment(db, pay_req, society_id=soc_id)
    second_pay = await record_payment(db, pay_req, society_id=soc_id)
    assert first_pay["_id"] == second_pay["_id"]
    assert await db.member_ledger_entries.count_documents({"society_id": soc_id, "entry_type": "payment"}) == 1

    await _cleanup_bill_artifacts(db, tracked, b1["_id"], soc_id)
    await _cleanup_bill_artifacts(db, tracked, b2["_id"], soc_id)


async def test_integration_two_society_isolation_and_resident_rbac_on_real_mongo(mongo_test_db):
    db, _, run_tag, tracked = mongo_test_db
    soc_a = ObjectId()
    soc_b = ObjectId()
    flat_a1 = ObjectId()
    flat_a2 = ObjectId()
    flat_b1 = ObjectId()
    syn_year = _unique_synthetic_year(run_tag)
    now = datetime.now(timezone.utc)

    tracked.setdefault("societies", []).extend([soc_a, soc_b])
    tracked["flats"].extend([flat_a1, flat_a2, flat_b1])
    tracked["counters"].extend([
        f"{soc_a}:bill_{syn_year}_05",
        f"{soc_b}:bill_{syn_year}_06",
    ])

    await db.societies.insert_many([
        {"_id": soc_a, "code": f"SA-{run_tag}", "name": "Society A", "financial_year_start": "04-01", "status": "Active", "created_at": now, "updated_at": now},
        {"_id": soc_b, "code": f"SB-{run_tag}", "name": "Society B", "financial_year_start": "04-01", "status": "Active", "created_at": now, "updated_at": now},
    ])
    await db.flats.insert_many([
        {"_id": flat_a1, "society_id": soc_a, "flat_number": f"A1-{run_tag}", "status": "occupied", "created_at": now},
        {"_id": flat_a2, "society_id": soc_a, "flat_number": f"A2-{run_tag}", "status": "occupied", "created_at": now},
        {"_id": flat_b1, "society_id": soc_b, "flat_number": f"B1-{run_tag}", "status": "occupied", "created_at": now},
    ])

    ba1 = await generate_bill(
        db,
        BillGenerateRequest(
            flat_id=str(flat_a1),
            period_year=syn_year,
            period_month=5,
            bill_date=date(syn_year, 5, 1),
            previous_outstanding_principal=Decimal("0.00"),
            line_items=[ChargeLineItem(code="maintenance", description="Maintenance", amount=Decimal("700.00"))],
        ),
        society_id=soc_a,
    )
    ba2 = await generate_bill(
        db,
        BillGenerateRequest(
            flat_id=str(flat_a2),
            period_year=syn_year,
            period_month=5,
            bill_date=date(syn_year, 5, 1),
            previous_outstanding_principal=Decimal("0.00"),
            line_items=[ChargeLineItem(code="maintenance", description="Maintenance", amount=Decimal("800.00"))],
        ),
        society_id=soc_a,
    )
    bb1 = await generate_bill(
        db,
        BillGenerateRequest(
            flat_id=str(flat_b1),
            period_year=syn_year,
            period_month=6,
            bill_date=date(syn_year, 6, 1),
            previous_outstanding_principal=Decimal("0.00"),
            line_items=[ChargeLineItem(code="maintenance", description="Maintenance", amount=Decimal("900.00"))],
        ),
        society_id=soc_b,
    )
    tracked["bills"].extend([ba1["_id"], ba2["_id"], bb1["_id"]])

    ledger_a = await list_member_ledger(db, society_id=soc_a)
    assert all(item["society_id"] == str(soc_a) for item in ledger_a["items"])
    assert ledger_a["total"] == 2

    res_a1 = await list_member_ledger(db, society_id=soc_a, allowed_flat_ids=(flat_a1,))
    assert res_a1["total"] == 1
    assert res_a1["items"][0]["flat_id"] == str(flat_a1)

    with pytest.raises(PermissionError):
        await list_member_ledger(db, society_id=soc_a, flat_id=str(flat_a2), allowed_flat_ids=(flat_a1,))

    with pytest.raises(PermissionError):
        await list_member_ledger(db, society_id=soc_a, flat_id=str(flat_b1), allowed_flat_ids=(flat_a1,))

    dues_b = await get_outstanding_dues(db, society_id=soc_b)
    assert dues_b["total_flats_with_dues"] == 1
    assert dues_b["items"][0]["flat_id"] == str(flat_b1)

    await _cleanup_bill_artifacts(db, tracked, ba1["_id"], soc_a)
    await _cleanup_bill_artifacts(db, tracked, ba2["_id"], soc_a)
    await _cleanup_bill_artifacts(db, tracked, bb1["_id"], soc_b)


async def test_integration_phase43_indexes_and_m001_dry_run_in_single_loop(mongo_test_db):
    db, _, run_tag, _ = mongo_test_db
    for col in (
        "societies",
        "wings",
        "committee_members",
        "staff",
        "vendors",
        "maintenance_configs",
        "member_ledger_entries",
        "credit_transactions",
    ):
        idx_info = await db[col].index_information()
        assert len(idx_info) >= 2, f"Expected compound indexes on {col}"

    dry_code = f"dry_{run_tag}"
    report1 = await run_m001_migration(db, dry_run=True, society_code=dry_code)
    report2 = await run_m001_migration(db, dry_run=True, society_code=dry_code)
    assert report1["dry_run"] is True
    assert report1["society_code"] == dry_code
    assert report1["collections"] == report2["collections"]
    assert "bill_number_readiness" in report1
    assert await db.societies.find_one({"code": dry_code}) is None


async def test_integration_cross_society_same_month_bill_number_and_within_society_uniqueness(mongo_test_db):
    db, _, run_tag, tracked = mongo_test_db
    soc_a = ObjectId()
    soc_b = ObjectId()
    flat_a = ObjectId()
    flat_b = ObjectId()
    flat_a2 = ObjectId()
    syn_year = _unique_synthetic_year(run_tag)
    now = datetime.now(timezone.utc)

    tracked.setdefault("societies", []).extend([soc_a, soc_b])
    tracked["flats"].extend([flat_a, flat_b, flat_a2])
    tracked["counters"].extend([
        f"{soc_a}:bill_{syn_year}_07",
        f"{soc_b}:bill_{syn_year}_07",
    ])

    await db.societies.insert_many([
        {"_id": soc_a, "code": f"BNA-{run_tag}", "name": "BillNum Soc A", "financial_year_start": "04-01", "status": "Active", "created_at": now, "updated_at": now},
        {"_id": soc_b, "code": f"BNB-{run_tag}", "name": "BillNum Soc B", "financial_year_start": "04-01", "status": "Active", "created_at": now, "updated_at": now},
    ])
    await db.flats.insert_many([
        {"_id": flat_a, "society_id": soc_a, "flat_number": f"BA1-{run_tag}", "status": "occupied", "created_at": now},
        {"_id": flat_a2, "society_id": soc_a, "flat_number": f"BA2-{run_tag}", "status": "occupied", "created_at": now},
        {"_id": flat_b, "society_id": soc_b, "flat_number": f"BB1-{run_tag}", "status": "occupied", "created_at": now},
    ])

    # Both societies generate bills in the same year & month -> both get seq=1 and identical bill_number
    bill_a = await generate_bill(
        db,
        BillGenerateRequest(
            flat_id=str(flat_a),
            period_year=syn_year,
            period_month=7,
            bill_date=date(syn_year, 7, 1),
            previous_outstanding_principal=Decimal("0.00"),
            line_items=[ChargeLineItem(code="maintenance", description="Maintenance", amount=Decimal("500.00"))],
        ),
        society_id=soc_a,
    )
    bill_b = await generate_bill(
        db,
        BillGenerateRequest(
            flat_id=str(flat_b),
            period_year=syn_year,
            period_month=7,
            bill_date=date(syn_year, 7, 1),
            previous_outstanding_principal=Decimal("0.00"),
            line_items=[ChargeLineItem(code="maintenance", description="Maintenance", amount=Decimal("600.00"))],
        ),
        society_id=soc_b,
    )
    tracked["bills"].extend([bill_a["_id"], bill_b["_id"]])
    assert bill_a["bill_number"] == bill_b["bill_number"]

    # Duplicate bill_number within the same society must still be rejected
    with pytest.raises(DuplicateKeyError):
        await db.bills.insert_one({
            "society_id": soc_a,
            "bill_number": bill_a["bill_number"],
            "flat_id": flat_a2,
            "period_year": syn_year,
            "period_month": 8,
        })

    # Readiness check detects a bill missing society_id without modifying it
    legacy_bill_id = ObjectId()
    tracked["bills"].append(legacy_bill_id)
    await db.bills.insert_one({
        "_id": legacy_bill_id,
        "bill_number": f"LEG-{run_tag}",
        "flat_id": flat_a2,
        "period_year": syn_year,
        "period_month": 9,
    })
    readiness = await check_bill_number_index_readiness(db)
    assert readiness["missing_society_id_count"] >= 1
    assert any(r["id"] == str(legacy_bill_id) for r in readiness["missing_society_id_records"])
    assert readiness["safe_to_replace_index"] is False

    await _cleanup_bill_artifacts(db, tracked, bill_a["_id"], soc_a)
    await _cleanup_bill_artifacts(db, tracked, bill_b["_id"], soc_b)
