from datetime import date
from decimal import Decimal
from bson import ObjectId
import pytest

from app.schemas.accounting import (
    AccountCreateRequest,
    AccountingPeriodCreateRequest,
    BankAccountCreateRequest,
    OpeningBalanceDraftRequest,
    OpeningBalanceLineInput,
    SocietyAccountingConfigUpdateRequest,
)
from app.services import journal_posting_service
from app.services.accounting_foundation_service import (
    create_account,
    create_bank_account,
    create_opening_balance_draft,
    create_period,
    seed_system_control_accounts,
    update_accounting_config,
)
from app.services.journal_posting_service import (
    approve_and_post_opening_balance,
    post_operational_gl_event,
)
from app.services.society_structure_service import DuplicateResourceError
from tests.test_phase44b1_journal_engine import _make_db, _setup_ready_society


@pytest.mark.asyncio
async def test_operational_gl_opt_in_disabled_incomplete_and_pre_go_live():
    db = _make_db()
    soc_a = ObjectId()
    src_id = ObjectId()

    # 1. Disabled / unconfigured -> no-op returns None
    res_dis = await post_operational_gl_event(
        db,
        society_id=soc_a,
        event_date=date(2026, 4, 15),
        voucher_type="Billing",
        narration="Disabled test",
        debit_event_key="member_receivables_control",
        credit_event_key="maintenance_income",
        amount=Decimal("1000.00"),
        source_module="billing",
        source_id=src_id,
    )
    assert res_dis is None
    assert await db.journal_entries.count_documents({}) == 0

    # 2. Enabled but incomplete -> fails closed
    await update_accounting_config(
        db,
        soc_a,
        SocietyAccountingConfigUpdateRequest(accounting_enabled=True, accounting_basis="Accrual"),
    )
    with pytest.raises(ValueError, match="incomplete"):
        await post_operational_gl_event(
            db,
            society_id=soc_a,
            event_date=date(2026, 4, 15),
            voucher_type="Billing",
            narration="Incomplete test",
            debit_event_key="member_receivables_control",
            credit_event_key="maintenance_income",
            amount=Decimal("1000.00"),
            source_module="billing",
            source_id=src_id,
        )

    # 3. Ready society -> pre-go-live event is skipped (never auto-posted)
    db2 = _make_db()
    soc_ready = ObjectId()
    await _setup_ready_society(db2, soc_ready, maker_checker_enabled=False)
    pre_res = await post_operational_gl_event(
        db2,
        society_id=soc_ready,
        event_date=date(2026, 3, 31),
        voucher_type="Billing",
        narration="Pre go-live",
        debit_event_key="member_receivables_control",
        credit_event_key="maintenance_income",
        amount=Decimal("1000.00"),
        source_module="billing",
        source_id=src_id,
    )
    assert pre_res is None
    assert await db2.journal_entries.count_documents({"society_id": soc_ready}) == 0


@pytest.mark.asyncio
async def test_opening_balance_duplicate_resource_recovery(monkeypatch):
    db = _make_db()
    soc_a = ObjectId()
    controls, _, liab_ap, _, _ = await _setup_ready_society(db, soc_a, maker_checker_enabled=False)
    ob = await create_opening_balance_draft(
        db,
        soc_a,
        OpeningBalanceDraftRequest(
            idempotency_key="ob-rec-001",
            go_live_date=date(2026, 4, 1),
            supporting_reference="Audited BS",
            lines=[
                OpeningBalanceLineInput(coa_account_id=controls["bank"]["id"], debit=Decimal("1000.00")),
                OpeningBalanceLineInput(coa_account_id=liab_ap["id"], credit=Decimal("1000.00")),
            ],
        ),
    )

    # Simulate a concurrent race where another tx posted the draft and ours hit DuplicateResourceError
    await db.opening_balance_drafts.update_one(
        {"_id": ObjectId(ob["id"])},
        {"$set": {"status": "Posted", "journal_entry_id": ObjectId()}},
    )
    monkeypatch.setattr(journal_posting_service, "AsyncDatabase", type(db))

    async def _raise_dup(client, fn, max_retries=3):
        raise DuplicateResourceError("race")

    monkeypatch.setattr(journal_posting_service, "run_in_transaction", _raise_dup)
    recovered = await approve_and_post_opening_balance(
        db, soc_a, ob["id"], idempotency_key="ob-rec-post", actor="checker"
    )
    assert recovered["id"] == ob["id"]
    assert recovered["status"] == "Posted"
