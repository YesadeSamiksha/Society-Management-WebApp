import asyncio
from datetime import date, datetime, timezone
from decimal import Decimal
from bson import ObjectId
from bson.decimal128 import Decimal128
import pytest

from app.schemas.accounting import (
    AccountCreateRequest,
    AccountingMappingBulkUpdateRequest,
    AccountingMappingItemInput,
    AccountingPeriodCreateRequest,
    BankAccountCreateRequest,
    MakerCheckerConfig,
    MakerCheckerOperationPolicy,
    OpeningBalanceDraftRequest,
    OpeningBalanceLineInput,
    SocietyAccountingConfigUpdateRequest,
)
from app.schemas.journal import JournalDraftCreateRequest, JournalLineInput
from app.services import journal_posting_service
from app.services.accounting_foundation_service import (
    create_account,
    create_bank_account,
    create_opening_balance_draft,
    create_period,
    seed_system_control_accounts,
    update_accounting_config,
    update_accounting_mappings,
)
from app.services.journal_posting_service import (
    approve_and_post_journal,
    approve_and_post_opening_balance,
    create_journal_draft,
    post_eligible_journal,
    post_journal_entry,
    reverse_journal_entry,
    submit_journal_for_approval,
)
from app.services.society_structure_service import DuplicateResourceError


async def test_integration_journal_atomicity_counter_rollback_concurrency_and_opening_balance(mongo_test_db, monkeypatch):
    db, _, run_tag, tracked = mongo_test_db
    soc_a = ObjectId()
    soc_b = ObjectId()
    now = datetime.now(timezone.utc)
    syn_year = 2050 + (int(run_tag[-4:], 16) % 45)
    fy_label = f"{syn_year}-{syn_year + 1}"

    tracked.setdefault("societies", []).extend([soc_a, soc_b])
    tracked["counters"].extend([
        f"{soc_a}:voucher_Journal_{fy_label}",
        f"{soc_b}:voucher_Journal_{fy_label}",
        f"{soc_a}:voucher_Reversal_{fy_label}",
        f"{soc_a}:voucher_Opening_{fy_label}",
    ])

    await db.societies.insert_many([
        {"_id": soc_a, "code": f"JA-{run_tag}", "name": "Journal Soc A", "financial_year_start": "04-01", "status": "Active", "created_at": now, "updated_at": now},
        {"_id": soc_b, "code": f"JB-{run_tag}", "name": "Journal Soc B", "financial_year_start": "04-01", "status": "Active", "created_at": now, "updated_at": now},
    ])

    async def _prep(soc_id):
        ctrls = {c["control_role"]: c for c in await seed_system_control_accounts(db, soc_id)}
        inc_m = await create_account(db, soc_id, AccountCreateRequest(code="INC-M", name="Maint", account_group="Income", account_type="Operating Income", normal_balance="Credit"))
        inc_i = await create_account(db, soc_id, AccountCreateRequest(code="INC-I", name="Int", account_group="Income", account_type="Operating Income", normal_balance="Credit"))
        ap = await create_account(db, soc_id, AccountCreateRequest(code="LIAB-AP", name="AP", account_group="Liability", account_type="Current Liability", normal_balance="Credit"))
        exp = await create_account(db, soc_id, AccountCreateRequest(code="EXP-G", name="Gen Exp", account_group="Expense", account_type="Operating Expense", normal_balance="Debit"))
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
                account_display_name=f"Main-{soc_id}",
                bank_name="HDFC",
                account_holder_name="CHS",
                account_number="1234567890",
                coa_account_id=ctrls["bank"]["id"],
                is_primary=True,
            ),
        )
        await update_accounting_config(
            db, soc_id,
            SocietyAccountingConfigUpdateRequest(accounting_enabled=True, accounting_go_live_date=date(syn_year, 4, 1)),
        )
        return ctrls, ap, exp

    ctrls_a, ap_a, exp_a = await _prep(soc_a)
    _, ap_b, exp_b = await _prep(soc_b)

    # 1. Verify Phase 4.4B.1 indexes exist
    assert len(await db.journal_entries.index_information()) >= 4
    assert len(await db.accounting_transactions.index_information()) >= 3

    # 2. Simulate mid-transaction failure after counter increment -> counter & journal must roll back
    async def _fail_audit(*args, **kwargs):
        raise RuntimeError("simulated audit failure")

    monkeypatch.setattr(journal_posting_service, "write_audit_log", _fail_audit)
    with pytest.raises(RuntimeError, match="simulated audit failure"):
        await post_journal_entry(
            db,
            society_id=soc_a,
            voucher_type="Journal",
            journal_date=date(syn_year, 4, 5),
            narration="Rollback test",
            idempotency_key=f"rb-{run_tag}",
            lines=[
                JournalLineInput(coa_account_id=exp_a["id"], debit=Decimal("100.00")),
                JournalLineInput(coa_account_id=ap_a["id"], credit=Decimal("100.00")),
            ],
        )
    monkeypatch.undo()
    assert await db.journal_entries.count_documents({"society_id": soc_a}) == 0
    assert await db.accounting_transactions.count_documents({"society_id": soc_a}) == 0
    assert await db.counters.find_one({"_id": f"{soc_a}:voucher_Journal_{fy_label}"}) is None

    # 3. Concurrent postings in same society + cross-society same voucher_no without collision
    j1, j2, jb = await asyncio.gather(
        post_journal_entry(
            db,
            society_id=soc_a,
            voucher_type="Journal",
            journal_date=date(syn_year, 4, 6),
            narration="Concurrent A1",
            idempotency_key=f"ca1-{run_tag}",
            lines=[
                JournalLineInput(coa_account_id=exp_a["id"], debit=Decimal("200.00")),
                JournalLineInput(coa_account_id=ap_a["id"], credit=Decimal("200.00")),
            ],
        ),
        post_journal_entry(
            db,
            society_id=soc_a,
            voucher_type="Journal",
            journal_date=date(syn_year, 4, 7),
            narration="Concurrent A2",
            idempotency_key=f"ca2-{run_tag}",
            lines=[
                JournalLineInput(coa_account_id=exp_a["id"], debit=Decimal("300.00")),
                JournalLineInput(coa_account_id=ap_a["id"], credit=Decimal("300.00")),
            ],
        ),
        post_journal_entry(
            db,
            society_id=soc_b,
            voucher_type="Journal",
            journal_date=date(syn_year, 4, 6),
            narration="Concurrent B1",
            idempotency_key=f"cb1-{run_tag}",
            lines=[
                JournalLineInput(coa_account_id=exp_b["id"], debit=Decimal("400.00")),
                JournalLineInput(coa_account_id=ap_b["id"], credit=Decimal("400.00")),
            ],
        ),
    )
    assert j1["voucher_no"] != j2["voucher_no"]
    assert jb["voucher_no"].endswith("-0001")

    # 4. Reversal & Opening Balance Posting on real MongoDB
    rev = await reverse_journal_entry(
        db, soc_a, j1["id"], idempotency_key=f"rev-{run_tag}", reason="Integration reversal"
    )
    assert rev["reverses_journal_id"] == j1["id"]

    ob_draft = await create_opening_balance_draft(
        db,
        soc_a,
        OpeningBalanceDraftRequest(
            idempotency_key=f"obd-{run_tag}",
            go_live_date=date(syn_year, 4, 1),
            supporting_reference="Audited Opening BS",
            lines=[
                OpeningBalanceLineInput(coa_account_id=ctrls_a["bank"]["id"], debit=Decimal("5000.00")),
                OpeningBalanceLineInput(coa_account_id=ap_a["id"], credit=Decimal("5000.00")),
            ],
        ),
    )
    ob_posted = await approve_and_post_opening_balance(
        db, soc_a, ob_draft["id"], idempotency_key=f"obp-{run_tag}", actor="checker"
    )
    assert ob_posted["status"] == "Posted"
    je_raw = await db.journal_entries.find_one({"_id": ObjectId(ob_posted["journal_entry_id"])})
    assert isinstance(je_raw["total_debit"], Decimal128)
    assert je_raw["voucher_type"] == "Opening"

    # Cleanup all tracked docs
    for col in (
        "chart_of_accounts",
        "accounting_periods",
        "society_accounting_configs",
        "society_accounting_mappings",
        "bank_accounts",
        "opening_balance_drafts",
        "journal_entries",
        "accounting_transactions",
        "audit_logs",
    ):
        for d in await db[col].find({"society_id": {"$in": [soc_a, soc_b]}}).to_list(length=500):
            tracked.setdefault(col, []).append(d["_id"])


async def test_integration_phase44b1_concurrency_exactly_once_posting(mongo_test_db):
    db, _, run_tag, tracked = mongo_test_db
    soc_id = ObjectId()
    now = datetime.now(timezone.utc)
    syn_year = 2050 + (int(run_tag[-4:], 16) % 45)
    fy_label = f"{syn_year}-{syn_year + 1}"

    tracked.setdefault("societies", []).append(soc_id)
    tracked["counters"].extend([
        f"{soc_id}:voucher_Journal_{fy_label}",
        f"{soc_id}:voucher_Reversal_{fy_label}",
        f"{soc_id}:voucher_Opening_{fy_label}",
    ])
    await db.societies.insert_one({
        "_id": soc_id,
        "code": f"CONC-{run_tag}",
        "name": f"Concurrent Journal Soc {run_tag}",
        "financial_year_start": "04-01",
        "status": "Active",
        "created_at": now,
        "updated_at": now,
    })

    ctrls = {c["control_role"]: c for c in await seed_system_control_accounts(db, soc_id)}
    inc_m = await create_account(db, soc_id, AccountCreateRequest(code="INC-M", name="Maint", account_group="Income", account_type="Operating Income", normal_balance="Credit"))
    inc_i = await create_account(db, soc_id, AccountCreateRequest(code="INC-I", name="Int", account_group="Income", account_type="Operating Income", normal_balance="Credit"))
    ap = await create_account(db, soc_id, AccountCreateRequest(code="LIAB-AP", name="AP", account_group="Liability", account_type="Current Liability", normal_balance="Credit"))
    exp = await create_account(db, soc_id, AccountCreateRequest(code="EXP-G", name="Gen Exp", account_group="Expense", account_type="Operating Expense", normal_balance="Debit"))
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
            account_display_name=f"Bank-{run_tag}",
            bank_name="HDFC",
            account_holder_name="CHS",
            account_number="1234567890",
            coa_account_id=ctrls["bank"]["id"],
            is_primary=True,
        ),
    )

    # 1. Two concurrent direct-posting requests for the same Draft journal (maker-checker disabled)
    await update_accounting_config(
        db, soc_id,
        SocietyAccountingConfigUpdateRequest(accounting_enabled=True, accounting_go_live_date=date(syn_year, 4, 1)),
    )
    draft_direct = await create_journal_draft(
        db, soc_id,
        JournalDraftCreateRequest(
            idempotency_key=f"cdraft-{run_tag}",
            voucher_type="Journal",
            journal_date=date(syn_year, 4, 10),
            narration="Concurrent direct post",
            lines=[
                JournalLineInput(coa_account_id=exp["id"], debit=Decimal("100.00")),
                JournalLineInput(coa_account_id=ap["id"], credit=Decimal("100.00")),
            ],
        ),
        actor="maker1",
    )
    res_d1, res_d2 = await asyncio.gather(
        post_eligible_journal(db, soc_id, draft_direct["id"], actor="maker1"),
        post_eligible_journal(db, soc_id, draft_direct["id"], actor="maker1"),
    )
    assert res_d1["voucher_no"] == res_d2["voucher_no"]
    assert await db.accounting_transactions.count_documents({"journal_entry_id": ObjectId(draft_direct["id"])}) == 2

    # 2. Two concurrent approvals of the same Pending_Approval journal (maker-checker enabled)
    await update_accounting_config(
        db, soc_id,
        SocietyAccountingConfigUpdateRequest(
            accounting_enabled=True,
            accounting_go_live_date=date(syn_year, 4, 1),
            maker_checker=MakerCheckerConfig(manual_journals=MakerCheckerOperationPolicy(enabled=True, require_distinct_approver=True)),
        ),
    )
    draft_mc = await create_journal_draft(
        db, soc_id,
        JournalDraftCreateRequest(
            idempotency_key=f"cmc-{run_tag}",
            voucher_type="Journal",
            journal_date=date(syn_year, 4, 11),
            narration="Concurrent approval",
            lines=[
                JournalLineInput(coa_account_id=exp["id"], debit=Decimal("250.00")),
                JournalLineInput(coa_account_id=ap["id"], credit=Decimal("250.00")),
            ],
        ),
        actor="maker1",
    )
    await submit_journal_for_approval(db, soc_id, draft_mc["id"], actor="maker1")
    res_a1, res_a2 = await asyncio.gather(
        approve_and_post_journal(db, soc_id, draft_mc["id"], actor="checker1"),
        approve_and_post_journal(db, soc_id, draft_mc["id"], actor="checker2"),
    )
    assert res_a1["voucher_no"] == res_a2["voucher_no"]
    assert await db.accounting_transactions.count_documents({"journal_entry_id": ObjectId(draft_mc["id"])}) == 2

    # 3. Two concurrent requests with identical idempotency_key
    res_i1, res_i2 = await asyncio.gather(
        post_journal_entry(
            db,
            society_id=soc_id,
            voucher_type="Journal",
            journal_date=date(syn_year, 4, 12),
            narration="Concurrent idem",
            idempotency_key=f"cidem-{run_tag}",
            lines=[
                JournalLineInput(coa_account_id=exp["id"], debit=Decimal("300.00")),
                JournalLineInput(coa_account_id=ap["id"], credit=Decimal("300.00")),
            ],
        ),
        post_journal_entry(
            db,
            society_id=soc_id,
            voucher_type="Journal",
            journal_date=date(syn_year, 4, 12),
            narration="Concurrent idem",
            idempotency_key=f"cidem-{run_tag}",
            lines=[
                JournalLineInput(coa_account_id=exp["id"], debit=Decimal("300.00")),
                JournalLineInput(coa_account_id=ap["id"], credit=Decimal("300.00")),
            ],
        ),
    )
    assert res_i1["id"] == res_i2["id"]
    assert res_i1["voucher_no"] == res_i2["voucher_no"]
    assert await db.accounting_transactions.count_documents({"journal_entry_id": ObjectId(res_i1["id"])}) == 2

    # 4. Two concurrent requests with identical (source_module, source_id, voucher_type)
    src_oid = ObjectId()
    res_s1, res_s2 = await asyncio.gather(
        post_journal_entry(
            db,
            society_id=soc_id,
            voucher_type="Journal",
            journal_date=date(syn_year, 4, 13),
            narration="Concurrent source",
            source_module="test_event",
            source_id=src_oid,
            lines=[
                JournalLineInput(coa_account_id=exp["id"], debit=Decimal("400.00")),
                JournalLineInput(coa_account_id=ap["id"], credit=Decimal("400.00")),
            ],
        ),
        post_journal_entry(
            db,
            society_id=soc_id,
            voucher_type="Journal",
            journal_date=date(syn_year, 4, 13),
            narration="Concurrent source",
            source_module="test_event",
            source_id=src_oid,
            lines=[
                JournalLineInput(coa_account_id=exp["id"], debit=Decimal("400.00")),
                JournalLineInput(coa_account_id=ap["id"], credit=Decimal("400.00")),
            ],
        ),
    )
    assert res_s1["id"] == res_s2["id"]
    assert await db.accounting_transactions.count_documents({"journal_entry_id": ObjectId(res_s1["id"])}) == 2

    # Verify Journal counter seq == 4 (exactly 4 posted Journal vouchers)
    j_ctr = await db.counters.find_one({"_id": f"{soc_id}:voucher_Journal_{fy_label}"})
    assert j_ctr["seq"] == 4

    # 5. Two concurrent reversals of the same Posted journal -> at most 1 succeeds
    rev_results = await asyncio.gather(
        reverse_journal_entry(db, soc_id, res_i1["id"], idempotency_key=f"crev1-{run_tag}", reason="Rev 1"),
        reverse_journal_entry(db, soc_id, res_i1["id"], idempotency_key=f"crev2-{run_tag}", reason="Rev 2"),
        return_exceptions=True,
    )
    successes = [r for r in rev_results if isinstance(r, dict)]
    errors = [r for r in rev_results if isinstance(r, Exception)]
    assert len(successes) == 1
    assert len(errors) == 1
    assert isinstance(errors[0], DuplicateResourceError)
    assert await db.journal_entries.count_documents({"society_id": soc_id, "source_module": "journal_reversal", "source_id": ObjectId(res_i1["id"])}) == 1

    # 6. Two concurrent opening-balance approvals on the same draft -> exactly 1 Opening journal
    ob_draft = await create_opening_balance_draft(
        db, soc_id,
        OpeningBalanceDraftRequest(
            idempotency_key=f"cob-{run_tag}",
            go_live_date=date(syn_year, 4, 1),
            supporting_reference="Audited Opening BS",
            lines=[
                OpeningBalanceLineInput(coa_account_id=ctrls["bank"]["id"], debit=Decimal("8000.00")),
                OpeningBalanceLineInput(coa_account_id=ap["id"], credit=Decimal("8000.00")),
            ],
        ),
    )
    ob_r1, ob_r2 = await asyncio.gather(
        approve_and_post_opening_balance(db, soc_id, ob_draft["id"], idempotency_key=f"cobp1-{run_tag}", actor="checker1"),
        approve_and_post_opening_balance(db, soc_id, ob_draft["id"], idempotency_key=f"cobp2-{run_tag}", actor="checker2"),
    )
    assert ob_r1["journal_entry_id"] == ob_r2["journal_entry_id"]
    assert await db.journal_entries.count_documents({"society_id": soc_id, "voucher_type": "Opening"}) == 1

    for col in (
        "chart_of_accounts",
        "accounting_periods",
        "society_accounting_configs",
        "society_accounting_mappings",
        "bank_accounts",
        "opening_balance_drafts",
        "journal_entries",
        "accounting_transactions",
        "audit_logs",
    ):
        for d in await db[col].find({"society_id": soc_id}).to_list(length=500):
            tracked.setdefault(col, []).append(d["_id"])
