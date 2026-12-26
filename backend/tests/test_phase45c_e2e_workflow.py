from decimal import Decimal
import io
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.security import hash_password
from app.db import client as db_client_mod
from app.main import app
from app.services import billing_service, credit_service, excel_service, payment_service, reconciliation_service
from tests.test_phase1_financial_integrity import _FakeClient, _FakeCollection, _FakeCursor, _match
from tests.test_phase2b_excel import _FakeExcelDB, _build_synthetic_xlsx, _valid_row
from tests.test_phase44a_security_reliability import _RateLimitCollection


class _E2ECollection(_FakeCollection):
    @staticmethod
    def _matches_or(doc, query):
        if "$or" in query:
            rest = {k: v for k, v in query.items() if k != "$or"}
            return _match(doc, rest) and any(_match(doc, branch) for branch in query["$or"])
        return _match(doc, query)

    async def find_one(self, query, session=None):
        for d in self.docs:
            if self._matches_or(d, query):
                return dict(d)
        return None

    def find(self, query=None, session=None):
        q = query or {}
        return _FakeCursor([d for d in self.docs if self._matches_or(d, q)])


class _E2EDB(_FakeExcelDB):
    def __init__(self):
        super().__init__()
        self.bills = _E2ECollection()
        self.reconciliation_operations = _FakeCollection()
        self.credit_transactions = _FakeCollection()
        self.login_rate_limits = _RateLimitCollection()
        self.revoked_tokens = _FakeCollection()
        self.admin_users = _FakeCollection()
        self.admin_users.docs.append({
            "_id": "admin_e2e",
            "username": "admin",
            "password_hash": hash_password("SyntheticE2EPass!99"),
            "is_active": True,
            "last_login_at": None,
        })


@pytest.fixture
def e2e_client(monkeypatch, tmp_path):
    db = _E2EDB()
    client = _FakeClient()
    for mod in (
        "app.api.v1.auth.get_db",
        "app.api.v1.flats.get_db",
        "app.api.v1.billing.get_db",
        "app.api.v1.payments.get_db",
        "app.api.v1.reconciliation.get_db",
        "app.api.v1.summaries.get_db",
        "app.api.v1.excel.get_db",
        "app.core.security.get_db",
    ):
        monkeypatch.setattr(mod, lambda: db)
    monkeypatch.setattr(excel_service, "get_client", lambda: client)
    monkeypatch.setattr(reconciliation_service, "get_client", lambda: client)
    monkeypatch.setattr(credit_service, "get_client", lambda: client)
    monkeypatch.setattr(payment_service, "get_client", lambda: client)
    monkeypatch.setattr(billing_service, "get_client", lambda: client)
    monkeypatch.setenv("LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    prev_client = db_client_mod._client
    db_client_mod._client = client
    get_settings.cache_clear()
    app.dependency_overrides.clear()
    tc = TestClient(app)
    yield tc, db
    app.dependency_overrides.clear()
    db_client_mod._client = prev_client
    get_settings.cache_clear()


def test_phase45c_complete_12_step_end_to_end_financial_workflow(e2e_client):
    tc, db = e2e_client

    # Authenticate via cookie + CSRF
    r_login = tc.post(
        "/api/v1/auth/login",
        data={"username": "admin", "password": "SyntheticE2EPass!99"},
    )
    assert r_login.status_code == 200
    csrf_headers = {"X-CSRF-Token": r_login.json()["csrf_token"]}

    # Synthetic record:
    # Opening credit = 1000 (I = -1000), Principal = 0, Current charges = 1500 (1200 + 300),
    # Historical interest = 0, Historical payment = 500 (unallocated)
    # Using standard_advance_credit convention: M Total = 1500, Grand Total = -1000 + 1500 + 0 = 500
    row = _valid_row(
        flat_no="Z/801",
        bill_month="January 27",
        bill_no=2701801,
        opening=-1000,
        maint=1200,
        sinking=300,
        m_total=1500,
        interest=0,
        grand=500,
        paid=500,
        rcpt="HIST-801",
    )
    xlsx = _build_synthetic_xlsx([row])

    # Step 1: Inspect and import synthetic record
    insp = tc.post(
        "/api/v1/excel/inspect",
        files={"file": ("e2e_synth.xlsx", io.BytesIO(xlsx), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers=csrf_headers,
    )
    assert insp.status_code == 200
    insp_data = insp.json()
    assert insp_data["valid_rows"] == 1
    assert insp_data["estimated_advance_credit_count"] == 1
    assert insp_data["rows"][0]["record_type"] == "HISTORICAL_ADVANCE_CREDIT"

    comm = tc.post(
        f"/api/v1/excel/import/{insp_data['batch_id']}",
        json={"on_duplicate": "skip"},
        headers=csrf_headers,
    )
    assert comm.status_code == 200
    assert comm.json()["bills_created"] == 1
    assert comm.json()["payments_imported_unallocated"] == 1

    # Step 2 & 3: Confirm opening credit is 1000, principal is 0, and payment is UNALLOCATED_HISTORICAL
    credits = tc.get("/api/v1/reconciliation/credits").json()
    assert len(credits) == 1
    cred = credits[0]
    bill_id = cred["bill_id"]
    assert cred["opening_credit_balance"] == "1000.00"
    assert cred["remaining_advance_credit"] == "1000.00"
    assert cred["previous_outstanding_principal"] == "0.00"
    assert cred["current_charges"] == "1500.00"
    assert cred["imported_historical_interest"] == "0.00"
    assert cred["balance_due"] is None

    pending = tc.get("/api/v1/reconciliation/pending").json()
    assert len(pending) == 1
    pay_id = pending[0]["payments"][0]["id"]
    assert pending[0]["payments"][0]["allocation_status"] == "unallocated"

    # Unauthorized check on credit endpoints
    tc_unauth = TestClient(app)
    assert tc_unauth.post(f"/api/v1/reconciliation/credits/{bill_id}/apply", json={}).status_code == 401

    # Step 4, 5, 6: Apply 400 advance credit (plus duplicate submission check)
    apply_payload = {"idempotency_key": "e2e-apply-400", "amount": "400.00", "reason": "E2E approved credit"}
    app1 = tc.post(f"/api/v1/reconciliation/credits/{bill_id}/apply", json=apply_payload, headers=csrf_headers)
    assert app1.status_code == 200
    app1_dup = tc.post(f"/api/v1/reconciliation/credits/{bill_id}/apply", json=apply_payload, headers=csrf_headers)
    assert app1_dup.status_code == 200
    assert app1_dup.json()["transaction_id"] == app1.json()["transaction_id"]

    tx_id = app1.json()["transaction_id"]
    credits_after_apply = tc.get("/api/v1/reconciliation/credits").json()[0]
    assert credits_after_apply["remaining_advance_credit"] == "600.00"
    assert credits_after_apply["approved_credit_applied"] == "400.00"
    assert credits_after_apply["eligible_outstanding_charges"] == "1100.00"

    # Step 7 & 8: Manually reconcile historical 500 payment -> remaining balance_due = 600.00
    recon = tc.post(
        f"/api/v1/reconciliation/payments/{pay_id}/allocate",
        json={
            "idempotency_key": "e2e-recon-500",
            "reason": "Manual allocation to current charges",
            "manual_allocation": {
                "principal_amount": "0.00",
                "interest_amount": "0.00",
                "current_charges_amount": "500.00",
            },
        },
        headers=csrf_headers,
    )
    assert recon.status_code == 200
    assert recon.json()["balance_due"] == "600.00"

    summary = tc.get("/api/v1/summaries/overview").json()
    assert summary["total_amount_due"] == "600.00"

    # Step 9: Distribute bill & run interest accrual past deadline -> 0.00 interest (no credit treated as principal)
    dist = tc.post(
        "/api/v1/billing/distributions",
        json={"bill_ids": [bill_id], "distribution_date": "2027-01-05"},
        headers=csrf_headers,
    )
    assert dist.status_code == 200
    acc = tc.post("/api/v1/billing/interest/accrue?as_of_date=2027-03-10", headers=csrf_headers)
    assert acc.status_code == 200
    assert acc.json()["posted_bills"] == 0
    assert acc.json()["total_interest_posted"] == "0.00"

    bills = tc.get("/api/v1/billing/bills").json()
    assert bills[0]["balance_due"] == "600.00"

    # Step 10: Reverse the historical 500 payment -> balance_due = 1100.00 (1500 - 400 credit)
    rev_pay = tc.post(
        f"/api/v1/payments/{pay_id}/reverse",
        json={"idempotency_key": "e2e-rev-pay-500", "reason": "E2E payment reversal"},
        headers=csrf_headers,
    )
    assert rev_pay.status_code == 201
    bills_after_pay_rev = tc.get("/api/v1/billing/bills").json()
    assert bills_after_pay_rev[0]["balance_due"] == "1100.00"

    # Step 11: Reverse the 400 credit application -> remaining_advance_credit = 1000.00, balance_due = 1500.00
    rev_cred = tc.post(
        f"/api/v1/reconciliation/credits/transactions/{tx_id}/reverse",
        json={"idempotency_key": "e2e-rev-cred-400", "reason": "E2E credit reversal"},
        headers=csrf_headers,
    )
    assert rev_cred.status_code == 200
    assert rev_cred.json()["remaining_advance_credit"] == "1000.00"
    assert rev_cred.json()["balance_due"] == "1500.00"

    # Step 12: Verify final balances, summary totals, and immutable transaction histories
    final_summary = tc.get("/api/v1/summaries/overview").json()
    assert final_summary["total_amount_due"] == "1500.00"
    final_credits = tc.get("/api/v1/reconciliation/credits").json()[0]
    assert final_credits["remaining_advance_credit"] == "1000.00"
    assert final_credits["approved_credit_applied"] == "0.00"
    assert len(final_credits["transactions"]) == 2
    assert [t["entry_type"] for t in final_credits["transactions"]] == ["application", "reversal"]
    payments_list = tc.get("/api/v1/payments").json()
    assert len(payments_list) == 2
    assert {p["entry_type"] for p in payments_list} == {"historical_import", "reversal"}
