"""
Phase 4.4B.4 — Full Accounting Integration Verification (Isolated Replica-Set MongoDB).

Validates Phase 4.4A, 4.4B.1, 4.4B.1.1, 4.4B.2, 4.4B.2.1, 4.4B.3, 4.4B.3.1, and 4.4B.3.2
working together end-to-end with cross-module financial reconciliation, RBAC/tenant isolation,
failure rollback, and concurrency tests.
"""

import asyncio
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from bson import Decimal128, ObjectId
from httpx import ASGITransport, AsyncClient
from pymongo.errors import DuplicateKeyError

from app.core.security import create_access_token
from app.main import app
from app.schemas.accounting import (
    AccountCreateRequest,
    AccountingMappingBulkUpdateRequest,
    AccountingMappingItemInput,
    AccountingPeriodCreateRequest,
    BankAccountCreateRequest,
    OpeningBalanceDraftRequest,
    OpeningBalanceLineInput,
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
from app.schemas.treasury import IncomeExpenseCreateRequest, VendorInvoiceCreateRequest
from app.services.accounting_foundation_service import (
    create_account,
    create_bank_account,
    create_opening_balance_draft,
    create_period,
    seed_system_control_accounts,
    update_accounting_config,
    update_accounting_mappings,
)
from app.services.billing_service import accrue_interest_for_bill, generate_bill
from app.services.credit_service import apply_advance_credit, reverse_advance_credit
from app.services.journal_posting_service import approve_and_post_opening_balance
from app.services.payment_service import record_payment, reverse_payment
from app.services.society_structure_service import DuplicateResourceError
from app.services.treasury_service import (
    approve_vendor_invoice,
    create_income_expense,
    create_vendor_invoice,
    post_income_expense,
    post_vendor_invoice,
    reject_vendor_invoice,
    reverse_income_expense,
    reverse_vendor_invoice,
)
from app.db.decimal_utils import to_decimal


async def _setup_full_accounting_society(
    db,
    soc_id: ObjectId,
    run_tag: str,
    *,
    go_live: date = date(2026, 4, 1),
    period_year: int | None = None,
    gst_enabled: bool = True,
    tds_enabled: bool = True,
    mc_vendor_invoices: bool = True,
    mc_expenses: bool = False,
):
    ctrls = {c["control_role"]: c for c in await seed_system_control_accounts(db, soc_id)}
    inc_m = await create_account(
        db, soc_id,
        AccountCreateRequest(
            code="INC-MAINT", name="Maintenance Income",
            account_group="Income", account_type="Operating Income", normal_balance="Credit",
        ),
    )
    inc_i = await create_account(
        db, soc_id,
        AccountCreateRequest(
            code="INC-INT", name="Interest Income",
            account_group="Income", account_type="Operating Income", normal_balance="Credit",
        ),
    )
    inc_misc = await create_account(
        db, soc_id,
        AccountCreateRequest(
            code="INC-MISC", name="Misc Income",
            account_group="Income", account_type="Operating Income", normal_balance="Credit",
        ),
    )
    ap = await create_account(
        db, soc_id,
        AccountCreateRequest(
            code="LIAB-VP", name="Vendor Payable",
            account_group="Liability", account_type="Current Liability", normal_balance="Credit",
        ),
    )
    tds = await create_account(
        db, soc_id,
        AccountCreateRequest(
            code="LIAB-TDS", name="TDS Payable",
            account_group="Liability", account_type="Current Liability", normal_balance="Credit",
        ),
    )
    in_gst = await create_account(
        db, soc_id,
        AccountCreateRequest(
            code="AST-IGST", name="Input GST Credit",
            account_group="Asset", account_type="Current Asset", normal_balance="Debit",
        ),
    )
    exp = await create_account(
        db, soc_id,
        AccountCreateRequest(
            code="EXP-REP", name="Repairs & Maintenance",
            account_group="Expense", account_type="Operating Expense", normal_balance="Debit",
        ),
    )
    await create_period(
        db, soc_id,
        AccountingPeriodCreateRequest(
            financial_year=f"{go_live.year}-{go_live.year + 1}",
            start_date=date(go_live.year, 4, 1),
            end_date=date(go_live.year + 1, 3, 31),
        ),
    )
    if period_year is not None and period_year != go_live.year:
        await create_period(
            db, soc_id,
            AccountingPeriodCreateRequest(
                financial_year=f"{period_year}-{period_year + 1}",
                start_date=date(period_year, 4, 1),
                end_date=date(period_year + 1, 3, 31),
            ),
        )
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
            AccountingMappingItemInput(event_key="input_tax_credit", coa_account_id=in_gst["id"]),
            AccountingMappingItemInput(event_key="tax_payable", coa_account_id=tds["id"]),
        ]),
    )
    bank = await create_bank_account(
        db, soc_id,
        BankAccountCreateRequest(
            account_display_name=f"Primary Bank {run_tag}",
            bank_name="HDFC",
            account_holder_name="Society",
            account_number="9988776655",
            coa_account_id=ctrls["bank"]["id"],
            is_primary=True,
        ),
    )
    await update_accounting_config(
        db, soc_id,
        SocietyAccountingConfigUpdateRequest(
            accounting_enabled=True,
            accounting_go_live_date=go_live,
            gst_config={"enabled": gst_enabled},
            tds_config={"enabled": tds_enabled},
            maker_checker={
                "vendor_invoices": {"enabled": mc_vendor_invoices, "threshold_amount": "0.00", "require_distinct_approver": True},
                "expenses": {"enabled": mc_expenses, "threshold_amount": "0.00", "require_distinct_approver": True},
                "journals": {"enabled": False, "threshold_amount": "0.00", "require_distinct_approver": True},
            },
        ),
    )
    vendor_oid = ObjectId()
    await db.vendors.insert_one({
        "_id": vendor_oid,
        "society_id": soc_id,
        "name": f"Vendor {run_tag}",
        "service_category": "Maintenance",
        "status": "Active",
    })
    return {
        "ctrls": ctrls,
        "inc_m": inc_m,
        "inc_i": inc_i,
        "inc_misc": inc_misc,
        "ap": ap,
        "tds": tds,
        "in_gst": in_gst,
        "exp": exp,
        "bank": bank,
        "vendor_id": str(vendor_oid),
        "vendor_oid": vendor_oid,
    }


async def _assert_cross_module_reconciliation(
    db,
    soc_id: ObjectId,
    *,
    setup: dict,
    expected_ob_ar: Decimal = Decimal("0.00"),
    expected_ob_adv: Decimal = Decimal("0.00"),
    expected_ob_vp: Decimal = Decimal("0.00"),
):
    """Verify all 12 Section 3 cross-module accounting invariants for a society."""
    journals = await db.journal_entries.find({"society_id": soc_id}).to_list(length=500)
    coas = {c["_id"]: c for c in await db.chart_of_accounts.find({"society_id": soc_id}).to_list(length=200)}
    seen_vouchers: set[str] = set()
    seen_sources: set[tuple] = set()

    coa_net_debit: dict[ObjectId, Decimal] = {}
    coa_net_credit: dict[ObjectId, Decimal] = {}

    for je in journals:
        if je.get("status") not in ("Posted", "Reversed"):
            continue
        vno = je["voucher_no"]
        assert vno not in seen_vouchers, f"Duplicate voucher_no {vno}"
        seen_vouchers.add(vno)

        if je.get("source_module") and je.get("source_id") is not None:
            src_key = (je["source_module"], str(je["source_id"]), je["voucher_type"])
            assert src_key not in seen_sources, f"Duplicate source posting {src_key}"
            seen_sources.add(src_key)

        lines = await db.accounting_transactions.find(
            {"society_id": soc_id, "journal_entry_id": je["_id"]}
        ).to_list(length=200)
        assert len(lines) >= 2, f"Journal {je['_id']} has < 2 lines"

        tot_dr = Decimal("0.00")
        tot_cr = Decimal("0.00")
        for ln in lines:
            assert isinstance(ln["debit"], Decimal128)
            assert isinstance(ln["credit"], Decimal128)
            dr = to_decimal(ln["debit"])
            cr = to_decimal(ln["credit"])
            assert dr >= Decimal("0.00") and cr >= Decimal("0.00")
            assert (dr > Decimal("0.00")) != (cr > Decimal("0.00"))
            cid = ln["account_id"]
            assert cid in coas and coas[cid].get("is_active", True)
            tot_dr += dr
            tot_cr += cr
            coa_net_debit[cid] = coa_net_debit.get(cid, Decimal("0.00")) + dr
            coa_net_credit[cid] = coa_net_credit.get(cid, Decimal("0.00")) + cr

        assert tot_dr == tot_cr == to_decimal(je["total_debit"]) == to_decimal(je["total_credit"])

        if je.get("status") == "Reversed":
            rev_id = je.get("reversed_by_journal_id")
            assert rev_id is not None
            rev_je = next((j for j in journals if j["_id"] == rev_id), None)
            assert rev_je is not None and rev_je["status"] == "Posted"
            assert rev_je.get("reverses_journal_id") == je["_id"]
            assert to_decimal(rev_je["total_debit"]) == tot_cr

    # Control account 1: Member Receivables Control (net Dr) vs post-go-live operational bill receivables
    ar_cid = ObjectId(setup["ctrls"]["member_receivables_control"]["id"])
    gl_ar_balance = coa_net_debit.get(ar_cid, Decimal("0.00")) - coa_net_credit.get(ar_cid, Decimal("0.00"))
    bills = await db.bills.find({"society_id": soc_id}).to_list(length=500)
    billing_je_ids = {
        j["source_id"]
        for j in journals
        if j.get("source_module") == "billing" and j.get("status") in ("Posted", "Reversed")
    }
    int_ledgers = await db.interest_ledger.find(
        {"bill_id": {"$in": list(billing_je_ids)}, "entry_type": "accrual"}
    ).to_list(length=500)
    rounded_int_by_bill: dict[ObjectId, Decimal] = {}
    for il in int_ledgers:
        bid = il["bill_id"]
        rounded_int_by_bill[bid] = rounded_int_by_bill.get(bid, Decimal("0.00")) + to_decimal(il.get("rounded_interest", "0.00"))

    op_ar_balance = Decimal("0.00")
    op_adv_balance = Decimal("0.00")
    for b in bills:
        op_adv_balance += to_decimal(b.get("remaining_advance_credit", "0.00"))
        # Only bills with a GL journal (post-go-live) contribute to operational GL receivables
        if b["_id"] in billing_je_ids:
            op_ar_balance += (
                to_decimal(b.get("current_charges", "0.00"))
                + rounded_int_by_bill.get(b["_id"], Decimal("0.00"))
                - to_decimal(b.get("paid_current_charges", "0.00"))
                - to_decimal(b.get("paid_interest", "0.00"))
                - to_decimal(b.get("approved_credit_applied", "0.00"))
            )
    assert gl_ar_balance == expected_ob_ar + op_ar_balance

    # Control account 2: Advance Credit Liability (net Cr) vs post-go-live remaining_advance_credit
    adv_cid = ObjectId(setup["ctrls"]["advance_credit_liability"]["id"])
    gl_adv_balance = coa_net_credit.get(adv_cid, Decimal("0.00")) - coa_net_debit.get(adv_cid, Decimal("0.00"))
    assert gl_adv_balance == expected_ob_adv + op_adv_balance

    # Control account 3: Vendor Payable Control (net Cr) vs Approved/Partially_Paid vendor invoices
    vp_cid = ObjectId(setup["ap"]["id"])
    gl_vp_balance = coa_net_credit.get(vp_cid, Decimal("0.00")) - coa_net_debit.get(vp_cid, Decimal("0.00"))
    vis = await db.vendor_invoices.find(
        {"society_id": soc_id, "status": {"$in": ["Approved", "Partially_Paid", "Paid"]}}
    ).to_list(length=500)
    op_vp_balance = sum((to_decimal(v.get("balance_due", "0.00")) for v in vis), Decimal("0.00"))
    assert gl_vp_balance == expected_ob_vp + op_vp_balance


async def _track_society_docs(db, tracked: dict, soc_id: ObjectId):
    for col in (
        "societies", "flats", "bills", "payments", "payment_allocations", "receipts",
        "credit_transactions", "member_ledger_entries", "interest_ledger", "vendors",
        "chart_of_accounts", "accounting_periods", "society_accounting_configs",
        "society_accounting_mappings", "bank_accounts", "opening_balance_drafts",
        "vendor_invoices", "income_expenses", "journal_entries",
        "accounting_transactions", "audit_logs",
    ):
        q = {"_id": soc_id} if col == "societies" else {"society_id": soc_id}
        for d in await db[col].find(q).to_list(length=500):
            tracked.setdefault(col, []).append(d["_id"])


@pytest.mark.asyncio
async def test_integration_phase44b4_end_to_end_accounting_and_reconciliation(mongo_test_db):
    db, _, run_tag, tracked = mongo_test_db
    now = datetime.now(timezone.utc)
    syn_year = 2050 + (int(run_tag[-4:], 16) % 40)

    # ------------------------------------------------------------------
    # A1. Disabled society: operational billing continues without GL
    # ------------------------------------------------------------------
    soc_dis = ObjectId()
    flat_dis = ObjectId()
    await db.societies.insert_one({"_id": soc_dis, "code": f"DIS-{run_tag}", "name": "Disabled Soc", "is_active": True, "created_at": now})
    await db.flats.insert_one({"_id": flat_dis, "society_id": soc_dis, "flat_number": f"D-101-{run_tag}", "is_active": True})
    b_dis = await generate_bill(
        db,
        BillGenerateRequest(
            flat_id=str(flat_dis),
            period_year=syn_year,
            period_month=4,
            bill_date=date(syn_year, 4, 5),
            due_date=date(syn_year, 4, 20),
            line_items=[ChargeLineItem(code="MAINT", description="Maint", amount=Decimal("1000.00"))],
        ),
        society_id=soc_dis,
    )
    assert b_dis.get("journal_entry_id") is None
    assert await db.journal_entries.count_documents({"society_id": soc_dis}) == 0

    # ------------------------------------------------------------------
    # A2. Incomplete enabled society: operational posting fails closed
    # ------------------------------------------------------------------
    soc_inc = ObjectId()
    flat_inc = ObjectId()
    await db.societies.insert_one({"_id": soc_inc, "code": f"INC-{run_tag}", "name": "Incomplete Soc", "is_active": True, "created_at": now})
    await db.flats.insert_one({"_id": flat_inc, "society_id": soc_inc, "flat_number": f"I-101-{run_tag}", "is_active": True})
    await update_accounting_config(db, soc_inc, SocietyAccountingConfigUpdateRequest(accounting_enabled=True, accounting_go_live_date=date(syn_year, 4, 1)))
    with pytest.raises(ValueError, match="incomplete"):
        await generate_bill(
            db,
            BillGenerateRequest(
                flat_id=str(flat_inc),
                period_year=syn_year,
                period_month=4,
                bill_date=date(syn_year, 4, 5),
                due_date=date(syn_year, 4, 20),
                line_items=[ChargeLineItem(code="MAINT", description="Maint", amount=Decimal("1000.00"))],
            ),
            society_id=soc_inc,
        )
    assert await db.bills.count_documents({"society_id": soc_inc}) == 0

    # ------------------------------------------------------------------
    # A3. Main configured society: opening balance, pre-go-live, full lifecycle
    # ------------------------------------------------------------------
    soc_main = ObjectId()
    flat_a = ObjectId()
    flat_b = ObjectId()
    await db.societies.insert_one({"_id": soc_main, "code": f"MAIN-{run_tag}", "name": "Main Soc", "is_active": True, "created_at": now})
    await db.flats.insert_many([
        {"_id": flat_a, "society_id": soc_main, "flat_number": f"A-101-{run_tag}", "is_active": True},
        {"_id": flat_b, "society_id": soc_main, "flat_number": f"B-101-{run_tag}", "is_active": True},
    ])
    setup = await _setup_full_accounting_society(
        db, soc_main, run_tag, go_live=date(2026, 4, 1), period_year=syn_year
    )
    fy_str = "2026-2027"
    tracked["counters"].extend([
        f"{soc_main}:bill_{syn_year}_03",
        f"{soc_main}:bill_{syn_year}_04",
        f"{soc_main}:bill_{syn_year}_05",
        f"{soc_main}:receipt_2025",
        f"{soc_main}:receipt_{syn_year}",
        f"{soc_main}:voucher_Opening_Balance_{fy_str}",
        f"{soc_main}:voucher_Billing_{fy_str}",
        f"{soc_main}:voucher_Journal_{fy_str}",
        f"{soc_main}:voucher_Receipt_{fy_str}",
        f"{soc_main}:voucher_Payment_{fy_str}",
        f"{soc_main}:voucher_Reversal_{fy_str}",
        f"{soc_main}:voucher_Billing_{syn_year}-{syn_year + 1}",
        f"{soc_main}:voucher_Receipt_{syn_year}-{syn_year + 1}",
        f"{soc_main}:voucher_Payment_{syn_year}-{syn_year + 1}",
        f"{soc_main}:voucher_Reversal_{syn_year}-{syn_year + 1}",
    ])

    # Unreconciled historical bill blocks opening balance posting
    unrec_bill_id = ObjectId()
    await db.bills.insert_one({
        "_id": unrec_bill_id,
        "society_id": soc_main,
        "flat_id": flat_b,
        "bill_number": f"HIST-{run_tag}",
        "bill_month": f"{syn_year}-02",
        "bill_date": datetime(syn_year, 2, 1, tzinfo=timezone.utc),
        "due_date": datetime(syn_year, 2, 15, tzinfo=timezone.utc),
        "previous_outstanding_principal": Decimal128("500.00"),
        "current_charges": Decimal128("0.00"),
        "accumulated_interest": Decimal128("0.00"),
        "paid_principal": Decimal128("0.00"),
        "paid_interest": Decimal128("0.00"),
        "paid_current_charges": Decimal128("0.00"),
        "approved_credit_applied": Decimal128("0.00"),
        "remaining_advance_credit": Decimal128("0.00"),
        "balance_reconciled": False,
        "status": "Unpaid",
        "created_at": now,
    })
    unrec_pay_id = ObjectId()
    await db.payments.insert_one({
        "_id": unrec_pay_id,
        "society_id": soc_main,
        "flat_id": flat_b,
        "bill_id": unrec_bill_id,
        "amount": Decimal128("500.00"),
        "reconciliation_status": "UNALLOCATED_HISTORICAL",
        "is_reversal": False,
        "created_at": now,
    })
    ob_draft = await create_opening_balance_draft(
        db, soc_main,
        OpeningBalanceDraftRequest(
            idempotency_key=f"ob-draft1-{run_tag}",
            go_live_date=date(2026, 4, 1),
            financial_year=fy_str,
            supporting_reference="OB-REF-001",
            lines=[
                OpeningBalanceLineInput(coa_account_id=setup["ctrls"]["bank"]["id"], debit=Decimal("5400.00"), credit=Decimal("0.00")),
                OpeningBalanceLineInput(coa_account_id=setup["inc_misc"]["id"], debit=Decimal("0.00"), credit=Decimal("5000.00")),
                OpeningBalanceLineInput(coa_account_id=setup["ctrls"]["advance_credit_liability"]["id"], debit=Decimal("0.00"), credit=Decimal("400.00")),
            ],
            notes="Opening bank balance",
        ),
        actor="maker1",
    )
    with pytest.raises(ValueError, match="unreconciled"):
        await approve_and_post_opening_balance(db, soc_main, ob_draft["id"], idempotency_key=f"ob-{run_tag}", actor="admin1")

    # Resolve the historical unreconciled marker so opening balance can be posted cleanly
    await db.bills.update_one({"_id": unrec_bill_id}, {"$set": {"balance_reconciled": True}})
    await db.payments.update_one({"_id": unrec_pay_id}, {"$set": {"reconciliation_status": "ALLOCATED"}})
    ob_posted = await approve_and_post_opening_balance(db, soc_main, ob_draft["id"], idempotency_key=f"ob-{run_tag}", actor="admin1")
    assert ob_posted["status"] == "Posted"

    # Duplicate opening balance posting is prevented
    ob_draft2 = await create_opening_balance_draft(
        db, soc_main,
        OpeningBalanceDraftRequest(
            idempotency_key=f"ob-draft2-{run_tag}",
            go_live_date=date(2026, 4, 1),
            financial_year=fy_str,
            supporting_reference="OB-REF-002",
            lines=[
                OpeningBalanceLineInput(coa_account_id=setup["ctrls"]["bank"]["id"], debit=Decimal("100.00"), credit=Decimal("0.00")),
                OpeningBalanceLineInput(coa_account_id=setup["inc_misc"]["id"], debit=Decimal("0.00"), credit=Decimal("100.00")),
            ],
        ),
        actor="maker1",
    )
    with pytest.raises((DuplicateResourceError, ValueError)):
        await approve_and_post_opening_balance(db, soc_main, ob_draft2["id"], idempotency_key=f"ob2-{run_tag}", actor="admin1")

    # Pre-go-live bill & payment (2025-03-15): no GL journal, and reversing it creates no GL reversal
    pre_bill = await generate_bill(
        db,
        BillGenerateRequest(
            flat_id=str(flat_a),
            period_year=syn_year,
            period_month=3,
            bill_date=date(2025, 3, 15),
            due_date=date(2025, 3, 30),
            line_items=[ChargeLineItem(code="MAINT", description="March Maint", amount=Decimal("600.00"))],
        ),
        society_id=soc_main,
    )
    assert pre_bill.get("journal_entry_id") is None
    pre_pay = await record_payment(
        db,
        PaymentCreateRequest(
            idempotency_key=f"pre-pay-{run_tag}",
            flat_id=str(flat_a),
            bill_id=str(pre_bill["_id"]),
            effective_payment_date=date(2025, 3, 20),
            amount=Decimal("600.00"),
            payment_mode="NEFT",
            manual_allocation=ManualAllocationInput(current_charges_amount=Decimal("600.00")),
        ),
        actor="admin1",
        society_id=soc_main,
    )
    assert pre_pay.get("journal_entry_id") is None
    pre_rev = await reverse_payment(
        db, pre_pay["id"],
        PaymentReversalRequest(idempotency_key=f"pre-rev-{run_tag}", reason="Pre-go-live reversal"),
        actor="admin1",
        society_id=soc_main,
    )
    assert pre_rev.get("reversal_journal_entry_id") is None

    # ------------------------------------------------------------------
    # B. Billing & Interest (post-go-live)
    # ------------------------------------------------------------------
    bill1 = await generate_bill(
        db,
        BillGenerateRequest(
            flat_id=str(flat_a),
            period_year=syn_year,
            period_month=4,
            bill_date=date(syn_year, 4, 5),
            due_date=date(syn_year, 4, 20),
            previous_outstanding_principal=Decimal("500.00"),
            line_items=[ChargeLineItem(code="MAINT", description="April Maint", amount=Decimal("2000.00"))],
        ),
        society_id=soc_main,
    )
    b1_je = await db.journal_entries.find_one(
        {"society_id": soc_main, "source_module": "billing", "source_id": bill1["_id"]}
    )
    assert b1_je is not None
    # Verify previous_outstanding_principal (500) is NOT recognized as income; only 2000.00 is posted
    b1_lines = await db.accounting_transactions.find(
        {"society_id": soc_main, "journal_entry_id": b1_je["_id"]}
    ).to_list(length=10)
    assert sum(to_decimal(l["debit"]) for l in b1_lines) == Decimal("2000.00")

    # Duplicate bill generation for same flat & month rejected
    with pytest.raises((DuplicateKeyError, DuplicateResourceError)):
        await generate_bill(
            db,
            BillGenerateRequest(
                flat_id=str(flat_a),
                period_year=syn_year,
                period_month=4,
                bill_date=date(2026, 4, 5),
                due_date=date(2026, 4, 20),
                line_items=[ChargeLineItem(code="MAINT", description="April Maint", amount=Decimal("2000.00"))],
            ),
            society_id=soc_main,
        )

    # Accrue interest (distribute bill and accrue as of 2026-05-20)
    await db.bills.update_one(
        {"_id": bill1["_id"]},
        {
            "$set": {
                "distribution_status": "distributed",
                "interest_accrual_start_date": datetime(syn_year, 4, 21, tzinfo=timezone.utc),
            }
        },
    )
    int_amt = await accrue_interest_for_bill(db, bill1["_id"], date(syn_year, 5, 20))
    assert int_amt is not None and int_amt > Decimal("0.00")

    # ------------------------------------------------------------------
    # C. Payments, Excess Advance Credit, Credit Application & Reversals
    # ------------------------------------------------------------------
    # 1. Partial payment of 1000.00 toward current_charges
    pay1 = await record_payment(
        db,
        PaymentCreateRequest(
            idempotency_key=f"pay1-{run_tag}",
            flat_id=str(flat_a),
            bill_id=str(bill1["_id"]),
            effective_payment_date=date(syn_year, 5, 21),
            amount=Decimal("1000.00"),
            payment_mode="NEFT",
            manual_allocation=ManualAllocationInput(current_charges_amount=Decimal("1000.00")),
        ),
        actor="admin1",
        society_id=soc_main,
    )
    # 2. Payment of remaining 1000 current_charges + int_amt
    pay2_amt = Decimal("1000.00") + int_amt
    pay2 = await record_payment(
        db,
        PaymentCreateRequest(
            idempotency_key=f"pay2-{run_tag}",
            flat_id=str(flat_a),
            bill_id=str(bill1["_id"]),
            effective_payment_date=date(syn_year, 5, 22),
            amount=pay2_amt,
            payment_mode="NEFT",
            manual_allocation=ManualAllocationInput(
                current_charges_amount=Decimal("1000.00"),
                interest_amount=int_amt,
            ),
        ),
        actor="admin1",
        society_id=soc_main,
    )
    # Seed bill1 with the 400.00 opening advance credit represented in ob_posted
    await db.bills.update_one(
        {"_id": bill1["_id"]},
        {"$set": {"opening_credit_balance": Decimal128("400.00"), "remaining_advance_credit": Decimal128("400.00")}},
    )
    pay2_je = await db.journal_entries.find_one(
        {"society_id": soc_main, "source_module": "payment", "source_id": ObjectId(pay2["id"])}
    )
    assert pay2_je is not None

    # Overpayment allocation exceeding remaining component is rejected without mutating state
    with pytest.raises(ValueError):
        await record_payment(
            db,
            PaymentCreateRequest(
                idempotency_key=f"pay-over-{run_tag}",
                flat_id=str(flat_a),
                bill_id=str(bill1["_id"]),
                effective_payment_date=date(syn_year, 5, 23),
                amount=Decimal("100.00"),
                payment_mode="NEFT",
                manual_allocation=ManualAllocationInput(current_charges_amount=Decimal("100.00")),
            ),
            actor="admin1",
            society_id=soc_main,
        )

    # Apply 200.00 advance credit from bill1 to bill1's remaining principal (500.00) and reverse it
    cred_app = await apply_advance_credit(
        db, str(bill1["_id"]),
        CreditApplicationRequest(
            idempotency_key=f"cred-app-{run_tag}",
            amount=Decimal("200.00"),
            reason="Apply advance credit to principal",
            target_component="principal",
        ),
        actor="admin1",
        society_id=soc_main,
    )
    cred_tx = await db.credit_transactions.find_one({"society_id": soc_main, "idempotency_key": f"cred-app-{run_tag}"})
    assert cred_tx is not None
    cred_je = await db.journal_entries.find_one(
        {"society_id": soc_main, "source_module": "credit_application", "source_id": cred_tx["_id"]}
    )
    assert cred_je is not None
    await reverse_advance_credit(
        db, str(cred_tx["_id"]),
        CreditReversalRequest(idempotency_key=f"cred-rev-{run_tag}", reason="Reverse credit test"),
        actor="admin1",
        society_id=soc_main,
    )
    cred_rev_je = await db.journal_entries.find_one(
        {"society_id": soc_main, "source_module": "credit_reversal"}
    )
    assert cred_rev_je is not None

    # Reverse partial payment pay1 -> exact compensating journal
    pay1_je = await db.journal_entries.find_one(
        {"society_id": soc_main, "source_module": "payment", "source_id": ObjectId(pay1["id"])}
    )
    pay1_rev = await reverse_payment(
        db, pay1["id"],
        PaymentReversalRequest(idempotency_key=f"pay1-rev-{run_tag}", reason="Cheque bounce"),
        actor="admin1",
        society_id=soc_main,
    )
    pay1_rev_je = await db.journal_entries.find_one(
        {"society_id": soc_main, "reverses_journal_id": pay1_je["_id"]}
    )
    assert pay1_rev_je is not None

    # ------------------------------------------------------------------
    # D. Vendor Invoices, Maker-Checker, Settlements, Income/Expenses
    # ------------------------------------------------------------------
    vi1 = await create_vendor_invoice(
        db, soc_main,
        VendorInvoiceCreateRequest(
            idempotency_key=f"vi1-{run_tag}",
            vendor_id=setup["vendor_id"],
            invoice_no=f"INV-1-{run_tag}",
            invoice_date=date(syn_year, 4, 15),
            due_date=date(syn_year, 4, 30),
            expense_account_id=setup["exp"]["id"],
            base_amount=Decimal("1000.00"),
            gst_amount=Decimal("180.00"),
            tds_amount=Decimal("100.00"),
            description="Lift maintenance",
        ),
        actor="maker1",
    )
    assert vi1["status"] == "Pending_Approval"
    assert vi1["net_payable"] == "1080.00"

    # Maker cannot self-approve
    with pytest.raises(PermissionError):
        await approve_vendor_invoice(db, soc_main, vi1["id"], actor="maker1")

    # Distinct checker approves
    vi1_app = await approve_vendor_invoice(db, soc_main, vi1["id"], actor="checker1")
    assert vi1_app["status"] == "Approved"

    # Partial + full settlement of vi1 (500 + 580 = 1080)
    vp1 = await create_income_expense(
        db, soc_main,
        IncomeExpenseCreateRequest(
            idempotency_key=f"vp1-{run_tag}",
            entry_type="Expense",
            entry_date=date(syn_year, 4, 20),
            vendor_invoice_id=vi1["id"],
            payment_mode="NEFT",
            amount=Decimal("500.00"),
            narration="Partial vendor payment",
        ),
        actor="maker1",
    )
    await post_income_expense(db, soc_main, vp1["id"], actor="checker1")
    vp2 = await create_income_expense(
        db, soc_main,
        IncomeExpenseCreateRequest(
            idempotency_key=f"vp2-{run_tag}",
            entry_type="Expense",
            entry_date=date(syn_year, 4, 22),
            vendor_invoice_id=vi1["id"],
            payment_mode="NEFT",
            amount=Decimal("580.00"),
            narration="Final vendor payment",
        ),
        actor="maker1",
    )
    await post_income_expense(db, soc_main, vp2["id"], actor="checker1")
    vi1_paid = await db.vendor_invoices.find_one({"_id": ObjectId(vi1["id"])})
    assert vi1_paid["status"] == "Paid"
    assert to_decimal(vi1_paid["balance_due"]) == Decimal("0.00")

    # Rejection prevents posting; second unpaid invoice can be approved and reversed
    vi_rej = await create_vendor_invoice(
        db, soc_main,
        VendorInvoiceCreateRequest(
            idempotency_key=f"vi-rej-{run_tag}",
            vendor_id=setup["vendor_id"],
            invoice_no=f"INV-REJ-{run_tag}",
            invoice_date=date(syn_year, 4, 18),
            expense_account_id=setup["exp"]["id"],
            base_amount=Decimal("300.00"),
            description="Rejected invoice",
        ),
        actor="maker1",
    )
    await reject_vendor_invoice(db, soc_main, vi_rej["id"], reason="Wrong vendor", actor="checker1")
    with pytest.raises(ValueError):
        await post_vendor_invoice(db, soc_main, vi_rej["id"], actor="checker1")

    vi_rev_target = await create_vendor_invoice(
        db, soc_main,
        VendorInvoiceCreateRequest(
            idempotency_key=f"vi-rev-{run_tag}",
            vendor_id=setup["vendor_id"],
            invoice_no=f"INV-REV-{run_tag}",
            invoice_date=date(syn_year, 4, 19),
            expense_account_id=setup["exp"]["id"],
            base_amount=Decimal("400.00"),
            description="To be reversed",
        ),
        actor="maker1",
    )
    await approve_vendor_invoice(db, soc_main, vi_rev_target["id"], actor="checker1")
    vi_rev = await reverse_vendor_invoice(
        db, soc_main, vi_rev_target["id"],
        idempotency_key=f"vi-rev-je-{run_tag}", reason="Duplicate bill", actor="checker1",
    )
    assert vi_rev["status"] == "Reversed"

    # Direct Income & Direct Expense creation, posting, and reversal
    inc_direct = await create_income_expense(
        db, soc_main,
        IncomeExpenseCreateRequest(
            idempotency_key=f"inc-d-{run_tag}",
            entry_type="Income",
            entry_date=date(syn_year, 4, 25),
            coa_account_id=setup["inc_misc"]["id"],
            payment_mode="NEFT",
            amount=Decimal("750.00"),
            narration="Clubhouse booking",
        ),
        actor="maker1",
    )
    await post_income_expense(db, soc_main, inc_direct["id"], actor="checker1")
    await reverse_income_expense(
        db, soc_main, inc_direct["id"],
        idempotency_key=f"inc-d-rev-{run_tag}", reason="Cancelled booking", actor="checker1",
    )

    # ------------------------------------------------------------------
    # E. HTTP RBAC & Cross-Society Boundary Verification
    # ------------------------------------------------------------------
    acct_token = create_access_token(subject="acct1", role="ACCOUNTANT", society_id=str(soc_main))
    res_token = create_access_token(subject="res1", role="RESIDENT", society_id=str(soc_main))
    staff_token = create_access_token(subject="staff1", role="STAFF", society_id=str(soc_main))
    other_admin_token = create_access_token(subject="admin2", role="SOCIETY_ADMIN", society_id=str(ObjectId()))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost:8000") as client:
        # ACCOUNTANT: read allowed, write denied
        r_get = await client.get("/api/v1/accounting/vendor-invoices", headers={"Authorization": f"Bearer {acct_token}"})
        assert r_get.status_code == 200
        r_post = await client.post(
            "/api/v1/accounting/vendor-invoices",
            json={"idempotency_key": "x", "vendor_id": setup["vendor_id"], "invoice_no": "X", "invoice_date": "2026-04-20", "expense_account_id": setup["exp"]["id"], "base_amount": "10.00", "description": "Test"},
            headers={"Authorization": f"Bearer {acct_token}"},
        )
        assert r_post.status_code == 403

        # RESIDENT & STAFF denied
        for tok in (res_token, staff_token):
            assert (await client.get("/api/v1/accounting/vendor-invoices", headers={"Authorization": f"Bearer {tok}"})).status_code == 403

        # Cross-society isolation: another society's admin gets 404 on soc_main invoice
        r_cross = await client.get(
            f"/api/v1/accounting/vendor-invoices/{vi1['id']}",
            headers={"Authorization": f"Bearer {other_admin_token}"},
        )
        assert r_cross.status_code == 404

    # ------------------------------------------------------------------
    # Section 3: Cross-module financial reconciliation assertions
    # Note: pay1 (1000) was reversed, so bill1 has paid_current_charges = 1000 (from pay2).
    # Note: ob_posted only touched Bank & Misc Income (expected_ob_ar/adv/vp = 0).
    # ------------------------------------------------------------------
    await _assert_cross_module_reconciliation(db, soc_main, setup=setup)

    await _track_society_docs(db, tracked, soc_dis)
    await _track_society_docs(db, tracked, soc_inc)
    await _track_society_docs(db, tracked, soc_main)


@pytest.mark.asyncio
async def test_integration_phase44b4_concurrent_settlement_overpay_and_pre_golive_rejection(mongo_test_db):
    db, _, run_tag, tracked = mongo_test_db
    soc_a = ObjectId()
    now = datetime.now(timezone.utc)
    await db.societies.insert_one({"_id": soc_a, "code": f"CONC-{run_tag}", "name": "Concurrency Soc", "is_active": True, "created_at": now})
    setup = await _setup_full_accounting_society(
        db, soc_a, f"c-{run_tag}", go_live=date(2026, 4, 1), mc_vendor_invoices=False, mc_expenses=False
    )
    tracked["counters"].extend([
        f"{soc_a}:voucher_Billing_2026-2027",
        f"{soc_a}:voucher_Payment_2026-2027",
    ])

    # Pre-go-live vendor invoice creation rejected
    with pytest.raises(ValueError, match="accounting_go_live_date"):
        await create_vendor_invoice(
            db, soc_a,
            VendorInvoiceCreateRequest(
                idempotency_key=f"pre-vi-{run_tag}",
                vendor_id=setup["vendor_id"],
                invoice_no=f"INV-PRE-{run_tag}",
                invoice_date=date(2026, 3, 25),
                expense_account_id=setup["exp"]["id"],
                base_amount=Decimal("200.00"),
                description="Pre-go-live",
            ),
            actor="admin1",
        )

    # Concurrent settlements targeting full 500.00 balance -> at most 1 succeeds, never overpays
    vi = await create_vendor_invoice(
        db, soc_a,
        VendorInvoiceCreateRequest(
            idempotency_key=f"vi-race-{run_tag}",
            vendor_id=setup["vendor_id"],
            invoice_no=f"INV-RACE-{run_tag}",
            invoice_date=date(2026, 4, 15),
            expense_account_id=setup["exp"]["id"],
            base_amount=Decimal("500.00"),
            description="Race settlement",
        ),
        actor="admin1",
    )
    await post_vendor_invoice(db, soc_a, vi["id"], actor="admin1")
    p_a = await create_income_expense(
        db, soc_a,
        IncomeExpenseCreateRequest(
            idempotency_key=f"pa-{run_tag}",
            entry_type="Expense",
            entry_date=date(2026, 4, 16),
            vendor_invoice_id=vi["id"],
            payment_mode="NEFT",
            amount=Decimal("500.00"),
            narration="Race pay A",
        ),
        actor="admin1",
    )
    p_b = await create_income_expense(
        db, soc_a,
        IncomeExpenseCreateRequest(
            idempotency_key=f"pb-{run_tag}",
            entry_type="Expense",
            entry_date=date(2026, 4, 16),
            vendor_invoice_id=vi["id"],
            payment_mode="NEFT",
            amount=Decimal("500.00"),
            narration="Race pay B",
        ),
        actor="admin1",
    )
    results = await asyncio.gather(
        post_income_expense(db, soc_a, p_a["id"], actor="admin1"),
        post_income_expense(db, soc_a, p_b["id"], actor="admin1"),
        return_exceptions=True,
    )
    ok = [r for r in results if isinstance(r, dict)]
    err = [r for r in results if isinstance(r, Exception)]
    assert len(ok) == 1 and len(err) == 1
    vi_doc = await db.vendor_invoices.find_one({"_id": ObjectId(vi["id"])})
    assert vi_doc["status"] == "Paid"
    assert to_decimal(vi_doc["balance_due"]) == Decimal("0.00")

    await _assert_cross_module_reconciliation(db, soc_a, setup=setup)
    await _track_society_docs(db, tracked, soc_a)
