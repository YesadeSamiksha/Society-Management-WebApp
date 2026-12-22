import asyncio
import copy
from datetime import date, datetime, time, timezone
from decimal import Decimal
from bson import ObjectId
import pytest
from pymongo.errors import PyMongoError

from app.db.decimal_utils import round_currency, to_decimal, to_decimal128
from app.db.tx_utils import OptimisticConcurrencyError, run_in_transaction
from app.schemas.payment import ManualAllocationInput, PaymentCreateRequest, PaymentReversalRequest
from app.services import billing_service, payment_service
from app.services.payment_service import IdempotencyConflictError, record_payment, reverse_payment
from app.utils.amount_in_words import amount_in_words


def _utc_dt(d: date) -> datetime:
    return datetime.combine(d, time.min, tzinfo=timezone.utc)


class _InsertResult:
    def __init__(self, inserted_id):
        self.inserted_id = inserted_id


class _UpdateResult:
    def __init__(self, matched_count):
        self.matched_count = matched_count


class _FakeCursor:
    def __init__(self, docs):
        self._docs = docs

    def sort(self, *args, **kwargs):
        return self

    async def to_list(self, length=None):
        return [copy.deepcopy(d) for d in self._docs[:length]]


def _match(doc, query):
    for k, v in query.items():
        if k == "$ne":
            continue
        if isinstance(v, dict) and "$ne" in v:
            if doc.get(k) == v["$ne"]:
                return False
        elif doc.get(k) != v:
            return False
    return True


class _FakeCollection:
    def __init__(self):
        self.docs = []

    async def find_one(self, query, session=None):
        for d in self.docs:
            if _match(d, query):
                return copy.deepcopy(d)
        return None

    def find(self, query=None, session=None):
        q = query or {}
        return _FakeCursor([d for d in self.docs if _match(d, q)])

    async def distinct(self, field, query=None):
        q = query or {}
        seen = []
        for d in self.docs:
            if _match(d, q) and d.get(field) not in seen:
                seen.append(d.get(field))
        return seen

    async def count_documents(self, query=None):
        q = query or {}
        return sum(1 for d in self.docs if _match(d, q))

    async def insert_one(self, doc, session=None):
        new_doc = copy.deepcopy(doc)
        if "_id" not in new_doc:
            new_doc["_id"] = ObjectId()
        self.docs.append(new_doc)
        return _InsertResult(new_doc["_id"])

    async def update_one(self, query, update, session=None):
        for d in self.docs:
            if _match(d, query):
                for k, v in update.get("$set", {}).items():
                    d[k] = copy.deepcopy(v)
                for k, v in update.get("$inc", {}).items():
                    d[k] = d.get(k, 0) + v
                return _UpdateResult(1)
        return _UpdateResult(0)

    async def find_one_and_update(self, query, update, upsert=False, return_document=None, session=None):
        for d in self.docs:
            if _match(d, query):
                for k, v in update.get("$set", {}).items():
                    d[k] = copy.deepcopy(v)
                for k, v in update.get("$inc", {}).items():
                    d[k] = d.get(k, 0) + v
                return copy.deepcopy(d)
        if upsert:
            new_doc = copy.deepcopy(query)
            for k, v in update.get("$set", {}).items():
                new_doc[k] = copy.deepcopy(v)
            for k, v in update.get("$inc", {}).items():
                new_doc[k] = v
            self.docs.append(new_doc)
            return copy.deepcopy(new_doc)
        return None


class _FakeSession:
    def __init__(self):
        self.commit_calls = 0
        self.abort_calls = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    def start_transaction(self):
        return self

    def commit_transaction(self):
        self.commit_calls += 1

    def abort_transaction(self):
        self.abort_calls += 1


class _FakeClient:
    async def start_session(self):
        return _FakeSession()


class _FakeDB:
    def __init__(self):
        self.billing_settings = _FakeCollection()
        self.counters = _FakeCollection()
        self.bills = _FakeCollection()
        self.interest_ledger = _FakeCollection()
        self.payments = _FakeCollection()
        self.payment_allocations = _FakeCollection()
        self.receipts = _FakeCollection()
        self.audit_logs = _FakeCollection()


@pytest.fixture
def fake_env(monkeypatch):
    db = _FakeDB()
    client = _FakeClient()
    monkeypatch.setattr(payment_service, "get_client", lambda: client)
    monkeypatch.setattr(billing_service, "get_client", lambda: client)
    db.billing_settings.docs.append({
        "code": "default",
        "allocation_mode": "MANUAL",
        "policy_version": 1,
    })
    return db, client


def _seed_bill(db, principal="10000.00", current="1000.00", dist_date=date(2026, 7, 15)):
    flat_id = ObjectId()
    bill_id = ObjectId()
    due_date = date(2026, 8, 14)
    start_date = date(2026, 8, 15)
    total = round_currency(Decimal(principal) + Decimal(current))
    db.bills.docs.append({
        "_id": bill_id,
        "bill_number": "2607001",
        "flat_id": flat_id,
        "previous_outstanding_principal": to_decimal128(principal),
        "current_charges": to_decimal128(current),
        "accumulated_interest": to_decimal128("0.00"),
        "total_accrued_interest": to_decimal128("0.00"),
        "total_payable": to_decimal128(total),
        "paid_principal": to_decimal128("0.00"),
        "paid_interest": to_decimal128("0.00"),
        "paid_current_charges": to_decimal128("0.00"),
        "paid_amount": to_decimal128("0.00"),
        "balance_due": to_decimal128(total),
        "original_amount_in_words": amount_in_words(total),
        "amount_in_words": amount_in_words(total),
        "distribution_status": "distributed",
        "distribution_date": _utc_dt(dist_date),
        "due_date": _utc_dt(due_date),
        "interest_accrual_start_date": _utc_dt(start_date),
        "last_interest_accrued_through_date": None,
        "status": "within_deadline",
        "version": 1,
    })
    return str(flat_id), str(bill_id)


async def test_1_backdated_payment_before_any_interest_posted(fake_env):
    db, _ = fake_env
    flat_id, bill_id = _seed_bill(db)
    req = PaymentCreateRequest(
        idempotency_key="pay-before-interest-001",
        flat_id=flat_id,
        bill_id=bill_id,
        effective_payment_date=date(2026, 8, 10),  # Before Aug 15 accrual start
        amount=Decimal("2000.00"),
        payment_mode="NEFT",
        manual_allocation=ManualAllocationInput(principal_amount=Decimal("2000.00")),
    )
    await record_payment(db, req)
    assert len(db.interest_ledger.docs) == 0
    bill = db.bills.docs[0]
    assert to_decimal(bill["previous_outstanding_principal"]) == Decimal("8000.00")
    assert to_decimal(bill["accumulated_interest"]) == Decimal("0.00")


async def test_2_and_3_and_10_backdated_payment_after_interest_posted_and_future_accrual(fake_env):
    db, _ = fake_env
    flat_id, bill_id = _seed_bill(db, principal="10000.00", current="0.00")

    # Post interest through Sep 13 (30 days = 100.00)
    await billing_service.accrue_interest_as_of(db, date(2026, 9, 13))
    assert len(db.interest_ledger.docs) == 1
    orig_ledger_snapshot = copy.deepcopy(db.interest_ledger.docs[0])

    # Backdated payment of 4000 to principal effective Aug 25
    req = PaymentCreateRequest(
        idempotency_key="pay-backdated-002",
        flat_id=flat_id,
        bill_id=bill_id,
        effective_payment_date=date(2026, 8, 25),
        amount=Decimal("4000.00"),
        payment_mode="UPI",
        manual_allocation=ManualAllocationInput(principal_amount=Decimal("4000.00")),
    )
    await record_payment(db, req)

    # Original ledger entry is completely untouched (Test 10)
    assert db.interest_ledger.docs[0] == orig_ledger_snapshot
    # 3 ledger entries total: original accrual + reconciliation_reversal + reconciliation_recalculation
    assert len(db.interest_ledger.docs) == 3
    assert db.interest_ledger.docs[1]["entry_type"] == "reconciliation_reversal"
    assert db.interest_ledger.docs[2]["entry_type"] == "reconciliation_recalculation"

    # Reconciled interest: 10d on 10,000 (33.3333...) + 20d on 6,000 (40.00) = 73.3333...
    bill = db.bills.docs[0]
    assert to_decimal(bill["previous_outstanding_principal"]) == Decimal("6000.00")
    assert round_currency(to_decimal(bill["accumulated_interest"])) == Decimal("73.33")

    # Test 3: Future accrual (Sep 14 - Sep 23 = 10 days) uses reduced 6,000 principal (20.00)
    await billing_service.accrue_interest_as_of(db, date(2026, 9, 23))
    assert round_currency(to_decimal(db.bills.docs[0]["accumulated_interest"])) == Decimal("93.33")


async def test_4_and_5_payment_idempotency(fake_env):
    db, _ = fake_env
    flat_id, bill_id = _seed_bill(db)
    req = PaymentCreateRequest(
        idempotency_key="idem-key-12345",
        flat_id=flat_id,
        bill_id=bill_id,
        effective_payment_date=date(2026, 8, 10),
        amount=Decimal("1000.00"),
        payment_mode="CASH",
        manual_allocation=ManualAllocationInput(principal_amount=Decimal("1000.00")),
    )
    r1 = await record_payment(db, req)
    r2 = await record_payment(db, req)
    assert r1["receipt_number"] == r2["receipt_number"]
    assert len(db.payments.docs) == 1
    assert len(db.receipts.docs) == 1

    # Test 5: Same key with different payload must be rejected
    bad_req = PaymentCreateRequest(
        idempotency_key="idem-key-12345",
        flat_id=flat_id,
        bill_id=bill_id,
        effective_payment_date=date(2026, 8, 10),
        amount=Decimal("1500.00"),
        payment_mode="CASH",
        manual_allocation=ManualAllocationInput(principal_amount=Decimal("1500.00")),
    )
    with pytest.raises(IdempotencyConflictError):
        await record_payment(db, bad_req)


async def test_6_concurrent_payment_attempts_unique_receipts(fake_env):
    db, _ = fake_env
    flat_id, bill_id = _seed_bill(db, principal="5000.00", current="0.00")

    req1 = PaymentCreateRequest(
        idempotency_key="concurrent-pay-1",
        flat_id=flat_id,
        bill_id=bill_id,
        effective_payment_date=date(2026, 8, 10),
        amount=Decimal("1000.00"),
        payment_mode="NEFT",
        manual_allocation=ManualAllocationInput(principal_amount=Decimal("1000.00")),
    )
    req2 = PaymentCreateRequest(
        idempotency_key="concurrent-pay-2",
        flat_id=flat_id,
        bill_id=bill_id,
        effective_payment_date=date(2026, 8, 11),
        amount=Decimal("1500.00"),
        payment_mode="UPI",
        manual_allocation=ManualAllocationInput(principal_amount=Decimal("1500.00")),
    )
    res1, res2 = await asyncio.gather(record_payment(db, req1), record_payment(db, req2))
    assert res1["receipt_number"] != res2["receipt_number"]
    assert {res1["receipt_number"], res2["receipt_number"]} == {"RCPT-2026-00001", "RCPT-2026-00002"}
    assert to_decimal(db.bills.docs[0]["previous_outstanding_principal"]) == Decimal("2500.00")


async def test_7_transaction_failure_and_retry(fake_env):
    _, client = fake_env
    attempts = 0

    class _TransientErr(PyMongoError):
        def has_error_label(self, label):
            return label == "TransientTransactionError"

    async def _flaky_tx(session):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise _TransientErr("simulated transient write conflict")
        return "ok"

    result = await run_in_transaction(client, _flaky_tx, max_retries=3)
    assert result == "ok"
    assert attempts == 2


async def test_8_and_9_sub_paise_full_interest_settlement_and_amount_in_words(fake_env):
    db, _ = fake_env
    flat_id, bill_id = _seed_bill(db, principal="10000.00", current="0.00")

    # 10 days on 10,000 = 33.3333333... (displayed 33.33)
    await billing_service.accrue_interest_as_of(db, date(2026, 8, 24))
    bill = db.bills.docs[0]
    assert bill["amount_in_words"] == "Ten Thousand Thirty Three Rupees and Thirty Three Paise Only"

    # Pay exact displayed interest 33.33
    req = PaymentCreateRequest(
        idempotency_key="settle-interest-subpaise",
        flat_id=flat_id,
        bill_id=bill_id,
        effective_payment_date=date(2026, 8, 25),
        amount=Decimal("33.33"),
        payment_mode="CASH",
        manual_allocation=ManualAllocationInput(interest_amount=Decimal("33.33")),
    )
    await record_payment(db, req)

    bill = db.bills.docs[0]
    assert to_decimal(bill["accumulated_interest"]) == Decimal("0")
    assert "rounding_residual" in db.payment_allocations.docs[0]
    assert to_decimal(bill["balance_due"]) == Decimal("10000.00")
    # Grand Total & amount_in_words remain 10,033.33 (never replaced by remaining balance_due)
    assert to_decimal(bill["total_payable"]) == Decimal("10033.33")
    assert bill["amount_in_words"] == "Ten Thousand Thirty Three Rupees and Thirty Three Paise Only"
    assert bill["original_amount_in_words"] == "Ten Thousand Rupees Only"


async def test_10_payment_reversal_preserves_historical_records(fake_env):
    db, _ = fake_env
    flat_id, bill_id = _seed_bill(db, principal="5000.00", current="0.00")
    req = PaymentCreateRequest(
        idempotency_key="pay-to-reverse-001",
        flat_id=flat_id,
        bill_id=bill_id,
        effective_payment_date=date(2026, 8, 10),
        amount=Decimal("1000.00"),
        payment_mode="CHEQUE",
        manual_allocation=ManualAllocationInput(principal_amount=Decimal("1000.00")),
    )
    p = await record_payment(db, req)
    rev = await reverse_payment(
        db,
        p["id"],
        PaymentReversalRequest(idempotency_key="rev-001-key", reason="Cheque bounced"),
        actor="admin",
    )
    assert rev["entry_type"] == "reversal"
    assert len(db.payments.docs) == 2
    assert len(db.payment_allocations.docs) == 2
    assert to_decimal(db.bills.docs[0]["previous_outstanding_principal"]) == Decimal("5000.00")
    assert db.audit_logs.docs[-1]["action"] == "payment.reversed"
    assert db.audit_logs.docs[-1]["metadata"]["reason"] == "Cheque bounced"


async def test_11_unknown_transaction_commit_result_retries_commit_only():
    fn_calls = 0
    commit_calls = 0

    class _UnknownCommitErr(PyMongoError):
        def has_error_label(self, label):
            return label == "UnknownTransactionCommitResult"

    class _CommitFlakySession(_FakeSession):
        def commit_transaction(self):
            nonlocal commit_calls
            commit_calls += 1
            if commit_calls == 1:
                raise _UnknownCommitErr("uncertain commit outcome")

    class _SingleSessionClient:
        async def start_session(self):
            return _CommitFlakySession()

    async def _op(session):
        nonlocal fn_calls
        fn_calls += 1
        return "committed"

    res = await run_in_transaction(_SingleSessionClient(), _op, max_retries=3)
    assert res == "committed"
    assert fn_calls == 1       # Transaction callback was NOT re-executed
    assert commit_calls == 2   # Only commit_transaction() was retried on the same session


async def test_12_payment_reversal_before_and_after_deadline(fake_env):
    db, _ = fake_env
    # Case A: Reversal BEFORE due date (Aug 14) -> status = within_deadline
    flat1, bill1 = _seed_bill(db, principal="5000.00", current="0.00")
    p1 = await record_payment(
        db,
        PaymentCreateRequest(
            idempotency_key="rev-before-deadline-p1",
            flat_id=flat1,
            bill_id=bill1,
            effective_payment_date=date(2026, 8, 10),
            amount=Decimal("5000.00"),
            payment_mode="CASH",
            manual_allocation=ManualAllocationInput(principal_amount=Decimal("5000.00")),
        ),
    )
    assert db.bills.docs[0]["status"] == "paid"
    await reverse_payment(
        db,
        p1["id"],
        PaymentReversalRequest(idempotency_key="rev-before-deadline-r1", reason="Data entry error"),
        as_of_date=date(2026, 8, 12),
    )
    assert db.bills.docs[0]["status"] == "within_deadline"

    # Case B: Reversal AFTER due date (Aug 14) -> status = overdue
    flat2, bill2 = _seed_bill(db, principal="5000.00", current="0.00")
    p2 = await record_payment(
        db,
        PaymentCreateRequest(
            idempotency_key="rev-after-deadline-p2",
            flat_id=flat2,
            bill_id=bill2,
            effective_payment_date=date(2026, 8, 10),
            amount=Decimal("5000.00"),
            payment_mode="CHEQUE",
            manual_allocation=ManualAllocationInput(principal_amount=Decimal("5000.00")),
        ),
    )
    await reverse_payment(
        db,
        p2["id"],
        PaymentReversalRequest(idempotency_key="rev-after-deadline-r2", reason="Cheque returned"),
        as_of_date=date(2026, 8, 20),
    )
    assert db.bills.docs[1]["status"] == "overdue"


async def test_13_partial_payment_preserves_grand_total_and_original_amount_in_words(fake_env):
    db, _ = fake_env
    flat_id, bill_id = _seed_bill(db, principal="1000.00", current="880.00")
    await record_payment(
        db,
        PaymentCreateRequest(
            idempotency_key="partial-words-test-1",
            flat_id=flat_id,
            bill_id=bill_id,
            effective_payment_date=date(2026, 8, 10),
            amount=Decimal("500.00"),
            payment_mode="UPI",
            manual_allocation=ManualAllocationInput(current_charges_amount=Decimal("500.00")),
        ),
    )
    bill = db.bills.docs[0]
    assert to_decimal(bill["balance_due"]) == Decimal("1380.00")
    assert to_decimal(bill["total_payable"]) == Decimal("1880.00")
    assert bill["amount_in_words"] == "One Thousand Eight Hundred Eighty Rupees Only"
    assert bill["original_amount_in_words"] == "One Thousand Eight Hundred Eighty Rupees Only"
