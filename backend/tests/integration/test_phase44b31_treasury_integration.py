import asyncio
from datetime import date, datetime, timezone
from decimal import Decimal
from bson import ObjectId
import pytest

from app.schemas.accounting import (
    AccountCreateRequest,
    AccountingMappingBulkUpdateRequest,
    AccountingMappingItemInput,
    AccountingPeriodCreateRequest,
    BankAccountCreateRequest,
    SocietyAccountingConfigUpdateRequest,
)
from app.schemas.treasury import IncomeExpenseCreateRequest, VendorInvoiceCreateRequest
from app.services import treasury_service
from app.services.accounting_foundation_service import (
    create_account,
    create_bank_account,
    create_period,
    seed_system_control_accounts,
    update_accounting_config,
    update_accounting_mappings,
)
from app.services.society_structure_service import DuplicateResourceError
from app.services.treasury_service import (
    create_income_expense,
    create_vendor_invoice,
    post_income_expense,
    post_vendor_invoice,
    reject_vendor_invoice,
    reverse_income_expense,
    reverse_vendor_invoice,
)


async def _setup_treasury_mongo(db, soc_id: ObjectId, run_tag: str):
    ctrls = {c["control_role"]: c for c in await seed_system_control_accounts(db, soc_id)}
    inc_m = await create_account(db, soc_id, AccountCreateRequest(code="INC-M", name="Maint", account_group="Income", account_type="Operating Income", normal_balance="Credit"))
    inc_i = await create_account(db, soc_id, AccountCreateRequest(code="INC-I", name="Int", account_group="Income", account_type="Operating Income", normal_balance="Credit"))
    ap = await create_account(db, soc_id, AccountCreateRequest(code="LIAB-AP", name="AP", account_group="Liability", account_type="Current Liability", normal_balance="Credit"))
    exp = await create_account(db, soc_id, AccountCreateRequest(code="EXP-G", name="Gen Exp", account_group="Expense", account_type="Operating Expense", normal_balance="Debit"))
    await create_period(db, soc_id, AccountingPeriodCreateRequest(financial_year="2026-2027", start_date=date(2026, 4, 1), end_date=date(2027, 3, 31)))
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
            account_display_name=f"Bank-{run_tag}",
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
    vendor_oid = ObjectId()
    await db.vendors.insert_one({
        "_id": vendor_oid,
        "society_id": soc_id,
        "name": f"Vendor-{run_tag}",
        "service_category": "Maintenance",
        "status": "Active",
    })
    return exp, str(vendor_oid), vendor_oid


async def test_integration_treasury_atomicity_concurrency_and_reversal_idempotency(mongo_test_db, monkeypatch):
    db, _, run_tag, tracked = mongo_test_db
    soc_a = ObjectId()
    now = datetime.now(timezone.utc)
    tracked.setdefault("societies", []).append(soc_a)
    tracked["counters"].extend([
        f"{soc_a}:voucher_Billing_2026-2027",
        f"{soc_a}:voucher_Payment_2026-2027",
        f"{soc_a}:voucher_Reversal_2026-2027",
    ])
    await db.societies.insert_one({
        "_id": soc_a,
        "code": f"TR31-{run_tag}",
        "name": "Treasury 3.1 Soc",
        "financial_year_start": "04-01",
        "status": "Active",
        "created_at": now,
        "updated_at": now,
    })

    exp, vendor_id, vendor_oid = await _setup_treasury_mongo(db, soc_a, run_tag)
    tracked.setdefault("vendors", []).append(vendor_oid)

    # 3 & 4. Audit failure rolls back vendor invoice & income/expense creation
    async def _fail_audit(*args, **kwargs):
        raise RuntimeError("simulated audit failure")

    monkeypatch.setattr(treasury_service, "write_audit_log", _fail_audit)
    with pytest.raises(RuntimeError, match="simulated audit failure"):
        await create_vendor_invoice(
            db, soc_a,
            VendorInvoiceCreateRequest(
                idempotency_key=f"vi-rb-{run_tag}",
                vendor_id=vendor_id,
                invoice_no=f"INV-RB-{run_tag}",
                invoice_date=date(2026, 4, 10),
                expense_account_id=exp["id"],
                base_amount=Decimal("1000.00"),
                description="Rollback VI",
            ),
        )
    assert await db.vendor_invoices.count_documents({"society_id": soc_a}) == 0

    with pytest.raises(RuntimeError, match="simulated audit failure"):
        await create_income_expense(
            db, soc_a,
            IncomeExpenseCreateRequest(
                idempotency_key=f"ie-rb-{run_tag}",
                entry_type="Expense",
                entry_date=date(2026, 4, 10),
                coa_account_id=exp["id"],
                payment_mode="NEFT",
                amount=Decimal("500.00"),
                narration="Rollback IE",
            ),
        )
    assert await db.income_expenses.count_documents({"society_id": soc_a}) == 0
    monkeypatch.undo()

    # 1 & 2. Idempotency: identical payload succeeds, different payload raises DuplicateResourceError
    vi_req = VendorInvoiceCreateRequest(
        idempotency_key=f"vi-ok-{run_tag}",
        vendor_id=vendor_id,
        invoice_no=f"INV-OK-{run_tag}",
        invoice_date=date(2026, 4, 10),
        expense_account_id=exp["id"],
        base_amount=Decimal("1000.00"),
        description="Approved VI",
    )
    vi1 = await create_vendor_invoice(db, soc_a, vi_req, actor="maker1")
    vi1_same = await create_vendor_invoice(db, soc_a, vi_req, actor="maker1")
    assert vi1["id"] == vi1_same["id"]

    with pytest.raises(DuplicateResourceError, match="different vendor invoice"):
        await create_vendor_invoice(
            db, soc_a,
            VendorInvoiceCreateRequest(
                idempotency_key=f"vi-ok-{run_tag}",
                vendor_id=vendor_id,
                invoice_no=f"INV-OK-{run_tag}",
                invoice_date=date(2026, 4, 10),
                expense_account_id=exp["id"],
                base_amount=Decimal("2000.00"),
                description="Different payload",
            ),
        )

    await post_vendor_invoice(db, soc_a, vi1["id"], actor="admin1")

    # 5. Rejection cannot overwrite an already Approved/Posted invoice
    with pytest.raises(ValueError, match="Only Draft or Pending_Approval"):
        await reject_vendor_invoice(db, soc_a, vi1["id"], "Too late", actor="admin1")

    # 6 & 7. Two concurrent vendor payments of 700.00 each against 1000.00 invoice -> only 1 succeeds, never over-settles
    p1 = await create_income_expense(
        db, soc_a,
        IncomeExpenseCreateRequest(
            idempotency_key=f"vp1-{run_tag}",
            entry_type="Expense",
            entry_date=date(2026, 4, 12),
            vendor_invoice_id=vi1["id"],
            payment_mode="NEFT",
            amount=Decimal("700.00"),
            narration="Pay 1",
        ),
        actor="maker1",
    )
    p2 = await create_income_expense(
        db, soc_a,
        IncomeExpenseCreateRequest(
            idempotency_key=f"vp2-{run_tag}",
            entry_type="Expense",
            entry_date=date(2026, 4, 12),
            vendor_invoice_id=vi1["id"],
            payment_mode="NEFT",
            amount=Decimal("700.00"),
            narration="Pay 2",
        ),
        actor="maker1",
    )
    res_p1, res_p2 = await asyncio.gather(
        post_income_expense(db, soc_a, p1["id"], actor="admin1"),
        post_income_expense(db, soc_a, p2["id"], actor="admin1"),
        return_exceptions=True,
    )
    ok_pays = [r for r in (res_p1, res_p2) if isinstance(r, dict)]
    err_pays = [r for r in (res_p1, res_p2) if isinstance(r, Exception)]
    assert len(ok_pays) == 1
    assert len(err_pays) == 1
    assert isinstance(err_pays[0], ValueError)

    vi_mid = await db.vendor_invoices.find_one({"_id": ObjectId(vi1["id"])})
    assert vi_mid["status"] == "Partially_Paid"
    assert vi_mid["paid_amount"].to_decimal() == Decimal("700.00")
    assert vi_mid["balance_due"].to_decimal() == Decimal("300.00")

    # Final settlement of remaining 300.00 -> Paid
    p3 = await create_income_expense(
        db, soc_a,
        IncomeExpenseCreateRequest(
            idempotency_key=f"vp3-{run_tag}",
            entry_type="Expense",
            entry_date=date(2026, 4, 13),
            vendor_invoice_id=vi1["id"],
            payment_mode="NEFT",
            amount=Decimal("300.00"),
            narration="Final Pay",
        ),
        actor="maker1",
    )
    await post_income_expense(db, soc_a, p3["id"], actor="admin1")
    vi_paid = await db.vendor_invoices.find_one({"_id": ObjectId(vi1["id"])})
    assert vi_paid["status"] == "Paid"
    assert vi_paid["balance_due"].to_decimal() == Decimal("0.00")

    # 8, 9, 10. Reversal audit failure rollback, reversal retry idempotency, and cross-record key rejection
    monkeypatch.setattr(treasury_service, "write_audit_log", _fail_audit)
    with pytest.raises(RuntimeError, match="simulated audit failure"):
        await reverse_income_expense(
            db, soc_a, p3["id"], idempotency_key=f"rp3-rb-{run_tag}", reason="Rollback rev"
        )
    monkeypatch.undo()
    p3_after_rb = await db.income_expenses.find_one({"_id": ObjectId(p3["id"])})
    assert p3_after_rb["status"] == "Posted"
    assert (await db.vendor_invoices.find_one({"_id": ObjectId(vi1["id"])}))["status"] == "Paid"

    # Successful reversal + idempotent retry
    rev_p3 = await reverse_income_expense(
        db, soc_a, p3["id"], idempotency_key=f"rp3-ok-{run_tag}", reason="Valid rev"
    )
    rev_p3_retry = await reverse_income_expense(
        db, soc_a, p3["id"], idempotency_key=f"rp3-ok-{run_tag}", reason="Valid rev"
    )
    assert rev_p3_retry["reversal_journal_entry_id"] == rev_p3["reversal_journal_entry_id"]
    assert (await db.vendor_invoices.find_one({"_id": ObjectId(vi1["id"])}))["balance_due"].to_decimal() == Decimal("300.00")

    # Reusing reversal key for another source record is rejected
    with pytest.raises(DuplicateResourceError):
        await reverse_income_expense(
            db, soc_a, ok_pays[0]["id"], idempotency_key=f"rp3-ok-{run_tag}", reason="Reuse key"
        )

    for col in (
        "chart_of_accounts", "accounting_periods", "society_accounting_configs",
        "society_accounting_mappings", "bank_accounts", "vendor_invoices",
        "income_expenses", "journal_entries", "accounting_transactions", "audit_logs",
    ):
        for d in await db[col].find({"society_id": soc_a}).to_list(length=500):
            tracked.setdefault(col, []).append(d["_id"])


@pytest.mark.asyncio
async def test_integration_treasury_concurrent_create_reject_rollback_concurrent_rev_and_closed_period(
    mongo_test_db, monkeypatch
):
    db, _, run_tag, tracked = mongo_test_db
    soc_a = ObjectId()
    tracked.setdefault("societies", []).append(soc_a)
    tracked["counters"].extend([
        f"{soc_a}:voucher_Billing_2026-2027",
        f"{soc_a}:voucher_Payment_2026-2027",
        f"{soc_a}:voucher_Reversal_2026-2027",
    ])
    await db.societies.insert_one({
        "_id": soc_a,
        "code": f"TR32-{run_tag}",
        "name": "Treasury 3.2 Soc",
        "is_active": True,
        "created_at": datetime.now(timezone.utc),
    })
    exp, vendor_a, vendor_oid = await _setup_treasury_mongo(db, soc_a, f"2-{run_tag}")
    tracked.setdefault("vendors", []).append(vendor_oid)

    async def _fail_audit(*args, **kwargs):
        raise RuntimeError("simulated audit failure")

    # A. Concurrent duplicate create requests (#3)
    req_dup = VendorInvoiceCreateRequest(
        idempotency_key=f"vi-conc-create-{run_tag}",
        vendor_id=vendor_a,
        invoice_no=f"INV-CC-{run_tag}",
        invoice_date=date(2026, 4, 15),
        expense_account_id=exp["id"],
        base_amount=Decimal("600.00"),
        description="Concurrent create test",
    )
    c_res = await asyncio.gather(
        create_vendor_invoice(db, soc_a, req_dup, actor="maker1"),
        create_vendor_invoice(db, soc_a, req_dup, actor="maker1"),
    )
    assert c_res[0]["id"] == c_res[1]["id"]
    assert await db.vendor_invoices.count_documents({"society_id": soc_a, "idempotency_key": req_dup.idempotency_key}) == 1
    assert await db.audit_logs.count_documents({"society_id": soc_a, "entity_id": ObjectId(c_res[0]["id"])}) == 1

    # B. Rejection audit failure rolls back status change (#6)
    monkeypatch.setattr(treasury_service, "write_audit_log", _fail_audit)
    with pytest.raises(RuntimeError, match="simulated audit failure"):
        await reject_vendor_invoice(db, soc_a, c_res[0]["id"], reason="Audit fail test", actor="admin1")
    monkeypatch.undo()
    after_rej_rb = await db.vendor_invoices.find_one({"_id": ObjectId(c_res[0]["id"])})
    assert after_rej_rb["status"] == "Draft"

    # C. Post invoice, pay 200.00, then concurrently reverse the payment (#11)
    await post_vendor_invoice(db, soc_a, c_res[0]["id"], actor="admin1")
    pay = await create_income_expense(
        db, soc_a,
        IncomeExpenseCreateRequest(
            idempotency_key=f"vp-conc-rev-{run_tag}",
            entry_type="Expense",
            entry_date=date(2026, 4, 16),
            vendor_invoice_id=c_res[0]["id"],
            payment_mode="NEFT",
            amount=Decimal("200.00"),
            narration="Partial pay for concurrent rev",
        ),
        actor="maker1",
    )
    await post_income_expense(db, soc_a, pay["id"], actor="admin1")
    assert (await db.vendor_invoices.find_one({"_id": ObjectId(c_res[0]["id"])}))["balance_due"].to_decimal() == Decimal("400.00")

    rev_res = await asyncio.gather(
        reverse_income_expense(db, soc_a, pay["id"], idempotency_key=f"rev-cc-{run_tag}", reason="Conc rev"),
        reverse_income_expense(db, soc_a, pay["id"], idempotency_key=f"rev-cc-{run_tag}", reason="Conc rev"),
    )
    assert rev_res[0]["status"] == "Reversed"
    assert rev_res[1]["status"] == "Reversed"
    assert rev_res[0]["reversal_journal_entry_id"] == rev_res[1]["reversal_journal_entry_id"]
    vi_after_conc_rev = await db.vendor_invoices.find_one({"_id": ObjectId(c_res[0]["id"])})
    assert vi_after_conc_rev["balance_due"].to_decimal() == Decimal("600.00")
    assert vi_after_conc_rev["paid_amount"].to_decimal() == Decimal("0.00")

    # D. Closed-period posting is rejected (#13)
    vi_closed = await create_vendor_invoice(
        db, soc_a,
        VendorInvoiceCreateRequest(
            idempotency_key=f"vi-closed-{run_tag}",
            vendor_id=vendor_a,
            invoice_no=f"INV-CL-{run_tag}",
            invoice_date=date(2026, 4, 20),
            expense_account_id=exp["id"],
            base_amount=Decimal("300.00"),
            description="Closed period test",
        ),
        actor="maker1",
    )
    await db.accounting_periods.update_many(
        {"society_id": soc_a},
        {"$set": {"status": "Closed"}},
    )
    with pytest.raises(ValueError, match="Closed|Open accounting_period"):
        await post_vendor_invoice(db, soc_a, vi_closed["id"], actor="admin1")
    vi_closed_doc = await db.vendor_invoices.find_one({"_id": ObjectId(vi_closed["id"])})
    assert vi_closed_doc["status"] == "Draft"
    assert vi_closed_doc["journal_entry_id"] is None

    for col in (
        "chart_of_accounts", "accounting_periods", "society_accounting_configs",
        "society_accounting_mappings", "bank_accounts", "vendor_invoices",
        "income_expenses", "journal_entries", "accounting_transactions", "audit_logs",
    ):
        for d in await db[col].find({"society_id": soc_a}).to_list(length=500):
            tracked.setdefault(col, []).append(d["_id"])
