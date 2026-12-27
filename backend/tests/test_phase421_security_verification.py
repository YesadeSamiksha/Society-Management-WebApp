from unittest.mock import MagicMock, patch

import pytest
from bson import ObjectId
from fastapi.testclient import TestClient

from app.core.rbac import ROLE_COMMITTEE_MEMBER, ROLE_RESIDENT, ROLE_SOCIETY_ADMIN
from app.core.security import create_access_token
from app.db.migrations.m001_multi_society_foundation import run_m001_migration
from app.main import app
from app.schemas.billing import BillDistributionRequest
from app.schemas.payment import CreditApplicationRequest
from app.services.billing_service import record_bill_distributions
from app.services.credit_service import apply_advance_credit
from tests.test_phase42_tenancy_rbac import _make_fake_db


def test_client_supplied_society_id_cannot_override_context():
    db, ids = _make_fake_db()
    soc1_tok = create_access_token("admin1", society_id=str(ids.soc1), role=ROLE_SOCIETY_ADMIN)

    with patch("app.core.security.get_db", return_value=db), \
         patch("app.api.v1.flats.get_db", return_value=db):
        client = TestClient(app)
        resp = client.post(
            "/api/v1/flats",
            json={
                "flat_number": "B-201",
                "unit_area_sqft": "1100",
                "society_id": str(ids.soc2),  # Attempted tenant override
            },
            headers={"Authorization": f"Bearer {soc1_tok}"},
        )
        assert resp.status_code == 201
        created = next(d for d in db.flats.docs if d["flat_number"] == "B-201")
        assert created["society_id"] == ids.soc1


def test_missing_society_context_fails_closed():
    db, _ids = _make_fake_db()
    # Remove default society so legacy/missing-society token cannot fall back
    orphan_tok = create_access_token("orphan_admin", role=ROLE_SOCIETY_ADMIN)
    with patch("app.core.security.get_db", return_value=db), \
         patch("app.api.v1.flats.get_db", return_value=db):
        client = TestClient(app)
        resp = client.get("/api/v1/flats", headers={"Authorization": f"Bearer {orphan_tok}"})
        assert resp.status_code == 403
        assert resp.json()["detail"] == "Society context required"


def test_resident_cannot_access_other_flat_or_tamper_token():
    db, ids = _make_fake_db()
    # Resident only owns flat1_s1, add a payment on flat2_s1 in the same society
    pay_other_flat = ObjectId()
    db.payments.docs.append({
        "_id": pay_other_flat,
        "society_id": ids.soc1,
        "flat_id": ids.flat2_s1,
        "bill_id": ids.bill1_s1,
        "entry_type": "payment",
        "receipt_number": "RCPT-2026-00099",
        "amount": "300.00",
        "payment_mode": "UPI",
        "allocation_mode": "MANUAL",
        "policy_version": 1,
        "effective_payment_date": db.payments.docs[0]["effective_payment_date"],
        "recorded_at": db.payments.docs[0]["recorded_at"],
    })
    res_tok = create_access_token(
        "res_a101",
        society_id=str(ids.soc1),
        role=ROLE_RESIDENT,
        flat_ids=[str(ids.flat1_s1)],
    )
    comm_tok = create_access_token("comm1", society_id=str(ids.soc1), role=ROLE_COMMITTEE_MEMBER)

    with patch("app.core.security.get_db", return_value=db), \
         patch("app.api.v1.payments.get_db", return_value=db), \
         patch("app.api.v1.billing.get_db", return_value=db):
        client = TestClient(app)

        # Resident cannot view another resident's flat payment in same society
        assert client.get(f"/api/v1/payments/{pay_other_flat}", headers={"Authorization": f"Bearer {res_tok}"}).status_code == 403
        # Resident cannot query interest ledger for unauthorized flat
        assert client.get(f"/api/v1/billing/interest/ledger?flat_id={ids.flat2_s1}", headers={"Authorization": f"Bearer {res_tok}"}).status_code == 403
        # Tampered JWT is rejected
        assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {res_tok}tamper"}).status_code == 401
        # Committee member cannot write bills
        assert client.post("/api/v1/billing/bills", json={}, headers={"Authorization": f"Bearer {comm_tok}"}).status_code == 403


@pytest.mark.asyncio
async def test_financial_services_reject_cross_society_bill_ids():
    db, ids = _make_fake_db()
    fake_session = MagicMock()
    fake_client = MagicMock()
    fake_client.start_session.return_value.__aenter__.return_value = fake_session

    with patch("app.services.credit_service.get_client", return_value=fake_client), \
         patch("app.services.billing_service.get_client", return_value=fake_client):
        with pytest.raises(ValueError, match="Bill not found"):
            await apply_advance_credit(
                db,
                str(ids.bill1_s2),
                CreditApplicationRequest(idempotency_key="cross-soc-cred-1", amount="100.00", reason="test"),
                actor="admin1",
                society_id=ids.soc1,
            )

        with pytest.raises(ValueError, match="not found"):
            await record_bill_distributions(
                db,
                BillDistributionRequest(bill_ids=[str(ids.bill1_s2)], distribution_date="2026-12-27"),
                society_id=ids.soc1,
            )


@pytest.mark.asyncio
async def test_migration_is_idempotent_on_repeated_runs():
    db, ids = _make_fake_db()
    await db.counters.insert_one({"_id": "bill_2026_12", "seq": 9})

    first = await run_m001_migration(db, dry_run=False, society_code="soc-alpha")
    second = await run_m001_migration(db, dry_run=False, society_code="soc-alpha")

    assert first["counters"]["migrated"] == 1
    assert second["counters"]["migrated"] == 0
    assert second["counters"]["skipped_already_scoped"] == 2
    assert (await db.counters.find_one({"_id": f"{ids.soc1}:bill_2026_12"}))["seq"] == 9
