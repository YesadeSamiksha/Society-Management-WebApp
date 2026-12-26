import asyncio
import copy
from decimal import Decimal
import pytest
from bson import ObjectId
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.security import get_current_admin
from app.db.decimal_utils import to_decimal
from app.db.tx_utils import OptimisticConcurrencyError
from app.main import app
from app.schemas.payment import (
    CreditApplicationRequest,
    CreditReversalRequest,
    HistoricalAllocationRequest,
    ManualAllocationInput,
)
from app.services import credit_service, excel_service, reconciliation_service
from app.services.excel_service import commit_import_batch, inspect_and_stage_excel
from app.services.payment_service import IdempotencyConflictError
from tests.test_phase1_financial_integrity import _FakeClient, _FakeCollection
from tests.test_phase2b_excel import _FakeExcelDB, _build_synthetic_xlsx, _valid_row


class _CreditTestDB(_FakeExcelDB):
    def __init__(self):
        super().__init__()
        self.reconciliation_operations = _FakeCollection()
        self.credit_transactions = _FakeCollection()


@pytest.fixture
def credit_env(monkeypatch, tmp_path):
    db = _CreditTestDB()
    client = _FakeClient()
    monkeypatch.setattr(excel_service, "get_client", lambda: client)
    monkeypatch.setattr(reconciliation_service, "get_client", lambda: client)
    monkeypatch.setattr(credit_service, "get_client", lambda: client)
    monkeypatch.setattr("app.api.v1.reconciliation.get_db", lambda: db)
    monkeypatch.setenv("LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    get_settings.cache_clear()
    app.dependency_overrides[get_current_admin] = lambda: "admin"
    yield db
    app.dependency_overrides.clear()
    get_settings.cache_clear()


async def test_negative_opening_balance_creates_positive_credit_and_preserves_negative_interest_flag(credit_env):
    db = credit_env
    # Synthetic Row: Opening=-55, Maint=750, Sinking=123, M Total=818 (-55+873), Interest=-0.55, Grand=762.45 (-55+818-0.55)
    r_small = _valid_row(
        flat_no="Z/401",
        bill_no=2701401,
        opening=-55,
        maint=750,
        sinking=123,
        m_total=818,
        interest=-0.55,
        grand=762.45,
        paid=0,
        rcpt=None,
        pay_dt=None,
    )
    # Synthetic Row: Credit greater than current charges: Opening=-1427, charges=1000, M Total=-427, Interest=-14.27, Grand=-1868.27
    r_large = _valid_row(
        flat_no="Z/402",
        bill_no=2701402,
        opening=-1427,
        maint=750,
        sinking=250,
        m_total=-427,
        interest=-14.27,
        grand=-1868.27,
        paid=0,
        rcpt=None,
        pay_dt=None,
    )

    res = await inspect_and_stage_excel(db, "credits.xlsx", _build_synthetic_xlsx([r_small, r_large]))
    assert res["valid_rows"] == 2
    assert res["error_rows"] == 0
    assert res["estimated_advance_credit_count"] == 2
    for row in res["rows"]:
        assert row["record_type"] == "HISTORICAL_ADVANCE_CREDIT"
        assert any("Negative historical interest" in w for w in row["warnings"])

    comm = await commit_import_batch(db, res["batch_id"])
    assert comm["bills_created"] == 2

    b_small = db.bills.docs[0]
    assert to_decimal(b_small["previous_outstanding_principal"]) == Decimal("0.00")
    assert to_decimal(b_small["opening_credit_balance"]) == Decimal("55.00")
    assert to_decimal(b_small["remaining_advance_credit"]) == Decimal("55.00")
    assert to_decimal(b_small["approved_credit_applied"]) == Decimal("0.00")
    assert to_decimal(b_small["imported_historical_interest"]) == Decimal("0.00")
    assert to_decimal(b_small["current_charges"]) == Decimal("873.00")
    assert to_decimal(b_small["balance_due"]) == Decimal("873.00")
    assert b_small["negative_interest_review_required"] is True
    assert b_small["legacy_excel_fields"]["source_interest_amount"] == "-0.55"

    b_large = db.bills.docs[1]
    assert to_decimal(b_large["previous_outstanding_principal"]) == Decimal("0.00")
    assert to_decimal(b_large["opening_credit_balance"]) == Decimal("1427.00")
    assert to_decimal(b_large["remaining_advance_credit"]) == Decimal("1427.00")
    assert to_decimal(b_large["current_charges"]) == Decimal("1000.00")
    assert to_decimal(b_large["balance_due"]) == Decimal("1000.00")


async def test_credit_application_partial_exceed_rejection_and_reversal(credit_env):
    db = credit_env
    # Credit (1427) > Current Charges (1000)
    r_large = _valid_row(
        flat_no="Z/403",
        bill_no=2701403,
        opening=-1427,
        maint=750,
        sinking=250,
        m_total=-427,
        interest=-14.27,
        grand=-1868.27,
        paid=0,
        rcpt=None,
        pay_dt=None,
    )
    res = await inspect_and_stage_excel(db, "credit_apply.xlsx", _build_synthetic_xlsx([r_large]))
    await commit_import_batch(db, res["batch_id"])
    bill = db.bills.docs[0]
    bill_id = str(bill["_id"])

    # 1. Partial credit application (600 of 1427 credit against 1000 charges)
    app1 = await credit_service.apply_advance_credit(
        db,
        bill_id,
        CreditApplicationRequest(idempotency_key="cred-app-1", amount=Decimal("600.00"), reason="Partial approval"),
        actor="admin",
    )
    assert app1["applied_amount"] == "600.00"
    assert app1["remaining_advance_credit"] == "827.00"
    assert app1["balance_due"] == "400.00"

    # 2. Reject application exceeding remaining eligible charges (trying 500 when only 400 remains due)
    with pytest.raises(ValueError, match="exceeds eligible outstanding charges"):
        await credit_service.apply_advance_credit(
            db,
            bill_id,
            CreditApplicationRequest(idempotency_key="cred-app-over-charges", amount=Decimal("500.00"), reason="Too much"),
        )

    # 3. Apply remaining 400 -> balance_due = 0.00, remaining_advance_credit = 427.00
    app2 = await credit_service.apply_advance_credit(
        db,
        bill_id,
        CreditApplicationRequest(idempotency_key="cred-app-2", amount=Decimal("400.00"), reason="Settle bill"),
        actor="admin",
    )
    assert app2["balance_due"] == "0.00"
    assert app2["remaining_advance_credit"] == "427.00"
    assert app2["status"] == "paid"

    # 4. Reverse first credit application via immutable reversal entry
    rev = await credit_service.reverse_advance_credit(
        db,
        app1["transaction_id"],
        CreditReversalRequest(idempotency_key="cred-rev-1", reason="Audit correction"),
        actor="admin",
    )
    assert rev["reversed_amount"] == "600.00"
    assert rev["remaining_advance_credit"] == "1027.00"
    assert rev["balance_due"] == "600.00"
    assert len(db.credit_transactions.docs) == 3

    # 5. Reject application exceeding available credit
    # Re-import a bill with small credit (55) to test exceeding available credit
    r_small = _valid_row(
        flat_no="Z/404",
        bill_no=2701404,
        opening=-55,
        maint=750,
        sinking=123,
        m_total=818,
        interest=0,
        grand=763,
        paid=0,
        rcpt=None,
        pay_dt=None,
    )
    res2 = await inspect_and_stage_excel(db, "small_cred.xlsx", _build_synthetic_xlsx([r_small]))
    await commit_import_batch(db, res2["batch_id"])
    b_small_id = str(db.bills.docs[1]["_id"])
    with pytest.raises(ValueError, match="exceeds remaining advance credit"):
        await credit_service.apply_advance_credit(
            db,
            b_small_id,
            CreditApplicationRequest(idempotency_key="cred-over-avail", amount=Decimal("100.00"), reason="Exceeds"),
        )


async def test_credit_with_historical_payment_and_duplicate_import_safety(credit_env):
    db = credit_env
    r_both = _valid_row(
        flat_no="Z/405",
        bill_no=2701405,
        opening=-100,
        maint=750,
        sinking=150,
        m_total=800,
        interest=0,
        grand=700,
        paid=300,
        rcpt="HIST-405",
    )
    xlsx = _build_synthetic_xlsx([r_both])
    res1 = await inspect_and_stage_excel(db, "hist_cred.xlsx", xlsx)
    await commit_import_batch(db, res1["batch_id"])

    # Duplicate import with skip must not duplicate bill or credit
    res2 = await inspect_and_stage_excel(db, "hist_cred_dup.xlsx", xlsx)
    comm2 = await commit_import_batch(db, res2["batch_id"], on_duplicate="skip")
    assert comm2["bills_skipped"] == 1
    assert len(db.bills.docs) == 1
    assert len(db.payments.docs) == 1

    # Historical payment remains UNALLOCATED_HISTORICAL, flagged as suspected duplicate on re-import
    pay = db.payments.docs[0]
    assert pay["allocation_mode"] == "UNALLOCATED_HISTORICAL"
    assert pay["possible_duplicate"] is True
    bill = db.bills.docs[0]
    assert bill["balance_due"] is None

    # Confirm valid after duplicate review, then allocate manually
    from app.schemas.payment import HistoricalDuplicateResolutionRequest
    await reconciliation_service.resolve_historical_duplicate(
        db,
        str(pay["_id"]),
        HistoricalDuplicateResolutionRequest(
            idempotency_key="dup-confirm-405",
            decision="confirm_valid",
            reason="Verified single payment",
        ),
    )

    await reconciliation_service.allocate_historical_payment(
        db,
        str(pay["_id"]),
        HistoricalAllocationRequest(
            idempotency_key="recon-405",
            reason="Manual allocation",
            manual_allocation=ManualAllocationInput(
                principal_amount=Decimal("0.00"),
                interest_amount=Decimal("0.00"),
                current_charges_amount=Decimal("300.00"),
            ),
        ),
    )
    assert bill["balance_reconciled"] is True
    assert to_decimal(bill["balance_due"]) == Decimal("600.00")


def test_credit_endpoints_require_auth_and_work_authenticated(credit_env):
    app.dependency_overrides.clear()
    tc_unauth = TestClient(app)
    fake_id = str(ObjectId())
    assert tc_unauth.get("/api/v1/reconciliation/credits").status_code == 401
    assert (
        tc_unauth.post(
            f"/api/v1/reconciliation/credits/{fake_id}/apply",
            json={"idempotency_key": "unauth-apply-1", "amount": "10.00", "reason": "Unauthorized"},
        ).status_code
        == 401
    )
    assert (
        tc_unauth.post(
            f"/api/v1/reconciliation/credits/transactions/{fake_id}/reverse",
            json={"idempotency_key": "unauth-rev-1", "reason": "Unauthorized"},
        ).status_code
        == 401
    )

    app.dependency_overrides[get_current_admin] = lambda: "admin"
    tc = TestClient(app)
    assert tc.get("/api/v1/reconciliation/credits").status_code == 200


async def test_credit_idempotency_and_conflict_rejection(credit_env):
    db = credit_env
    row = _valid_row(
        flat_no="Z/406",
        bill_no=2701406,
        opening=-500,
        maint=750,
        sinking=150,
        m_total=400,
        interest=0,
        grand=-100,
        paid=0,
        rcpt=None,
        pay_dt=None,
    )
    res = await inspect_and_stage_excel(db, "idem_cred.xlsx", _build_synthetic_xlsx([row]))
    await commit_import_batch(db, res["batch_id"])
    bill_id = str(db.bills.docs[0]["_id"])

    # Same application submitted twice -> idempotent replay
    req = CreditApplicationRequest(idempotency_key="idem-apply-key-1", amount=Decimal("200.00"), reason="Approved")
    r1 = await credit_service.apply_advance_credit(db, bill_id, req, actor="admin")
    r2 = await credit_service.apply_advance_credit(db, bill_id, req, actor="admin")
    assert r1 == r2
    assert len(db.credit_transactions.docs) == 1

    # Reused key with different payload -> IdempotencyConflictError
    with pytest.raises(IdempotencyConflictError):
        await credit_service.apply_advance_credit(
            db,
            bill_id,
            CreditApplicationRequest(idempotency_key="idem-apply-key-1", amount=Decimal("100.00"), reason="Approved"),
        )

    # Same reversal submitted twice -> idempotent replay
    rev_req = CreditReversalRequest(idempotency_key="idem-rev-key-1", reason="Reverse once")
    rv1 = await credit_service.reverse_advance_credit(db, r1["transaction_id"], rev_req, actor="admin")
    rv2 = await credit_service.reverse_advance_credit(db, r1["transaction_id"], rev_req, actor="admin")
    assert rv1 == rv2
    assert len(db.credit_transactions.docs) == 2

    with pytest.raises(IdempotencyConflictError):
        await credit_service.reverse_advance_credit(
            db,
            r1["transaction_id"],
            CreditReversalRequest(idempotency_key="idem-rev-key-1", reason="Different reason"),
        )


async def test_concurrent_credit_applications_and_reversals_prevent_overspend_and_double_reversal(
    credit_env, monkeypatch
):
    db = credit_env
    row = _valid_row(
        flat_no="Z/407",
        bill_no=2701407,
        opening=-1000,
        maint=750,
        sinking=350,
        m_total=100,
        interest=0,
        grand=-900,
        paid=0,
        rcpt=None,
        pay_dt=None,
    )
    res = await inspect_and_stage_excel(db, "conc_cred.xlsx", _build_synthetic_xlsx([row]))
    await commit_import_batch(db, res["batch_id"])
    bill_id = str(db.bills.docs[0]["_id"])

    # Force async yield on bills.find_one so both concurrent coroutines read version=1
    orig_find_one = db.bills.find_one

    async def yielding_find_one(query, session=None):
        doc = await orig_find_one(query, session=session)
        await asyncio.sleep(0.02)
        return doc

    monkeypatch.setattr(db.bills, "find_one", yielding_find_one)

    results = await asyncio.gather(
        credit_service.apply_advance_credit(
            db,
            bill_id,
            CreditApplicationRequest(idempotency_key="conc-app-1", amount=Decimal("700.00"), reason="Req 1"),
        ),
        credit_service.apply_advance_credit(
            db,
            bill_id,
            CreditApplicationRequest(idempotency_key="conc-app-2", amount=Decimal("700.00"), reason="Req 2"),
        ),
        return_exceptions=True,
    )
    successes = [r for r in results if isinstance(r, dict)]
    failures = [r for r in results if isinstance(r, ValueError)]
    assert len(successes) == 1
    assert len(failures) == 1
    assert "exceeds remaining advance credit" in str(failures[0])
    assert to_decimal(db.bills.docs[0]["remaining_advance_credit"]) == Decimal("300.00")

    # Concurrent reversals of the same transaction: only one succeeds
    tx_id = successes[0]["transaction_id"]
    rev_results = await asyncio.gather(
        credit_service.reverse_advance_credit(
            db,
            tx_id,
            CreditReversalRequest(idempotency_key="conc-rev-1", reason="Rev 1"),
        ),
        credit_service.reverse_advance_credit(
            db,
            tx_id,
            CreditReversalRequest(idempotency_key="conc-rev-2", reason="Rev 2"),
        ),
        return_exceptions=True,
    )
    rev_ok = [r for r in rev_results if isinstance(r, dict)]
    rev_err = [r for r in rev_results if isinstance(r, ValueError)]
    assert len(rev_ok) == 1
    assert len(rev_err) == 1
    assert to_decimal(db.bills.docs[0]["remaining_advance_credit"]) == Decimal("1000.00")


async def test_credit_transaction_rollback_and_conflict_retry(credit_env, monkeypatch):
    db = credit_env
    row = _valid_row(
        flat_no="Z/408",
        bill_no=2701408,
        opening=-400,
        maint=750,
        sinking=150,
        m_total=500,
        interest=0,
        grand=100,
        paid=0,
        rcpt=None,
        pay_dt=None,
    )
    res = await inspect_and_stage_excel(db, "rb_cred.xlsx", _build_synthetic_xlsx([row]))
    await commit_import_batch(db, res["batch_id"])
    bill_id = str(db.bills.docs[0]["_id"])

    # Transactional snapshot/rollback simulator for _FakeClient
    class _RollbackSession:
        def __init__(self):
            self._snap = None

        async def start_transaction(self):
            self._snap = (copy.deepcopy(db.bills.docs), copy.deepcopy(db.credit_transactions.docs), copy.deepcopy(db.audit_logs.docs))

        async def commit_transaction(self):
            self._snap = None

        async def abort_transaction(self):
            if self._snap is not None:
                db.bills.docs, db.credit_transactions.docs, db.audit_logs.docs = self._snap

    class _RollbackClient:
        def start_session(self):
            class _Ctx:
                async def __aenter__(self_inner):
                    return _RollbackSession()

                async def __aexit__(self_inner, *_args):
                    return False

            return _Ctx()

    monkeypatch.setattr(credit_service, "get_client", lambda: _RollbackClient())

    # 1. Simulate failure between bill update and credit_transactions.insert_one -> full rollback
    orig_insert = db.credit_transactions.insert_one

    async def fail_insert(*_args, **_kwargs):
        raise RuntimeError("Simulated ledger write failure")

    monkeypatch.setattr(db.credit_transactions, "insert_one", fail_insert)
    with pytest.raises(RuntimeError, match="Simulated ledger write failure"):
        await credit_service.apply_advance_credit(
            db,
            bill_id,
            CreditApplicationRequest(idempotency_key="rb-apply-1", amount=Decimal("200.00"), reason="Fail mid-tx"),
        )
    assert to_decimal(db.bills.docs[0]["remaining_advance_credit"]) == Decimal("400.00")
    assert to_decimal(db.bills.docs[0]["approved_credit_applied"]) == Decimal("0.00")
    assert len(db.credit_transactions.docs) == 0

    # 2. Simulate OptimisticConcurrencyError on first attempt, succeeding on retry
    monkeypatch.setattr(db.credit_transactions, "insert_one", orig_insert)
    orig_upd = db.bills.update_one
    calls = 0

    async def conflict_once(query, update, session=None):
        nonlocal calls
        calls += 1
        if calls == 1:
            return type("Res", (), {"matched_count": 0})()
        return await orig_upd(query, update, session=session)

    monkeypatch.setattr(db.bills, "update_one", conflict_once)
    ok = await credit_service.apply_advance_credit(
        db,
        bill_id,
        CreditApplicationRequest(idempotency_key="retry-apply-1", amount=Decimal("150.00"), reason="Retry ok"),
    )
    assert calls == 2
    assert ok["applied_amount"] == "150.00"
    assert to_decimal(db.bills.docs[0]["remaining_advance_credit"]) == Decimal("250.00")

    # 3. Simulate failure during reversal -> full rollback
    monkeypatch.setattr(db.credit_transactions, "insert_one", fail_insert)
    with pytest.raises(RuntimeError, match="Simulated ledger write failure"):
        await credit_service.reverse_advance_credit(
            db,
            ok["transaction_id"],
            CreditReversalRequest(idempotency_key="rb-rev-1", reason="Fail rev"),
        )
    assert to_decimal(db.bills.docs[0]["remaining_advance_credit"]) == Decimal("250.00")
    assert to_decimal(db.bills.docs[0]["approved_credit_applied"]) == Decimal("150.00")
