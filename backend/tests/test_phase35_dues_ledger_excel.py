import io
import pytest
from bson import ObjectId
from fastapi.testclient import TestClient

from app.core.security import get_current_admin
from app.main import app
from app.services import billing_service, excel_service, payment_service
from tests.test_phase1_financial_integrity import _FakeClient
from tests.test_phase2b_excel import _FakeExcelDB, _build_synthetic_xlsx, _valid_row


@pytest.fixture
def phase35_client(monkeypatch):
    db = _FakeExcelDB()
    db.billing_settings.docs.append({
        "code": "default",
        "allocation_mode": "MANUAL",
        "policy_version": 1,
    })
    client = _FakeClient()
    monkeypatch.setattr("app.api.v1.billing.get_db", lambda: db)
    monkeypatch.setattr("app.api.v1.flats.get_db", lambda: db)
    monkeypatch.setattr("app.api.v1.payments.get_db", lambda: db)
    monkeypatch.setattr("app.api.v1.summaries.get_db", lambda: db)
    monkeypatch.setattr("app.api.v1.excel.get_db", lambda: db)
    monkeypatch.setattr(billing_service, "get_client", lambda: client)
    monkeypatch.setattr(payment_service, "get_client", lambda: client)
    monkeypatch.setattr(excel_service, "get_client", lambda: client)
    app.dependency_overrides[get_current_admin] = lambda: "admin"
    tc = TestClient(app)
    yield tc, db
    app.dependency_overrides.clear()


def test_unauthorized_dues_ledger_and_excel_rejected():
    app.dependency_overrides.clear()
    tc = TestClient(app, raise_server_exceptions=False)
    assert tc.get("/api/v1/summaries/overview").status_code == 401
    assert tc.get("/api/v1/billing/interest/ledger").status_code == 401
    assert tc.post("/api/v1/excel/inspect").status_code == 401
    assert tc.post(f"/api/v1/excel/import/{ObjectId()}").status_code == 401
    assert tc.get("/api/v1/excel/export?format=xlsm").status_code == 401


def test_outstanding_dues_and_interest_ledger_api(phase35_client):
    tc, _ = phase35_client
    f_id = tc.post("/api/v1/flats", json={"flat_number": "Z-810", "unit_area_sqft": "650.00"}).json()["id"]
    tc.post("/api/v1/residents", json={"flat_id": f_id, "full_name": "SYNTHETIC DUES RESIDENT"})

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

    # Undistributed bill has days_overdue == None
    bills_undist = tc.get("/api/v1/billing/bills").json()
    assert bills_undist[0]["days_overdue"] is None

    # Distribute 15 Jul & accrue through 13 Sep (30 days = 100.00)
    tc.post("/api/v1/billing/distributions", json={"bill_ids": [b_id], "distribution_date": "2026-07-15"})
    tc.post("/api/v1/billing/interest/accrue?as_of_date=2026-09-13")

    # Backdated partial payment on 25 Aug creates reconciliation entries
    tc.post(
        "/api/v1/payments",
        json={
            "idempotency_key": "p35-backdated-1",
            "flat_id": f_id,
            "bill_id": b_id,
            "effective_payment_date": "2026-08-25",
            "amount": "4000.00",
            "payment_mode": "NEFT",
            "manual_allocation": {"principal_amount": "4000.00", "interest_amount": "0.00", "current_charges_amount": "0.00"},
        },
    )

    ledger = tc.get("/api/v1/billing/interest/ledger").json()
    assert len(ledger) == 3
    entry_types = {e["entry_type"] for e in ledger}
    assert entry_types == {"accrual", "reconciliation_reversal", "reconciliation_recalculation"}
    assert ledger[0]["flat_number"] == "Z-810"
    assert ledger[0]["annual_rate"] == "0.12"
    assert "daily_interest_amount" in ledger[0]


def test_excel_inspect_pii_exclusion_commit_and_exports_via_api(phase35_client):
    tc, _ = phase35_client
    xlsx_bytes = _build_synthetic_xlsx([
        _valid_row(flat_no="Z/950", bill_no=2701950, paid=500),
        _valid_row(flat_no="Z/951", bill_no=2701951, grand=9999),  # invalid Grand Total
    ])
    resp = tc.post(
        "/api/v1/excel/inspect",
        files={"file": ("synthetic.xlsx", io.BytesIO(xlsx_bytes), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["valid_rows"] == 1
    assert body["error_rows"] == 1
    assert body["estimated_flats_count"] == 1
    assert body["estimated_residents_count"] == 1
    assert body["estimated_bills_count"] == 1
    assert body["estimated_historical_payments_count"] == 1
    # Zero PII in preview response
    raw_text = str(body)
    assert "SYNTHETIC RESIDENT" not in raw_text
    assert "9000000001" not in raw_text
    assert "synthetic@example.invalid" not in raw_text

    # Commit valid row
    comm = tc.post(f"/api/v1/excel/import/{body['batch_id']}", json={"on_duplicate": "skip"})
    assert comm.status_code == 200
    assert comm.json()["bills_created"] == 1
    assert comm.json()["payments_imported_unallocated"] == 1

    # Summary excludes unreconciled balance from total_amount_due
    summary = tc.get("/api/v1/summaries/overview").json()
    assert summary["unreconciled_bills"] == 1
    assert summary["total_amount_due"] == "0.00"

    # XLSM, XLSX, CSV authenticated downloads
    for fmt in ("xlsm", "xlsx", "csv"):
        dl = tc.get(f"/api/v1/excel/export?format={fmt}")
        assert dl.status_code == 200
        assert len(dl.content) > 0
        if fmt == "csv":
            assert "X-Export-Warnings" in dl.headers


def test_summary_totals_exclude_unreconciled_and_match_reconciled_bills(phase35_client):
    from datetime import datetime, timedelta, timezone
    from app.db.decimal_utils import to_decimal128

    tc, db = phase35_client
    f_id = ObjectId()
    db.flats.docs.append({"_id": f_id, "flat_number": "Z-888", "status": "occupied", "created_at": datetime.now(timezone.utc)})

    past_due = datetime.now(timezone.utc) - timedelta(days=5)
    future_due = datetime.now(timezone.utc) + timedelta(days=10)

    # 1. Paid bill
    db.bills.docs.append({
        "_id": ObjectId(), "bill_number": "B-PAID", "flat_id": f_id, "period_year": 2026, "period_month": 1,
        "bill_month_label": "Jan 26", "bill_date": datetime.now(timezone.utc), "line_items": [],
        "previous_outstanding_principal": to_decimal128("0.00"), "current_charges": to_decimal128("880.00"),
        "paid_current_charges": to_decimal128("880.00"), "accumulated_interest": to_decimal128("0.00"),
        "total_payable": to_decimal128("880.00"), "paid_amount": to_decimal128("880.00"),
        "balance_due": to_decimal128("0.00"), "balance_reconciled": True, "distribution_status": "distributed",
        "due_date": past_due, "status": "paid", "generated_at": datetime.now(timezone.utc),
    })
    # 2. Partially paid bill
    db.bills.docs.append({
        "_id": ObjectId(), "bill_number": "B-PART", "flat_id": f_id, "period_year": 2026, "period_month": 2,
        "bill_month_label": "Feb 26", "bill_date": datetime.now(timezone.utc), "line_items": [],
        "previous_outstanding_principal": to_decimal128("600.00"), "current_charges": to_decimal128("750.00"),
        "paid_current_charges": to_decimal128("450.00"), "accumulated_interest": to_decimal128("20.00"),
        "total_payable": to_decimal128("1370.00"), "paid_amount": to_decimal128("450.00"),
        "balance_due": to_decimal128("920.00"), "balance_reconciled": True, "distribution_status": "distributed",
        "due_date": future_due, "status": "partial", "generated_at": datetime.now(timezone.utc),
    })
    # 3. Overdue bill
    db.bills.docs.append({
        "_id": ObjectId(), "bill_number": "B-OVER", "flat_id": f_id, "period_year": 2026, "period_month": 3,
        "bill_month_label": "Mar 26", "bill_date": datetime.now(timezone.utc), "line_items": [],
        "previous_outstanding_principal": to_decimal128("1000.00"), "current_charges": to_decimal128("750.00"),
        "paid_current_charges": to_decimal128("0.00"), "accumulated_interest": to_decimal128("10.00"),
        "total_payable": to_decimal128("1760.00"), "paid_amount": to_decimal128("0.00"),
        "balance_due": to_decimal128("1760.00"), "balance_reconciled": True, "distribution_status": "distributed",
        "due_date": past_due, "status": "overdue", "generated_at": datetime.now(timezone.utc),
    })
    # 4. Undistributed bill
    db.bills.docs.append({
        "_id": ObjectId(), "bill_number": "B-UND", "flat_id": f_id, "period_year": 2026, "period_month": 4,
        "bill_month_label": "Apr 26", "bill_date": datetime.now(timezone.utc), "line_items": [],
        "previous_outstanding_principal": to_decimal128("0.00"), "current_charges": to_decimal128("880.00"),
        "paid_current_charges": to_decimal128("0.00"), "accumulated_interest": to_decimal128("0.00"),
        "total_payable": to_decimal128("880.00"), "paid_amount": to_decimal128("0.00"),
        "balance_due": to_decimal128("880.00"), "balance_reconciled": True, "distribution_status": "undistributed",
        "due_date": None, "status": "undistributed", "generated_at": datetime.now(timezone.utc),
    })
    # 5. Unreconciled historical bill (must NEVER be counted as 0 or in totals)
    db.bills.docs.append({
        "_id": ObjectId(), "bill_number": "B-UNREC", "flat_id": f_id, "period_year": 2026, "period_month": 5,
        "bill_month_label": "May 26", "bill_date": datetime.now(timezone.utc), "line_items": [],
        "previous_outstanding_principal": to_decimal128("1000.00"), "current_charges": to_decimal128("880.00"),
        "paid_current_charges": to_decimal128("0.00"), "accumulated_interest": to_decimal128("0.00"),
        "total_payable": to_decimal128("1880.00"), "paid_amount": to_decimal128("500.00"),
        "balance_due": None, "balance_reconciled": False, "distribution_status": "undistributed",
        "due_date": None, "status": "unreconciled_historical", "generated_at": datetime.now(timezone.utc),
    })

    summary = tc.get("/api/v1/summaries/overview").json()
    assert summary["outstanding_principal"] == "1600.00"
    assert summary["accumulated_interest"] == "30.00"
    assert summary["total_amount_due"] == "3560.00"
    assert summary["unreconciled_bills"] == 1
    assert summary["unreconciled_original_total"] == "1880.00"

    bills = {b["bill_number"]: b for b in tc.get("/api/v1/billing/bills").json()}
    assert bills["B-OVER"]["days_overdue"] >= 5
    assert bills["B-PAID"]["days_overdue"] is None
    assert bills["B-UND"]["days_overdue"] is None
    assert bills["B-UNREC"]["days_overdue"] is None
    assert bills["B-UNREC"]["balance_due"] is None


def test_csv_import_preserves_positional_mapping_and_financial_safeguards(phase35_client):
    import csv
    tc, db = phase35_client
    row = _valid_row(flat_no="Z/960", bill_no=2701960, paid=500)
    row[7] = "01-01-2027"
    row[19] = "10-01-2027"
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(excel_service._EXCEL_HEADERS_A_TO_AK)
    w.writerow(row)
    csv_bytes = buf.getvalue().encode("utf-8")

    resp = tc.post(
        "/api/v1/excel/inspect",
        files={"file": ("synthetic.csv", io.BytesIO(csv_bytes), "text/csv")},
    )
    assert resp.status_code == 200
    assert resp.json()["valid_rows"] == 1
    assert resp.json()["estimated_historical_payments_count"] == 1

    comm = tc.post(f"/api/v1/excel/import/{resp.json()['batch_id']}", json={"on_duplicate": "skip"})
    assert comm.status_code == 200
    assert comm.json()["payments_imported_unallocated"] == 1
    assert db.payments.docs[0]["allocation_mode"] == "UNALLOCATED_HISTORICAL"
