from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from bson import ObjectId
from bson.decimal128 import Decimal128
import pytest

from app.db.decimal_utils import to_decimal128
from app.schemas.accounting import (
    AccountCreateRequest,
    AccountingMappingBulkUpdateRequest,
    AccountingMappingItemInput,
    AccountingPeriodCreateRequest,
    BankAccountCreateRequest,
    SocietyAccountingConfigUpdateRequest,
)
from app.schemas.billing import BillGenerateRequest, ChargeLineItem
from app.schemas.payment import (
    CreditApplicationRequest,
    CreditReversalRequest,
    ManualAllocationInput,
    PaymentCreateRequest,
    PaymentReversalRequest,
)
from app.services import journal_posting_service
from app.services.accounting_foundation_service import (
    create_account,
    create_bank_account,
    create_period,
    seed_system_control_accounts,
    update_accounting_config,
    update_accounting_mappings,
)
from app.services.billing_service import accrue_interest_for_bill, generate_bill
from app.services.credit_service import apply_advance_credit, reverse_advance_credit
from app.services.payment_service import record_payment, reverse_payment


async def _setup_ready_society_on_mongo(db, soc_id: ObjectId, syn_year: int, run_tag: str):
    fy_label = f"{syn_year}-{syn_year + 1}"
    ctrls = {c["control_role"]: c for c in await seed_system_control_accounts(db, soc_id)}
    inc_m = await create_account(db, soc_id, AccountCreateRequest(code="INC-M", name="Maint", account_group="Income", account_type="Operating Income", normal_balance="Credit"))
    inc_i = await create_account(db, soc_id, AccountCreateRequest(code="INC-I", name="Int", account_group="Income", account_type="Operating Income", normal_balance="Credit"))
    ap = await create_account(db, soc_id, AccountCreateRequest(code="LIAB-AP", name="AP", account_group="Liability", account_type="Current Liability", normal_balance="Credit"))
    await create_period(db, soc_id, AccountingPeriodCreateRequest(financial_year="2026-2027", start_date=date(2026, 4, 1), end_date=date(2027, 3, 31)))
    await create_period(db, soc_id, AccountingPeriodCreateRequest(financial_year=fy_label, start_date=date(syn_year, 4, 1), end_date=date(syn_year + 1, 3, 31)))
    await update_accounting_mappings(
        db, soc_id,
        AccountingMappingBulkUpdateRequest(mappings=[
            AccountingMappingItemInput(event_key="maintenance_income", coa_account_id=inc_m["id"]),
            AccountingMappingItemInput(event_key="interest_income", coa_account_id=inc_i["id"]),
            AccountingMappingItemInput(event_key="member_receivables_control", coa_account_id=ctrls["member_receivables_control"]["id"]),
            AccountingMappingItemInput(event_key="advance_credit_liability", coa_account_id=ctrls["advance_credit_liability"]["id"]),
            AccountingMappingItemInput(event_key="cash", coa_account_id=ctrls["cash"]["id"]),
            AccountingMappingItemInput(event_key="bank", coa_account_id=ctrls["bank"]["id"]),
            AccountingMappingItemInput(event_key="vendor_payable", coa_account_id=ap["id"]),
        ]),
    )
    await create_bank_account(
        db, soc_id,
        BankAccountCreateRequest(
            account_display_name=f"Bank-{soc_id}-{run_tag}",
            bank_name="HDFC",
            account_holder_name="CHS",
            account_number="1234567890",
            coa_account_id=ctrls["bank"]["id"],
            is_primary=True,
        ),
    )
    await update_accounting_config(
        db, soc_id,
        SocietyAccountingConfigUpdateRequest(accounting_enabled=True, accounting_go_live_date=date(2026, 4, 1)),
    )
    return ctrls, inc_m, inc_i


async def test_integration_operational_gl_hooks_end_to_end_and_isolation(mongo_test_db):
    db, _, run_tag, tracked = mongo_test_db
    soc_a = ObjectId()
    soc_dis = ObjectId()
    flat_a = ObjectId()
    flat_dis = ObjectId()
    now = datetime.now(timezone.utc)
    syn_year = 2050 + (int(run_tag[-4:], 16) % 45)
    fy_label = f"{syn_year}-{syn_year + 1}"

    tracked.setdefault("societies", []).extend([soc_a, soc_dis])
    tracked["flats"].extend([flat_a, flat_dis])
    tracked["counters"].extend([
        f"{soc_a}:bill_{syn_year}_04",
        f"{soc_dis}:bill_{syn_year}_04",
        f"{soc_a}:receipt_{syn_year}",
        f"{soc_a}:voucher_Billing_2026-2027",
        f"{soc_a}:voucher_Receipt_2026-2027",
        f"{soc_a}:voucher_Reversal_2026-2027",
        f"{soc_a}:voucher_Journal_2026-2027",
        f"{soc_a}:voucher_Billing_{fy_label}",
        f"{soc_a}:voucher_Receipt_{fy_label}",
        f"{soc_a}:voucher_Reversal_{fy_label}",
        f"{soc_a}:voucher_Journal_{fy_label}",
    ])

    await db.societies.insert_many([
        {"_id": soc_a, "code": f"GLA-{run_tag}", "name": "GL Enabled Soc", "financial_year_start": "04-01", "status": "Active", "created_at": now, "updated_at": now},
        {"_id": soc_dis, "code": f"GLD-{run_tag}", "name": "GL Disabled Soc", "financial_year_start": "04-01", "status": "Active", "created_at": now, "updated_at": now},
    ])
    await db.flats.insert_many([
        {"_id": flat_a, "society_id": soc_a, "flat_number": f"GLA1-{run_tag}", "status": "occupied", "created_at": now},
        {"_id": flat_dis, "society_id": soc_dis, "flat_number": f"GLD1-{run_tag}", "status": "occupied", "created_at": now},
    ])

    ctrls, inc_m, inc_i = await _setup_ready_society_on_mongo(db, soc_a, syn_year, run_tag)

    # 1. Pre-go-live bill -> no GL journal created
    pre_bill = await generate_bill(
        db,
        BillGenerateRequest(
            flat_id=str(flat_a),
            period_year=syn_year,
            period_month=3,
            bill_date=date(2026, 3, 15),
            previous_outstanding_principal=Decimal("0.00"),
            line_items=[ChargeLineItem(code="maintenance", description="Pre Go-Live", amount=Decimal("500.00"))],
        ),
        society_id=soc_a,
    )
    tracked["bills"].append(pre_bill["_id"])
    assert await db.journal_entries.count_documents({"society_id": soc_a}) == 0

    # 2. Disabled society bill -> no GL journal created
    dis_bill = await generate_bill(
        db,
        BillGenerateRequest(
            flat_id=str(flat_dis),
            period_year=syn_year,
            period_month=4,
            bill_date=date(syn_year, 4, 1),
            previous_outstanding_principal=Decimal("0.00"),
            line_items=[ChargeLineItem(code="maintenance", description="Disabled Soc", amount=Decimal("700.00"))],
        ),
        society_id=soc_dis,
    )
    tracked["bills"].append(dis_bill["_id"])
    assert await db.journal_entries.count_documents({"society_id": soc_dis}) == 0

    # 3. Post-go-live bill -> Billing journal (Dr AR Control, Cr Maint Income)
    bill = await generate_bill(
        db,
        BillGenerateRequest(
            flat_id=str(flat_a),
            period_year=syn_year,
            period_month=4,
            bill_date=date(syn_year, 4, 1),
            previous_outstanding_principal=Decimal("1000.00"),
            line_items=[ChargeLineItem(code="maintenance", description="Apr Maint", amount=Decimal("1500.00"))],
        ),
        society_id=soc_a,
    )
    tracked["bills"].append(bill["_id"])
    je_bill = await db.journal_entries.find_one({"society_id": soc_a, "source_module": "billing", "source_id": bill["_id"]})
    assert je_bill is not None
    assert je_bill["status"] == "Posted"
    assert isinstance(je_bill["total_debit"], Decimal128)
    assert je_bill["total_debit"].to_decimal() == Decimal("1500.00")

    # 4. Interest accrual -> Billing journal (Dr AR Control, Cr Interest Income)
    await db.bills.update_one(
        {"_id": bill["_id"]},
        {
            "$set": {
                "distribution_status": "distributed",
                "due_date": datetime.combine(date(syn_year, 4, 10), datetime.min.time(), tzinfo=timezone.utc),
                "interest_accrual_start_date": datetime.combine(date(syn_year, 4, 11), datetime.min.time(), tzinfo=timezone.utc),
                "status": "overdue",
            }
        },
    )
    await accrue_interest_for_bill(db, bill["_id"], as_of_date=date(syn_year, 4, 21))
    je_int = await db.journal_entries.find_one({"society_id": soc_a, "source_module": "interest"})
    assert je_int is not None
    assert je_int["total_debit"].to_decimal() > Decimal("0.00")

    # 5. Payment receipt -> Receipt journal (Dr Bank, Cr AR Control)
    pay = await record_payment(
        db,
        PaymentCreateRequest(
            idempotency_key=f"glpay-{run_tag}",
            flat_id=str(flat_a),
            bill_id=str(bill["_id"]),
            effective_payment_date=date(syn_year, 4, 22),
            amount=Decimal("600.00"),
            payment_mode="NEFT",
            manual_allocation=ManualAllocationInput(current_charges_amount=Decimal("600.00")),
        ),
        society_id=soc_a,
    )
    je_pay = await db.journal_entries.find_one({"society_id": soc_a, "source_module": "payment", "source_id": pay["_id"]})
    assert je_pay is not None
    assert je_pay["voucher_type"] == "Receipt"
    assert je_pay["total_debit"].to_decimal() == Decimal("600.00")

    # 6. Payment reversal -> Reversal journal (exact reversal of je_pay)
    rev_pay = await reverse_payment(
        db,
        str(pay["_id"]),
        PaymentReversalRequest(idempotency_key=f"glrev-{run_tag}", reason="Bounce"),
        society_id=soc_a,
    )
    je_rev_pay = await db.journal_entries.find_one({"society_id": soc_a, "source_module": "journal_reversal", "source_id": je_pay["_id"]})
    assert je_rev_pay is not None
    assert je_rev_pay["voucher_type"] == "Reversal"
    assert je_rev_pay["reverses_journal_id"] == je_pay["_id"]
    assert je_rev_pay["total_debit"].to_decimal() == Decimal("600.00")

    # 7. Advance credit application & reversal -> Journal & Reversal
    await db.bills.update_one(
        {"_id": bill["_id"]},
        {"$set": {"opening_credit_balance": to_decimal128("400.00"), "remaining_advance_credit": to_decimal128("400.00")}},
    )
    await apply_advance_credit(
        db, str(bill["_id"]),
        CreditApplicationRequest(idempotency_key=f"glcred-{run_tag}", amount=Decimal("250.00"), reason="Approved credit"),
        society_id=soc_a,
    )
    cred_tx = await db.credit_transactions.find_one({"society_id": soc_a, "idempotency_key": f"glcred-{run_tag}"})
    je_cred = await db.journal_entries.find_one({"society_id": soc_a, "source_module": "credit_application", "source_id": cred_tx["_id"]})
    assert je_cred is not None
    assert je_cred["total_debit"].to_decimal() == Decimal("250.00")

    await reverse_advance_credit(
        db, str(cred_tx["_id"]),
        CreditReversalRequest(idempotency_key=f"glcredrev-{run_tag}", reason="Reverse credit"),
        society_id=soc_a,
    )
    je_cred_rev = await db.journal_entries.find_one({"society_id": soc_a, "source_module": "credit_reversal"})
    assert je_cred_rev is not None
    assert je_cred_rev["total_debit"].to_decimal() == Decimal("250.00")

    # Cleanup
    for col in (
        "chart_of_accounts", "accounting_periods", "society_accounting_configs",
        "society_accounting_mappings", "bank_accounts", "journal_entries",
        "accounting_transactions", "interest_ledger", "payments", "payment_allocations",
        "receipts", "credit_transactions", "member_ledger_entries", "audit_logs",
    ):
        for d in await db[col].find({"society_id": {"$in": [soc_a, soc_dis]}}).to_list(length=500):
            tracked.setdefault(col, []).append(d["_id"])


async def test_integration_gl_failure_rolls_back_operational_bill_and_payment(mongo_test_db, monkeypatch):
    db, _, run_tag, tracked = mongo_test_db
    soc_a = ObjectId()
    flat_a = ObjectId()
    now = datetime.now(timezone.utc)
    syn_year = 2050 + (int(run_tag[-4:], 16) % 45)
    fy_label = f"{syn_year}-{syn_year + 1}"

    tracked.setdefault("societies", []).append(soc_a)
    tracked["flats"].append(flat_a)
    tracked["counters"].extend([
        f"{soc_a}:bill_{syn_year}_05",
        f"{soc_a}:receipt_{syn_year}",
        f"{soc_a}:voucher_Billing_{fy_label}",
        f"{soc_a}:voucher_Receipt_{fy_label}",
    ])

    await db.societies.insert_one({"_id": soc_a, "code": f"GLRB-{run_tag}", "name": "GL Rollback Soc", "financial_year_start": "04-01", "status": "Active", "created_at": now, "updated_at": now})
    await db.flats.insert_one({"_id": flat_a, "society_id": soc_a, "flat_number": f"GLRB-{run_tag}", "status": "occupied", "created_at": now})
    await _setup_ready_society_on_mongo(db, soc_a, syn_year, run_tag)

    # Simulate GL failure inside post_journal_entry during generate_bill -> entire bill + ledger + counter must roll back
    async def _fail_audit(*args, **kwargs):
        raise RuntimeError("simulated gl failure")

    monkeypatch.setattr(journal_posting_service, "write_audit_log", _fail_audit)
    with pytest.raises(RuntimeError, match="simulated gl failure"):
        await generate_bill(
            db,
            BillGenerateRequest(
                flat_id=str(flat_a),
                period_year=syn_year,
                period_month=5,
                bill_date=date(syn_year, 5, 1),
                previous_outstanding_principal=Decimal("0.00"),
                line_items=[ChargeLineItem(code="maintenance", description="Rollback Maint", amount=Decimal("900.00"))],
            ),
            society_id=soc_a,
        )
    assert await db.bills.count_documents({"society_id": soc_a}) == 0
    assert await db.member_ledger_entries.count_documents({"society_id": soc_a}) == 0
    assert await db.journal_entries.count_documents({"society_id": soc_a}) == 0

    # Restore, create bill, then fail GL during record_payment -> payment + receipt + allocation + ledger must roll back
    monkeypatch.undo()
    bill = await generate_bill(
        db,
        BillGenerateRequest(
            flat_id=str(flat_a),
            period_year=syn_year,
            period_month=5,
            bill_date=date(syn_year, 5, 1),
            previous_outstanding_principal=Decimal("0.00"),
            line_items=[ChargeLineItem(code="maintenance", description="Valid Maint", amount=Decimal("900.00"))],
        ),
        society_id=soc_a,
    )
    tracked["bills"].append(bill["_id"])

    monkeypatch.setattr(journal_posting_service, "write_audit_log", _fail_audit)
    with pytest.raises(RuntimeError, match="simulated gl failure"):
        await record_payment(
            db,
            PaymentCreateRequest(
                idempotency_key=f"glrbpay-{run_tag}",
                flat_id=str(flat_a),
                bill_id=str(bill["_id"]),
                effective_payment_date=date(syn_year, 5, 5),
                amount=Decimal("300.00"),
                payment_mode="NEFT",
                manual_allocation=ManualAllocationInput(current_charges_amount=Decimal("300.00")),
            ),
            society_id=soc_a,
        )
    monkeypatch.undo()
    assert await db.payments.count_documents({"society_id": soc_a}) == 0
    assert await db.receipts.count_documents({"society_id": soc_a}) == 0
    assert await db.journal_entries.count_documents({"society_id": soc_a}) == 1
    b_after = await db.bills.find_one({"_id": bill["_id"]})
    assert b_after["balance_due"].to_decimal() == Decimal("900.00")

    for col in (
        "chart_of_accounts", "accounting_periods", "society_accounting_configs",
        "society_accounting_mappings", "bank_accounts", "journal_entries",
        "accounting_transactions", "member_ledger_entries", "audit_logs",
    ):
        for d in await db[col].find({"society_id": soc_a}).to_list(length=500):
            tracked.setdefault(col, []).append(d["_id"])


async def test_integration_phase44b21_payment_reversal_integrity_and_edge_cases(mongo_test_db):
    db, _, run_tag, tracked = mongo_test_db
    soc_a = ObjectId()
    soc_dis = ObjectId()
    flat_a = ObjectId()
    flat_dis = ObjectId()
    now = datetime.now(timezone.utc)
    syn_year = 2050 + (int(run_tag[-4:], 16) % 45)
    fy_label = f"{syn_year}-{syn_year + 1}"

    tracked.setdefault("societies", []).extend([soc_a, soc_dis])
    tracked["flats"].extend([flat_a, flat_dis])
    tracked["counters"].extend([
        f"{soc_a}:bill_{syn_year}_03",
        f"{soc_a}:bill_{syn_year}_06",
        f"{soc_dis}:bill_{syn_year}_06",
        f"{soc_a}:receipt_2026",
        f"{soc_dis}:receipt_2027",
        f"{soc_a}:voucher_Billing_2026-2027",
        f"{soc_a}:voucher_Receipt_2026-2027",
        f"{soc_a}:voucher_Reversal_2026-2027",
        f"{soc_a}:voucher_Billing_{fy_label}",
        f"{soc_a}:voucher_Receipt_{fy_label}",
        f"{soc_dis}:voucher_Billing_2026-2027",
        f"{soc_dis}:voucher_Receipt_2026-2027",
    ])

    await db.societies.insert_many([
        {"_id": soc_a, "code": f"R21A-{run_tag}", "name": "Rev21 Soc A", "financial_year_start": "04-01", "status": "Active", "created_at": now, "updated_at": now},
        {"_id": soc_dis, "code": f"R21D-{run_tag}", "name": "Rev21 Soc Dis", "financial_year_start": "04-01", "status": "Active", "created_at": now, "updated_at": now},
    ])
    await db.flats.insert_many([
        {"_id": flat_a, "society_id": soc_a, "flat_number": f"R21A-{run_tag}", "status": "occupied", "created_at": now},
        {"_id": flat_dis, "society_id": soc_dis, "flat_number": f"R21D-{run_tag}", "status": "occupied", "created_at": now},
    ])

    ctrls_a, inc_m_a, _ = await _setup_ready_society_on_mongo(db, soc_a, syn_year, run_tag)

    # 1. Pre-go-live payment reversed after go-live -> no GL reversal journal created
    pre_bill = await generate_bill(
        db,
        BillGenerateRequest(
            flat_id=str(flat_a),
            period_year=syn_year,
            period_month=3,
            bill_date=date(2026, 3, 10),
            previous_outstanding_principal=Decimal("0.00"),
            line_items=[ChargeLineItem(code="maintenance", description="Pre Go-Live", amount=Decimal("1000.00"))],
        ),
        society_id=soc_a,
    )
    tracked["bills"].append(pre_bill["_id"])
    pre_pay = await record_payment(
        db,
        PaymentCreateRequest(
            idempotency_key=f"prepay-{run_tag}",
            flat_id=str(flat_a),
            bill_id=str(pre_bill["_id"]),
            effective_payment_date=date(2026, 3, 20),
            amount=Decimal("400.00"),
            payment_mode="NEFT",
            manual_allocation=ManualAllocationInput(current_charges_amount=Decimal("400.00")),
        ),
        society_id=soc_a,
    )
    assert await db.journal_entries.count_documents({"society_id": soc_a}) == 0
    await reverse_payment(
        db,
        str(pre_pay["_id"]),
        PaymentReversalRequest(idempotency_key=f"prerev-{run_tag}", reason="Pre-go-live bounce"),
        society_id=soc_a,
    )
    assert await db.journal_entries.count_documents({"society_id": soc_a}) == 0

    # 2. Payment recorded while accounting disabled, then reversed after accounting enabled -> no GL reversal
    dis_bill = await generate_bill(
        db,
        BillGenerateRequest(
            flat_id=str(flat_dis),
            period_year=syn_year,
            period_month=6,
            bill_date=date(2026, 6, 1),
            previous_outstanding_principal=Decimal("0.00"),
            line_items=[ChargeLineItem(code="maintenance", description="Dis Bill", amount=Decimal("1200.00"))],
        ),
        society_id=soc_dis,
    )
    tracked["bills"].append(dis_bill["_id"])
    dis_pay = await record_payment(
        db,
        PaymentCreateRequest(
            idempotency_key=f"dispay-{run_tag}",
            flat_id=str(flat_dis),
            bill_id=str(dis_bill["_id"]),
            effective_payment_date=date(2027, 6, 5),
            amount=Decimal("500.00"),
            payment_mode="NEFT",
            manual_allocation=ManualAllocationInput(current_charges_amount=Decimal("500.00")),
        ),
        society_id=soc_dis,
    )
    await _setup_ready_society_on_mongo(db, soc_dis, syn_year, f"en-{run_tag}")
    await reverse_payment(
        db,
        str(dis_pay["_id"]),
        PaymentReversalRequest(idempotency_key=f"disrev-{run_tag}", reason="Disabled-era bounce"),
        society_id=soc_dis,
    )
    assert await db.journal_entries.count_documents({"society_id": soc_dis}) == 0

    # 3-8. Post-go-live bill (exact COA + Decimal128), overpayment rejection, partial payment + retry, exact reversal
    bill_8k = await generate_bill(
        db,
        BillGenerateRequest(
            flat_id=str(flat_a),
            period_year=syn_year,
            period_month=6,
            bill_date=date(2026, 6, 1),
            previous_outstanding_principal=Decimal("3000.00"),
            line_items=[ChargeLineItem(code="maintenance", description="Jun Maint", amount=Decimal("5000.00"))],
        ),
        society_id=soc_a,
    )
    tracked["bills"].append(bill_8k["_id"])
    je_b = await db.journal_entries.find_one({"society_id": soc_a, "source_module": "billing", "source_id": bill_8k["_id"]})
    b_txs = await db.accounting_transactions.find({"journal_entry_id": je_b["_id"]}).sort("line_index", 1).to_list(length=10)
    assert str(b_txs[0]["account_id"]) == ctrls_a["member_receivables_control"]["id"]
    assert isinstance(b_txs[0]["debit"], Decimal128) and b_txs[0]["debit"].to_decimal() == Decimal("5000.00")
    assert str(b_txs[1]["account_id"]) == inc_m_a["id"]
    assert isinstance(b_txs[1]["credit"], Decimal128) and b_txs[1]["credit"].to_decimal() == Decimal("5000.00")

    # Overpayment rejection: 10,000 against 8,000 outstanding
    with pytest.raises(ValueError, match="Sum of allocations|exceeds"):
        await record_payment(
            db,
            PaymentCreateRequest(
                idempotency_key=f"overpay-{run_tag}",
                flat_id=str(flat_a),
                bill_id=str(bill_8k["_id"]),
                effective_payment_date=date(2027, 6, 5),
                amount=Decimal("10000.00"),
                payment_mode="NEFT",
                manual_allocation=ManualAllocationInput(
                    principal_amount=Decimal("3000.00"),
                    current_charges_amount=Decimal("7000.00"),
                ),
            ),
            society_id=soc_a,
        )
    assert await db.payments.count_documents({"society_id": soc_a, "bill_id": bill_8k["_id"]}) == 0

    # Partial payment (2,500) + idempotent retry -> exact account IDs, Decimal128, no duplicate GL journal
    pay_req = PaymentCreateRequest(
        idempotency_key=f"partpay-{run_tag}",
        flat_id=str(flat_a),
        bill_id=str(bill_8k["_id"]),
        effective_payment_date=date(2026, 6, 6),
        amount=Decimal("2500.00"),
        payment_mode="NEFT",
        manual_allocation=ManualAllocationInput(principal_amount=Decimal("1500.00"), current_charges_amount=Decimal("1000.00")),
    )
    p1 = await record_payment(db, pay_req, society_id=soc_a)
    p2 = await record_payment(db, pay_req, society_id=soc_a)
    assert p1["_id"] == p2["_id"]
    assert await db.journal_entries.count_documents({"society_id": soc_a, "source_module": "payment", "source_id": p1["_id"]}) == 1

    je_p = await db.journal_entries.find_one({"society_id": soc_a, "source_module": "payment", "source_id": p1["_id"]})
    p_txs = await db.accounting_transactions.find({"journal_entry_id": je_p["_id"]}).sort("line_index", 1).to_list(length=10)
    assert str(p_txs[0]["account_id"]) == ctrls_a["bank"]["id"]
    assert isinstance(p_txs[0]["debit"], Decimal128) and p_txs[0]["debit"].to_decimal() == Decimal("2500.00")
    assert str(p_txs[1]["account_id"]) == ctrls_a["member_receivables_control"]["id"]
    assert isinstance(p_txs[1]["credit"], Decimal128) and p_txs[1]["credit"].to_decimal() == Decimal("2500.00")

    # Change society bank mapping AFTER payment -> reversal must still reverse the ORIGINAL bank account ID!
    alt_bank = await create_account(
        db, soc_a,
        AccountCreateRequest(code="AST-BNK2", name="Alt Bank", account_group="Asset", account_type="Bank", normal_balance="Debit"),
    )
    await update_accounting_mappings(
        db, soc_a,
        AccountingMappingBulkUpdateRequest(mappings=[AccountingMappingItemInput(event_key="bank", coa_account_id=alt_bank["id"])]),
    )

    await reverse_payment(
        db,
        str(p1["_id"]),
        PaymentReversalRequest(idempotency_key=f"revp1-{run_tag}", reason="Exact line reversal"),
        society_id=soc_a,
    )
    je_rev = await db.journal_entries.find_one({"society_id": soc_a, "source_module": "journal_reversal", "source_id": je_p["_id"]})
    assert je_rev is not None
    rev_txs = await db.accounting_transactions.find({"journal_entry_id": je_rev["_id"]}).sort("line_index", 1).to_list(length=10)
    assert str(rev_txs[0]["account_id"]) == ctrls_a["bank"]["id"]
    assert rev_txs[0]["credit"].to_decimal() == Decimal("2500.00")
    assert str(rev_txs[1]["account_id"]) == ctrls_a["member_receivables_control"]["id"]
    assert rev_txs[1]["debit"].to_decimal() == Decimal("2500.00")

    # Duplicate payment reversal -> rejected, still only 1 reversal journal
    with pytest.raises(ValueError, match="already been reversed"):
        await reverse_payment(
            db,
            str(p1["_id"]),
            PaymentReversalRequest(idempotency_key=f"revp1-dup-{run_tag}", reason="Duplicate rev"),
            society_id=soc_a,
        )
    assert await db.journal_entries.count_documents({"society_id": soc_a, "source_module": "journal_reversal", "source_id": je_p["_id"]}) == 1

    # Cross-society payment reversal attempt -> rejected, cannot mutate soc_dis payment/bill
    with pytest.raises(ValueError, match="Original payment not found"):
        await reverse_payment(
            db,
            str(dis_pay["_id"]),
            PaymentReversalRequest(idempotency_key=f"crossrev-{run_tag}", reason="Cross society attempt"),
            society_id=soc_a,
        )

    # Reversal transaction rollback leaves both original journal and reversal state unchanged
    from app.schemas.journal import JournalLineInput
    from app.services.journal_posting_service import post_journal_entry, reverse_journal_entry
    exp_acc = await create_account(
        db, soc_a,
        AccountCreateRequest(code="EXP-RB", name="Rollback Exp", account_group="Expense", account_type="Operating Expense", normal_balance="Debit"),
    )
    ap_doc = await db.chart_of_accounts.find_one({"society_id": soc_a, "code": "LIAB-AP"})
    je_rb = await post_journal_entry(
        db,
        society_id=soc_a,
        voucher_type="Journal",
        journal_date=date(2026, 6, 10),
        narration="Before reversal rollback",
        idempotency_key=f"jerb-{run_tag}",
        lines=[
            JournalLineInput(coa_account_id=exp_acc["id"], debit=Decimal("150.00")),
            JournalLineInput(coa_account_id=str(ap_doc["_id"]), credit=Decimal("150.00")),
        ],
    )
    orig_write_audit = journal_posting_service.write_audit_log

    async def _fail_on_reversal(*args, **kwargs):
        if kwargs.get("action") == "accounting.journal.reversed":
            raise RuntimeError("simulated reversal rollback")
        return await orig_write_audit(*args, **kwargs)

    journal_posting_service.write_audit_log = _fail_on_reversal
    try:
        with pytest.raises(RuntimeError, match="simulated reversal rollback"):
            await reverse_journal_entry(
                db, soc_a, je_rb["id"], idempotency_key=f"jerbrev-{run_tag}", reason="Rollback test"
            )
    finally:
        journal_posting_service.write_audit_log = orig_write_audit

    je_rb_after = await db.journal_entries.find_one({"_id": ObjectId(je_rb["id"])})
    assert je_rb_after["status"] == "Posted"
    assert je_rb_after["reversed_by_journal_id"] is None
    assert await db.journal_entries.count_documents({"society_id": soc_a, "source_module": "journal_reversal", "source_id": ObjectId(je_rb["id"])}) == 0

    for col in (
        "chart_of_accounts", "accounting_periods", "society_accounting_configs",
        "society_accounting_mappings", "bank_accounts", "journal_entries",
        "accounting_transactions", "payments", "payment_allocations",
        "receipts", "member_ledger_entries", "audit_logs",
    ):
        for d in await db[col].find({"society_id": {"$in": [soc_a, soc_dis]}}).to_list(length=500):
            tracked.setdefault(col, []).append(d["_id"])
