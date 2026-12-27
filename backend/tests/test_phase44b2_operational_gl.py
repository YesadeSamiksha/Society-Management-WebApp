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
    post_journal_entry,
    post_operational_gl_event,
    reverse_journal_entry,
)
from app.schemas.journal import JournalLineInput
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


@pytest.mark.asyncio
async def test_reversal_idempotency_key_cross_journal_rejection_and_same_journal_retry():
    db = _make_db()
    soc_a = ObjectId()
    _, _, liab_ap, exp_rep, _ = await _setup_ready_society(db, soc_a, maker_checker_enabled=False)

    je1 = await post_journal_entry(
        db,
        society_id=soc_a,
        voucher_type="Journal",
        journal_date=date(2026, 4, 10),
        narration="Journal 1",
        idempotency_key="je-orig-1",
        lines=[
            JournalLineInput(coa_account_id=exp_rep["id"], debit=Decimal("100.00")),
            JournalLineInput(coa_account_id=liab_ap["id"], credit=Decimal("100.00")),
        ],
    )
    je2 = await post_journal_entry(
        db,
        society_id=soc_a,
        voucher_type="Journal",
        journal_date=date(2026, 4, 11),
        narration="Journal 2",
        idempotency_key="je-orig-2",
        lines=[
            JournalLineInput(coa_account_id=exp_rep["id"], debit=Decimal("200.00")),
            JournalLineInput(coa_account_id=liab_ap["id"], credit=Decimal("200.00")),
        ],
    )

    rev1 = await reverse_journal_entry(
        db, soc_a, je1["id"], idempotency_key="shared-rev-key", reason="Rev JE1", actor="admin1"
    )

    # Retrying exact same reversal for je1 returns rev1 idempotently
    rev1_retry = await reverse_journal_entry(
        db, soc_a, je1["id"], idempotency_key="shared-rev-key", reason="Rev JE1", actor="admin1"
    )
    assert rev1_retry["id"] == rev1["id"]

    # Reusing same reversal idempotency_key for a DIFFERENT original journal je2 must be rejected
    with pytest.raises(DuplicateResourceError, match="different journal"):
        await reverse_journal_entry(
            db, soc_a, je2["id"], idempotency_key="shared-rev-key", reason="Rev JE2", actor="admin1"
        )
    je2_after = await db.journal_entries.find_one({"_id": ObjectId(je2["id"])})
    assert je2_after["status"] == "Posted"

    # Reusing a non-reversal journal's idempotency_key for a reversal must also be rejected
    with pytest.raises(DuplicateResourceError, match="different journal"):
        await reverse_journal_entry(
            db, soc_a, je2["id"], idempotency_key="je-orig-1", reason="Misuse", actor="admin1"
        )

    # Matching reversal in Draft or Pending_Approval status must be rejected (never continue)
    for idx, bad_status in enumerate(("Draft", "Pending_Approval")):
        je_tmp = await post_journal_entry(
            db,
            society_id=soc_a,
            voucher_type="Journal",
            journal_date=date(2026, 4, 12 + idx),
            narration=f"Tmp {bad_status}",
            idempotency_key=f"je-tmp-{bad_status}",
            lines=[
                JournalLineInput(coa_account_id=exp_rep["id"], debit=Decimal("50.00")),
                JournalLineInput(coa_account_id=liab_ap["id"], credit=Decimal("50.00")),
            ],
        )
        bad_key = f"rev-bad-{bad_status}"
        await db.journal_entries.insert_one({
            "_id": ObjectId(),
            "society_id": soc_a,
            "voucher_type": "Reversal",
            "source_module": "journal_reversal",
            "source_id": ObjectId(je_tmp["id"]),
            "reverses_journal_id": ObjectId(je_tmp["id"]),
            "idempotency_key": bad_key,
            "status": bad_status,
            "lines": [],
        })
        with pytest.raises(DuplicateResourceError, match="non-Posted status"):
            await reverse_journal_entry(
                db, soc_a, je_tmp["id"], idempotency_key=bad_key, reason="Bad status", actor="admin1"
            )

    # Posted reversal whose original journal is not properly linked must be rejected
    unlinked_key = "rev-unlinked-posted"
    await db.journal_entries.insert_one({
        "_id": ObjectId(),
        "society_id": soc_a,
        "voucher_type": "Reversal",
        "source_module": "journal_reversal",
        "source_id": ObjectId(je2["id"]),
        "reverses_journal_id": ObjectId(je2["id"]),
        "idempotency_key": unlinked_key,
        "status": "Posted",
        "lines": [],
    })
    with pytest.raises(DuplicateResourceError, match="not consistently linked"):
        await reverse_journal_entry(
            db, soc_a, je2["id"], idempotency_key=unlinked_key, reason="Unlinked", actor="admin1"
        )
