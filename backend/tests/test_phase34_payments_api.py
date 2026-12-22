import pytest
from bson import ObjectId
from fastapi.testclient import TestClient

from app.core.security import get_current_admin
from app.main import app
from app.services import billing_service, payment_service
from tests.test_phase1_financial_integrity import _FakeClient
from tests.test_phase2b_excel import _FakeExcelDB


@pytest.fixture
def payments_client(monkeypatch):
    db = _FakeExcelDB()
    db.billing_settings.docs.append({
        "code": "default",
        "allocation_mode": "MANUAL",
        "policy_version": 1,
    })
    client = _FakeClient()
    monkeypatch.setattr("app.api.v1.payments.get_db", lambda: db)
    monkeypatch.setattr("app.api.v1.billing.get_db", lambda: db)
    monkeypatch.setattr("app.api.v1.flats.get_db", lambda: db)
    monkeypatch.setattr(payment_service, "get_client", lambda: client)
    monkeypatch.setattr(billing_service, "get_client", lambda: client)
    app.dependency_overrides[get_current_admin] = lambda: "admin"
    tc = TestClient(app)
    yield tc, db
    app.dependency_overrides.clear()


def test_unauthorized_payments_endpoints_rejected():
    app.dependency_overrides.clear()
    tc = TestClient(app, raise_server_exceptions=False)
    fid = str(ObjectId())
    assert tc.get("/api/v1/payments").status_code == 401
    assert tc.get(f"/api/v1/payments/{fid}").status_code == 401
    assert tc.post("/api/v1/payments", json={}).status_code == 401
    assert tc.post(f"/api/v1/payments/{fid}/reverse", json={}).status_code == 401
    assert tc.get(f"/api/v1/payments/{fid}/receipt/download").status_code == 401


def test_payment_validation_idempotency_receipt_and_reversal(payments_client):
    tc, db = payments_client
    f_id = tc.post("/api/v1/flats", json={"flat_number": "Z-710", "unit_area_sqft": "650.00"}).json()["id"]
    tc.post("/api/v1/residents", json={"flat_id": f_id, "full_name": "SYNTHETIC PAYER"})
    b_id = tc.post(
        "/api/v1/billing/bills",
        json={
            "flat_id": f_id,
            "period_year": 2026,
            "period_month": 7,
            "bill_date": "2026-07-01",
            "previous_outstanding_principal": "10000.00",
            "line_items": [{"code": "maintenance_charges", "description": "Maintenance Charges", "amount": "750.00"}],
        },
    ).json()["id"]

    # Distribute 15 July & accrue interest through 13 Sep (30 days = 100.00)
    tc.post("/api/v1/billing/distributions", json={"bill_ids": [b_id], "distribution_date": "2026-07-15"})
    tc.post("/api/v1/billing/interest/accrue?as_of_date=2026-09-13")

    # Negative allocation rejected (422)
    neg = tc.post(
        "/api/v1/payments",
        json={
            "idempotency_key": "neg-alloc-key-1",
            "flat_id": f_id,
            "bill_id": b_id,
            "effective_payment_date": "2026-08-25",
            "amount": "1000.00",
            "payment_mode": "NEFT",
            "manual_allocation": {"principal_amount": "-100.00", "interest_amount": "1100.00", "current_charges_amount": "0.00"},
        },
    )
    assert neg.status_code == 422

    # Exact-sum mismatch rejected (400)
    mismatch = tc.post(
        "/api/v1/payments",
        json={
            "idempotency_key": "mismatch-key-1",
            "flat_id": f_id,
            "bill_id": b_id,
            "effective_payment_date": "2026-08-25",
            "amount": "1000.00",
            "payment_mode": "NEFT",
            "manual_allocation": {"principal_amount": "500.00", "interest_amount": "0.00", "current_charges_amount": "0.00"},
        },
    )
    assert mismatch.status_code == 400

    # Exceeding component rejected (400)
    exceed = tc.post(
        "/api/v1/payments",
        json={
            "idempotency_key": "exceed-key-1",
            "flat_id": f_id,
            "bill_id": b_id,
            "effective_payment_date": "2026-08-25",
            "amount": "900.00",
            "payment_mode": "NEFT",
            "manual_allocation": {"principal_amount": "0.00", "interest_amount": "0.00", "current_charges_amount": "900.00"},
        },
    )
    assert exceed.status_code == 400

    # Valid backdated payment on 2026-08-25 (4000 principal + 500 current)
    valid_payload = {
        "idempotency_key": "valid-pay-key-001",
        "flat_id": f_id,
        "bill_id": b_id,
        "effective_payment_date": "2026-08-25",
        "amount": "4500.00",
        "payment_mode": "NEFT",
        "reference_number": "UTR-SYNTH-710",
        "remarks": "Synthetic backdated payment",
        "manual_allocation": {
            "principal_amount": "4000.00",
            "interest_amount": "0.00",
            "current_charges_amount": "500.00",
        },
    }
    p1 = tc.post("/api/v1/payments", json=valid_payload)
    assert p1.status_code == 201
    pay_id = p1.json()["id"]
    rcpt_no = p1.json()["receipt_number"]

    # Idempotent replay returns same receipt without duplicate
    p1_dup = tc.post("/api/v1/payments", json=valid_payload)
    assert p1_dup.status_code == 201
    assert p1_dup.json()["receipt_number"] == rcpt_no

    # Different payload with same idempotency_key -> 409
    diff_payload = dict(valid_payload, amount="4600.00")
    p1_conflict = tc.post("/api/v1/payments", json=diff_payload)
    assert p1_conflict.status_code == 409

    # Payment detail & receipt DOCX download
    detail = tc.get(f"/api/v1/payments/{pay_id}").json()
    assert detail["effective_payment_date"] == "2026-08-25"
    assert detail["recorded_at"] is not None
    assert len(detail["allocations"]) == 2
    dl = tc.get(f"/api/v1/payments/{pay_id}/receipt/download?format=docx")
    assert dl.status_code == 200
    assert "wordprocessingml" in dl.headers["content-type"]

    # Reversal preserves original payment & prevents double reversal
    rev = tc.post(
        f"/api/v1/payments/{pay_id}/reverse",
        json={"idempotency_key": "rev-pay-key-001", "reason": "Entered on wrong date"},
    )
    assert rev.status_code == 201
    assert rev.json()["reverses_payment_id"] == pay_id

    rev2 = tc.post(
        f"/api/v1/payments/{pay_id}/reverse",
        json={"idempotency_key": "rev-pay-key-002", "reason": "Second attempt"},
    )
    assert rev2.status_code == 400
    assert len(tc.get("/api/v1/payments").json()) == 2


def test_decimal_paise_edge_cases_sequential_payment_and_reversal_restoration(payments_client):
    tc, db = payments_client
    f_id = tc.post("/api/v1/flats", json={"flat_number": "Z-720", "unit_area_sqft": "650.00"}).json()["id"]
    tc.post("/api/v1/residents", json={"flat_id": f_id, "full_name": "SYNTHETIC DECIMAL PAYER"})
    b_id = tc.post(
        "/api/v1/billing/bills",
        json={
            "flat_id": f_id,
            "period_year": 2026,
            "period_month": 7,
            "bill_date": "2026-07-01",
            "previous_outstanding_principal": "2000.00",
            "line_items": [{"code": "maintenance_charges", "description": "Maintenance Charges", "amount": "750.00"}],
        },
    ).json()["id"]

    tc.post("/api/v1/billing/distributions", json={"bill_ids": [b_id], "distribution_date": "2026-07-15"})
    # Accrue 15 days on 2000 = 10.00 interest
    tc.post("/api/v1/billing/interest/accrue?as_of_date=2026-08-29")

    # Decimal edge cases: 999.99 + 0.01 + 100.50 = 1100.50
    p1 = tc.post(
        "/api/v1/payments",
        json={
            "idempotency_key": "dec-edge-key-1",
            "flat_id": f_id,
            "bill_id": b_id,
            "effective_payment_date": "2026-08-30",
            "amount": "1100.50",
            "payment_mode": "GPAY",
            "manual_allocation": {
                "principal_amount": "999.99",
                "interest_amount": "0.01",
                "current_charges_amount": "100.50",
            },
        },
    )
    assert p1.status_code == 201
    p1_id = p1.json()["id"]

    # Next payment form fetches updated backend balances
    bill_after = tc.get("/api/v1/billing/bills").json()[0]
    assert bill_after["previous_outstanding_principal"] == "1000.01"
    assert bill_after["accumulated_interest"] == "9.99"
    assert bill_after["unpaid_current_charges"] == "649.50"

    # Cannot allocate old 750.00 current charges again
    over_alloc = tc.post(
        "/api/v1/payments",
        json={
            "idempotency_key": "dec-edge-key-2",
            "flat_id": f_id,
            "bill_id": b_id,
            "effective_payment_date": "2026-08-31",
            "amount": "750.00",
            "payment_mode": "CASH",
            "manual_allocation": {
                "principal_amount": "0.00",
                "interest_amount": "0.00",
                "current_charges_amount": "750.00",
            },
        },
    )
    assert over_alloc.status_code == 400

    # Blank / short reversal reason rejected (422)
    bad_rev = tc.post(
        f"/api/v1/payments/{p1_id}/reverse",
        json={"idempotency_key": "bad-rev-reason-1", "reason": "ab"},
    )
    assert bad_rev.status_code == 422

    # Valid reversal restores all 3 components and preserves original receipt
    ok_rev = tc.post(
        f"/api/v1/payments/{p1_id}/reverse",
        json={"idempotency_key": "ok-rev-reason-1", "reason": "Incorrect GPAY entry"},
    )
    assert ok_rev.status_code == 201

    bill_restored = tc.get("/api/v1/billing/bills").json()[0]
    assert bill_restored["previous_outstanding_principal"] == "2000.00"
    assert bill_restored["accumulated_interest"] == "10.00"
    assert bill_restored["unpaid_current_charges"] == "750.00"

    # Original receipt DOCX still downloadable and intact
    rcpt_dl = tc.get(f"/api/v1/payments/{p1_id}/receipt/download?format=docx")
    assert rcpt_dl.status_code == 200
