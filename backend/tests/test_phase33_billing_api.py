from datetime import date
import pytest
from fastapi.testclient import TestClient

from app.core.security import get_current_admin
from app.main import app
from app.services import billing_service
from tests.test_phase1_financial_integrity import _FakeClient
from tests.test_phase2b_excel import _FakeExcelDB


@pytest.fixture
def billing_client(monkeypatch):
    db = _FakeExcelDB()
    client = _FakeClient()
    monkeypatch.setattr("app.api.v1.billing.get_db", lambda: db)
    monkeypatch.setattr("app.api.v1.flats.get_db", lambda: db)
    monkeypatch.setattr(billing_service, "get_client", lambda: client)
    app.dependency_overrides[get_current_admin] = lambda: "admin"
    tc = TestClient(app)
    yield tc, db
    app.dependency_overrides.clear()


def test_unauthorized_billing_endpoints_rejected():
    app.dependency_overrides.clear()
    tc = TestClient(app, raise_server_exceptions=False)
    assert tc.get("/api/v1/billing/bills").status_code == 401
    assert tc.post("/api/v1/billing/bills/bulk-generate", json={}).status_code == 401
    assert tc.post("/api/v1/billing/distributions", json={}).status_code == 401


def test_bulk_bill_generation_duplicate_prevention_distribution_and_download(billing_client):
    tc, _ = billing_client
    f1 = tc.post("/api/v1/flats", json={"flat_number": "Z-401", "unit_area_sqft": "650.00"}).json()["id"]
    tc.post("/api/v1/residents", json={"flat_id": f1, "full_name": "SYNTHETIC RESIDENT BILL"})

    payload = {
        "period_year": 2027,
        "period_month": 2,
        "bill_date": "2027-02-01",
        "flat_ids": [f1],
        "line_items": [
            {"code": "maintenance_charges", "description": "Maintenance Charges", "amount": "750.00"},
            {"code": "sinking_fund", "description": "Sinking Fund", "amount": "130.00"},
        ],
    }
    r1 = tc.post("/api/v1/billing/bills/bulk-generate", json=payload)
    assert r1.status_code == 201
    assert r1.json()["generated_count"] == 1
    bill_id = r1.json()["bill_ids"][0]

    # Duplicate bulk generation skips existing flat+period
    r2 = tc.post("/api/v1/billing/bills/bulk-generate", json=payload)
    assert r2.status_code == 201
    assert r2.json()["generated_count"] == 0
    assert r2.json()["skipped_count"] == 1

    # Generated bill starts undistributed
    bills = tc.get("/api/v1/billing/bills").json()
    assert len(bills) == 1
    assert bills[0]["distribution_status"] == "undistributed"
    assert bills[0]["flat_number"] == "Z-401"
    assert bills[0]["resident_name"] == "SYNTHETIC RESIDENT BILL"
    assert bills[0]["total_payable"] == "880.00"

    # Record distribution date (15 July -> 14 Aug due -> 15 Aug accrual start)
    dist = tc.post(
        "/api/v1/billing/distributions",
        json={"bill_ids": [bill_id], "distribution_date": "2026-07-15"},
    )
    assert dist.status_code == 200
    assert dist.json()["distributed_count"] == 1

    bills_after = tc.get("/api/v1/billing/bills").json()
    assert bills_after[0]["distribution_status"] == "distributed"
    assert bills_after[0]["due_date"] == "2026-08-14"
    assert bills_after[0]["interest_accrual_start_date"] == "2026-08-15"

    # Duplicate distribution blocked
    dup_dist = tc.post(
        "/api/v1/billing/distributions",
        json={"bill_ids": [bill_id], "distribution_date": "2026-07-16"},
    )
    assert dup_dist.status_code == 400

    # Download DOCX bill
    dl = tc.get(f"/api/v1/billing/bills/{bill_id}/download?format=docx")
    assert dl.status_code == 200
    assert "wordprocessingml" in dl.headers["content-type"]
    assert len(dl.content) > 1000


def test_interest_starts_day_after_deadline_and_duplicate_distribution_preserves_original(billing_client):
    tc, db = billing_client
    f1 = tc.post("/api/v1/flats", json={"flat_number": "Z-501", "unit_area_sqft": "650.00"}).json()["id"]
    tc.post("/api/v1/residents", json={"flat_id": f1, "full_name": "SYNTHETIC RESIDENT DUE"})

    b_resp = tc.post(
        "/api/v1/billing/bills",
        json={
            "flat_id": f1,
            "period_year": 2026,
            "period_month": 7,
            "bill_date": "2026-07-01",
            "previous_outstanding_principal": "10000.00",
            "line_items": [
                {"code": "maintenance_charges", "description": "Maintenance Charges", "amount": "750.00"},
            ],
        },
    )
    assert b_resp.status_code == 201
    bill = b_resp.json()
    assert bill["distribution_status"] == "undistributed"
    assert bill["distribution_date"] is None

    # Record distribution on 15 July -> deadline 14 Aug, interest start 15 Aug
    d1 = tc.post(
        "/api/v1/billing/distributions",
        json={"bill_ids": [bill["id"]], "distribution_date": "2026-07-15"},
    )
    assert d1.status_code == 200

    # Duplicate distribution must fail and NOT overwrite 2026-07-15
    d2 = tc.post(
        "/api/v1/billing/distributions",
        json={"bill_ids": [bill["id"]], "distribution_date": "2026-07-20"},
    )
    assert d2.status_code == 400
    assert len(db.bill_distributions.docs) == 1
    assert tc.get("/api/v1/billing/bills").json()[0]["distribution_date"] == "2026-07-15"

    # On deadline (14 Aug): 0 interest posted
    acc_before = tc.post("/api/v1/billing/interest/accrue?as_of_date=2026-08-14")
    assert acc_before.status_code == 200
    assert acc_before.json()["posted_bills"] == 0

    # Day after deadline (15 Aug): 1 day interest posted (10000 * 0.12 / 360 = 3.33)
    acc_after = tc.post("/api/v1/billing/interest/accrue?as_of_date=2026-08-15")
    assert acc_after.status_code == 200
    assert acc_after.json()["posted_bills"] == 1
    assert acc_after.json()["total_interest_posted"] == "3.33"


def test_pdf_download_and_search_filters_and_unreconciled_listing(billing_client, monkeypatch):
    import hashlib
    from pathlib import Path
    from bson import ObjectId
    from datetime import datetime, timezone
    from app.db.decimal_utils import to_decimal128

    tc, db = billing_client
    tpl_path = Path(__file__).resolve().parents[1] / "templates" / "Invoice Bill Format_Final.docx"
    orig_hash = hashlib.sha256(tpl_path.read_bytes()).hexdigest()

    f1 = tc.post("/api/v1/flats", json={"flat_number": "Z-601", "unit_area_sqft": "650.00"}).json()["id"]
    b_id = tc.post(
        "/api/v1/billing/bills",
        json={
            "flat_id": f1,
            "period_year": 2027,
            "period_month": 3,
            "bill_date": "2027-03-01",
            "line_items": [{"code": "maintenance_charges", "description": "Maintenance Charges", "amount": "750.00"}],
        },
    ).json()["id"]

    # Seed an unreconciled historical bill
    db.bills.docs.append({
        "_id": ObjectId(),
        "bill_number": "2601999",
        "flat_id": ObjectId(f1),
        "resident_id": None,
        "period_year": 2026,
        "period_month": 1,
        "bill_month_label": "January 26",
        "bill_date": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "line_items": [],
        "previous_outstanding_principal": to_decimal128("1000.00"),
        "current_charges": to_decimal128("750.00"),
        "accumulated_interest": to_decimal128("0.00"),
        "total_payable": to_decimal128("1750.00"),
        "paid_amount": to_decimal128("500.00"),
        "balance_due": None,
        "balance_reconciled": False,
        "distribution_status": "undistributed",
        "status": "unreconciled_historical",
        "generated_at": datetime.now(timezone.utc),
    })

    # Period & search filters
    march_bills = tc.get("/api/v1/billing/bills?period_year=2027&period_month=3&search=Z-601").json()
    assert len(march_bills) == 1
    assert len(tc.get("/api/v1/billing/bills?search=NONEXISTENT").json()) == 0

    unrec = tc.get("/api/v1/billing/bills?status=unreconciled_historical").json()
    assert len(unrec) == 1
    assert unrec[0]["balance_due"] is None
    assert unrec[0]["balance_reconciled"] is False

    # PDF download returns 503 when LibreOffice is absent
    pdf_unavail = tc.get(f"/api/v1/billing/bills/{b_id}/download?format=pdf")
    assert pdf_unavail.status_code == 503

    # PDF download returns 200 with application/pdf when LibreOffice conversion succeeds
    monkeypatch.setattr("app.services.billing_service.convert_docx_bytes_to_pdf", lambda _: b"%PDF-1.4\n%synthetic\n")
    pdf_ok = tc.get(f"/api/v1/billing/bills/{b_id}/download?format=pdf")
    assert pdf_ok.status_code == 200
    assert pdf_ok.headers["content-type"] == "application/pdf"
    assert pdf_ok.content.startswith(b"%PDF-1.4")

    # Original Word template unchanged
    assert hashlib.sha256(tpl_path.read_bytes()).hexdigest() == orig_hash
