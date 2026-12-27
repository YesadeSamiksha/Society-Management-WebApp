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
    OpeningBalanceDraftRequest,
    OpeningBalanceLineInput,
    SocietyAccountingConfigUpdateRequest,
)
from app.schemas.journal import JournalLineInput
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
    approve_and_post_opening_balance,
    post_journal_entry,
    reverse_journal_entry,
)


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
