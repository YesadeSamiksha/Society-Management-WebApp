import asyncio
from datetime import date, datetime, timezone
from decimal import Decimal
from bson import ObjectId
import pytest
from fastapi.testclient import TestClient

from app.core.security import get_current_admin
from app.db.decimal_utils import round_currency, to_decimal, to_decimal128
from app.main import app
from app.services import billing_service, reconciliation_service
from tests.test_phase1_financial_integrity import _FakeClient, _FakeCollection
from tests.test_phase2b_excel import _FakeExcelDB


class _FakeReconDB(_FakeExcelDB):
    def __init__(self):
        super().__init__()
        self.reconciliation_operations = _FakeCollection()


@pytest.fixture
def recon_client(monkeypatch):
    db = _FakeReconDB()
    client = _FakeClient()
    monkeypatch.setattr("app.api.v1.reconciliation.get_db", lambda: db)
    monkeypatch.setattr("app.api.v1.billing.get_db", lambda: db)
    monkeypatch.setattr("app.api.v1.summaries.get_db", lambda: db)
    monkeypatch.setattr("app.api.v1.payments.get_db", lambda: db)
    monkeypatch.setattr(reconciliation_service, "get_client", lambda: client)
    monkeypatch.setattr(billing_service, "get_client", lambda: client)
    app.dependency_overrides[get_current_admin] = lambda: "admin"
    tc = TestClient(app)
    yield tc, db
    app.dependency_overrides.clear()


def _seed_unreconciled_bill(db, principal="1000.00", interest="50.00", current="800.00", payments_spec=None):
    flat_oid = ObjectId()
    bill_oid = ObjectId()
    res_oid = ObjectId()
    now = datetime.now(timezone.utc)
    db.flats.docs.append({"_id": flat_oid, "flat_number": "Z-990", "status": "occupied", "created_at": now})
    db.residents.docs.append({"_id": res_oid, "flat_id": flat_oid, "full_name": "SYNTHETIC RECON RES", "is_active": True})

    total = Decimal(principal) + Decimal(interest) + Decimal(current)
    specs = payments_spec or [("500.00", False, "HIST-990")]
    raw_paid = sum((Decimal(s[0]) for s in specs), Decimal("0.00"))

    db.bills.docs.append({
        "_id": bill_oid,
        "bill_number": "2601990",
        "flat_id": flat_oid,
        "resident_id": res_oid,
        "period_year": 2026,
        "period_month": 1,
        "bill_month_label": "January 26",
        "bill_date": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "line_items": [{"code": "maintenance_charges", "description": "Maintenance Charges", "amount": to_decimal128(current)}],
        "previous_outstanding_principal": to_decimal128(principal),
        "current_charges": to_decimal128(current),
        "imported_historical_interest": to_decimal128(interest),
        "accumulated_interest": to_decimal128(interest),
        "total_accrued_interest": to_decimal128("0.00"),
        "total_payable": to_decimal128(total),
        "paid_principal": to_decimal128("0.00"),
        "paid_interest": to_decimal128("0.00"),
        "paid_current_charges": to_decimal128("0.00"),
        "paid_amount": to_decimal128(raw_paid),
        "unallocated_paid_amount": to_decimal128(raw_paid),
        "balance_due": None,
        "balance_reconciled": False,
        "distribution_status": "undistributed",
        "distribution_date": None,
        "due_date": None,
        "interest_accrual_start_date": None,
        "status": "unreconciled_historical",
        "version": 1,
        "generated_at": now,
    })

    pay_ids = []
    for amt, is_dup, rcpt in specs:
        p_oid = ObjectId()
        pay_ids.append(str(p_oid))
        db.payments.docs.append({
            "_id": p_oid,
            "entry_type": "historical_import",
            "flat_id": flat_oid,
            "bill_id": bill_oid,
            "effective_payment_date": datetime(2026, 1, 10, tzinfo=timezone.utc),
            "recorded_at": now,
            "amount": to_decimal128(amt),
            "payment_mode": "NEFT",
            "reference_number": f"REF-{rcpt}",
            "remarks": "Historical import",
            "allocation_mode": "UNALLOCATED_HISTORICAL",
            "allocation_status": "unallocated",
            "possible_duplicate": is_dup,
            "duplicate_review_status": "pending_review" if is_dup else "not_applicable",
            "needs_admin_review": True,
            "policy_version": 0,
            "receipt_number": rcpt,
        })
        db.receipts.docs.append({
            "_id": ObjectId(),
            "receipt_number": rcpt,
            "payment_id": p_oid,
            "flat_id": flat_oid,
            "bill_id": bill_oid,
            "issued_date": datetime(2026, 1, 10, tzinfo=timezone.utc),
            "amount": to_decimal128(amt),
            "is_historical_unallocated": True,
        })
    return str(bill_oid), pay_ids


def test_unauthorized_reconciliation_endpoints_rejected():
    app.dependency_overrides.clear()
    tc = TestClient(app, raise_server_exceptions=False)
    pid = str(ObjectId())
    assert tc.get("/api/v1/reconciliation/pending").status_code == 401
    assert tc.post(f"/api/v1/reconciliation/payments/{pid}/resolve-duplicate", json={}).status_code == 401
    assert tc.post(f"/api/v1/reconciliation/payments/{pid}/allocate", json={}).status_code == 401


def test_single_payment_reconciliation_summary_distribution_and_interest(recon_client):
    tc, db = recon_client
    bill_id, [pay_id] = _seed_unreconciled_bill(db, principal="1000.00", interest="50.00", current="800.00", payments_spec=[("550.00", False, "H-1")])

    # Before reconciliation: excluded from summary
    s_before = tc.get("/api/v1/summaries/overview").json()
    assert s_before["unreconciled_bills"] == 1
    assert s_before["total_amount_due"] == "0.00"

    # Negative & overpayment rejected
    assert tc.post(
        f"/api/v1/reconciliation/payments/{pay_id}/allocate",
        json={"idempotency_key": "neg-rec-1", "reason": "Test", "manual_allocation": {"principal_amount": "-10.00", "interest_amount": "560.00", "current_charges_amount": "0.00"}},
    ).status_code == 422
    assert tc.post(
        f"/api/v1/reconciliation/payments/{pay_id}/allocate",
        json={"idempotency_key": "over-rec-1", "reason": "Test", "manual_allocation": {"principal_amount": "0.00", "interest_amount": "100.00", "current_charges_amount": "450.00"}},
    ).status_code == 400

    # Valid allocation: 200 principal, 50 interest, 300 current = 550
    payload = {
        "idempotency_key": "recon-ok-key-1",
        "reason": "Verified from society register",
        "manual_allocation": {"principal_amount": "200.00", "interest_amount": "50.00", "current_charges_amount": "300.00"},
    }
    r1 = tc.post(f"/api/v1/reconciliation/payments/{pay_id}/allocate", json=payload)
    assert r1.status_code == 200
    assert r1.json()["balance_reconciled"] is True
    assert r1.json()["balance_due"] == "1300.00"  # 800 principal + 0 interest + 500 current

    # Idempotent replay & 409 conflict
    r1_dup = tc.post(f"/api/v1/reconciliation/payments/{pay_id}/allocate", json=payload)
    assert r1_dup.status_code == 200
    assert r1_dup.json() == r1.json()
    assert tc.post(
        f"/api/v1/reconciliation/payments/{pay_id}/allocate",
        json=dict(payload, reason="Different reason"),
    ).status_code == 409

    # Remains undistributed until distribution_date is recorded
    bill_doc = db.bills.docs[0]
    assert bill_doc["distribution_status"] == "undistributed"
    assert to_decimal(bill_doc["imported_historical_interest"]) == Decimal("50.00")

    # Summary now includes reconciled balance
    s_after = tc.get("/api/v1/summaries/overview").json()
    assert s_after["unreconciled_bills"] == 0
    assert s_after["outstanding_principal"] == "800.00"
    assert s_after["total_amount_due"] == "1300.00"

    # Distribute on 15 Jul -> interest accrues on 800.00 principal starting 15 Aug
    tc.post("/api/v1/billing/distributions", json={"bill_ids": [bill_id], "distribution_date": "2026-07-15"})
    acc = tc.post("/api/v1/billing/interest/accrue?as_of_date=2026-09-13").json()
    # 800 * 0.12 * 30 / 360 = 8.00
    assert acc["total_interest_posted"] == "8.00"


def test_multiple_payments_partial_reconciliation_and_duplicate_void_or_confirm(recon_client):
    tc, db = recon_client
    bill_id, [p1, p2, p3] = _seed_unreconciled_bill(
        db,
        principal="1000.00",
        interest="50.00",
        current="800.00",
        payments_spec=[("400.00", False, "H-1"), ("400.00", True, "H-1-DUP"), ("200.00", True, "H-2-CONF")],
    )

    # Allocate p1 -> bill MUST remain unreconciled (p2 & p3 still pending)
    res1 = tc.post(
        f"/api/v1/reconciliation/payments/{p1}/allocate",
        json={"idempotency_key": "multi-p1", "reason": "First payment", "manual_allocation": {"principal_amount": "400.00", "interest_amount": "0.00", "current_charges_amount": "0.00"}},
    )
    assert res1.status_code == 200
    assert res1.json()["balance_reconciled"] is False
    assert res1.json()["balance_due"] is None

    # Cannot allocate p2 before resolving suspected duplicate
    assert tc.post(
        f"/api/v1/reconciliation/payments/{p2}/allocate",
        json={"idempotency_key": "multi-p2-block", "reason": "Try", "manual_allocation": {"principal_amount": "400.00", "interest_amount": "0.00", "current_charges_amount": "0.00"}},
    ).status_code == 400

    # Void p2 as duplicate -> bill still unreconciled (p3 pending)
    v2 = tc.post(
        f"/api/v1/reconciliation/payments/{p2}/resolve-duplicate",
        json={"idempotency_key": "void-p2-001", "decision": "void_duplicate", "reason": "Duplicate row in Excel"},
    )
    assert v2.status_code == 200
    assert v2.json()["allocation_status"] == "voided_duplicate"
    assert v2.json()["balance_reconciled"] is False

    # Confirm p3 as valid -> still unallocated until allocated
    c3 = tc.post(
        f"/api/v1/reconciliation/payments/{p3}/resolve-duplicate",
        json={"idempotency_key": "conf-p3-001", "decision": "confirm_valid", "reason": "Separate NEFT transfer"},
    )
    assert c3.status_code == 200
    assert c3.json()["balance_reconciled"] is False

    # Allocate p3 -> now all payments resolved! Bill completes reconciliation
    res3 = tc.post(
        f"/api/v1/reconciliation/payments/{p3}/allocate",
        json={"idempotency_key": "multi-p3", "reason": "Second valid payment", "manual_allocation": {"principal_amount": "100.00", "interest_amount": "50.00", "current_charges_amount": "50.00"}},
    )
    assert res3.status_code == 200
    assert res3.json()["balance_reconciled"] is True
    # 1850 - (400 + 200) = 1250.00 (voided p2 excluded!)
    assert res3.json()["balance_due"] == "1250.00"
    assert to_decimal(db.bills.docs[0]["paid_amount"]) == Decimal("600.00")
    # Original voided payment & receipt preserved
    assert len(db.payments.docs) == 3
    assert len(db.receipts.docs) == 3
