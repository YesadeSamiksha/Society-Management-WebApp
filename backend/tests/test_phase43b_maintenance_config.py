from contextlib import asynccontextmanager
from datetime import date
from decimal import Decimal
from unittest.mock import patch

import pytest
from bson import Decimal128
from fastapi.testclient import TestClient

from app.core.rbac import (
    ROLE_ACCOUNTANT,
    ROLE_COMMITTEE_MEMBER,
    ROLE_RESIDENT,
    ROLE_SOCIETY_ADMIN,
    ROLE_STAFF,
)
from app.core.security import create_access_token
from app.main import app
from app.schemas.billing import BillGenerateRequest, ChargeLineItem
from app.services.billing_service import generate_bill
from tests.test_phase42_tenancy_rbac import _make_fake_db


def test_charge_head_crud_validation_duplicates_and_isolation():
    db, ids = _make_fake_db()
    tok1 = create_access_token("admin1", society_id=str(ids.soc1), role=ROLE_SOCIETY_ADMIN)
    tok2 = create_access_token("admin2", society_id=str(ids.soc2), role=ROLE_SOCIETY_ADMIN)

    with patch("app.core.security.get_db", return_value=db), \
         patch("app.api.v1.billing.get_db", return_value=db):
        client = TestClient(app)

        # Invalid calculation method -> 422
        assert client.post(
            "/api/v1/billing/charge-heads",
            json={
                "code": "BAD",
                "name": "Bad",
                "charge_category": "maintenance",
                "calculation_method": "magic_formula",
                "rate": "100",
                "tax_classification": "exempt",
                "effective_from": "2026-04-01",
            },
            headers={"Authorization": f"Bearer {tok1}"},
        ).status_code == 422

        # Negative rate -> 422
        assert client.post(
            "/api/v1/billing/charge-heads",
            json={
                "code": "NEG",
                "name": "Negative",
                "charge_category": "maintenance",
                "calculation_method": "fixed_amount",
                "rate": "-10",
                "tax_classification": "exempt",
                "effective_from": "2026-04-01",
            },
            headers={"Authorization": f"Bearer {tok1}"},
        ).status_code == 422

        # Taxable without explicit gst_rate -> 422 (no hardcoded GST default!)
        assert client.post(
            "/api/v1/billing/charge-heads",
            json={
                "code": "TAX1",
                "name": "Taxable No Rate",
                "charge_category": "other",
                "calculation_method": "fixed_amount",
                "rate": "100",
                "tax_classification": "taxable",
                "effective_from": "2026-04-01",
            },
            headers={"Authorization": f"Bearer {tok1}"},
        ).status_code == 422

        # Invalid effective_to < effective_from -> 422
        assert client.post(
            "/api/v1/billing/charge-heads",
            json={
                "code": "DATE1",
                "name": "Bad Dates",
                "charge_category": "other",
                "calculation_method": "fixed_amount",
                "rate": "100",
                "tax_classification": "exempt",
                "effective_from": "2026-05-01",
                "effective_to": "2026-04-01",
            },
            headers={"Authorization": f"Bearer {tok1}"},
        ).status_code == 422

        # Create valid per_sqft head in Society 1
        r_maint = client.post(
            "/api/v1/billing/charge-heads",
            json={
                "code": "maint",
                "name": "Maintenance Charges",
                "charge_category": "maintenance",
                "calculation_method": "per_sqft",
                "rate": "3.00",
                "tax_classification": "exempt",
                "effective_from": "2026-04-01",
            },
            headers={"Authorization": f"Bearer {tok1}"},
        )
        assert r_maint.status_code == 201
        head = r_maint.json()
        assert head["code"] == "MAINT"
        assert isinstance(db.maintenance_configs.docs[0]["rate"], Decimal128)

        # Duplicate code in Society 1 -> 409
        assert client.post(
            "/api/v1/billing/charge-heads",
            json={
                "code": "MAINT",
                "name": "Dup",
                "charge_category": "maintenance",
                "calculation_method": "fixed_amount",
                "rate": "500",
                "tax_classification": "exempt",
                "effective_from": "2026-04-01",
            },
            headers={"Authorization": f"Bearer {tok1}"},
        ).status_code == 409

        # Same code allowed in Society 2 -> 201
        assert client.post(
            "/api/v1/billing/charge-heads",
            json={
                "code": "MAINT",
                "name": "Society 2 Maintenance",
                "charge_category": "maintenance",
                "calculation_method": "per_flat",
                "rate": "1200",
                "tax_classification": "exempt",
                "effective_from": "2026-04-01",
            },
            headers={"Authorization": f"Bearer {tok2}"},
        ).status_code == 201

        # Cross-society GET/PATCH/status rejected -> 404
        assert client.get(f"/api/v1/billing/charge-heads/{head['id']}", headers={"Authorization": f"Bearer {tok2}"}).status_code == 404
        assert client.patch(f"/api/v1/billing/charge-heads/{head['id']}", json={"rate": "4.00"}, headers={"Authorization": f"Bearer {tok2}"}).status_code == 404
        assert client.patch(f"/api/v1/billing/charge-heads/{head['id']}/status", json={"is_active": False}, headers={"Authorization": f"Bearer {tok2}"}).status_code == 404

        # Update & deactivate in Society 1
        r_upd = client.patch(
            f"/api/v1/billing/charge-heads/{head['id']}",
            json={"rate": "3.50"},
            headers={"Authorization": f"Bearer {tok1}"},
        )
        assert r_upd.status_code == 200
        assert r_upd.json()["rate"] == "3.50"
        assert r_upd.json()["version"] == 2

        r_deact = client.patch(
            f"/api/v1/billing/charge-heads/{head['id']}/status",
            json={"is_active": False},
            headers={"Authorization": f"Bearer {tok1}"},
        )
        assert r_deact.status_code == 200 and r_deact.json()["is_active"] is False


def test_charge_head_rbac_boundaries():
    db, ids = _make_fake_db()
    acct_tok = create_access_token("acct1", society_id=str(ids.soc1), role=ROLE_ACCOUNTANT)
    comm_tok = create_access_token("comm1", society_id=str(ids.soc1), role=ROLE_COMMITTEE_MEMBER)
    staff_tok = create_access_token("staff1", society_id=str(ids.soc1), role=ROLE_STAFF)
    res_tok = create_access_token("res1", society_id=str(ids.soc1), role=ROLE_RESIDENT, flat_ids=[str(ids.flat1_s1)])

    with patch("app.core.security.get_db", return_value=db), \
         patch("app.api.v1.billing.get_db", return_value=db):
        client = TestClient(app)

        for tok in (acct_tok, comm_tok):
            assert client.get("/api/v1/billing/charge-heads", headers={"Authorization": f"Bearer {tok}"}).status_code == 200
            assert client.post(
                "/api/v1/billing/charge-heads",
                json={"code": "SINK", "name": "Sinking", "charge_category": "sinking_fund", "calculation_method": "fixed_amount", "rate": "450", "tax_classification": "exempt", "effective_from": "2026-04-01"},
                headers={"Authorization": f"Bearer {tok}"},
            ).status_code == 403

        for tok in (staff_tok, res_tok):
            assert client.get("/api/v1/billing/charge-heads", headers={"Authorization": f"Bearer {tok}"}).status_code == 403


@asynccontextmanager
async def _fake_session_cm():
    class _S:
        def start_transaction(self):
            return None
        def commit_transaction(self):
            return None
        def abort_transaction(self):
            return None
    yield _S()


class _FakeClient:
    def start_session(self):
        return _fake_session_cm()


@pytest.mark.asyncio
async def test_config_driven_billing_snapshot_and_explicit_compatibility():
    db, ids = _make_fake_db()
    fake_client = _FakeClient()

    with patch("app.services.billing_service.get_client", return_value=fake_client):
        # 1. Missing config with use_configured_charges=True fails cleanly
        with pytest.raises(ValueError, match="No active maintenance charge head configuration"):
            await generate_bill(
                db,
                BillGenerateRequest(
                    flat_id=str(ids.flat1_s1),
                    period_year=2027,
                    period_month=1,
                    bill_date=date(2027, 1, 1),
                    use_configured_charges=True,
                ),
                society_id=ids.soc1,
            )

        # 2. Explicit line_items continues working identically
        explicit_bill = await generate_bill(
            db,
            BillGenerateRequest(
                flat_id=str(ids.flat1_s1),
                period_year=2027,
                period_month=1,
                bill_date=date(2027, 1, 1),
                line_items=[ChargeLineItem(code="MAINT", description="Explicit", amount=Decimal("1200.00"))],
            ),
            society_id=ids.soc1,
        )
        assert explicit_bill["current_charges"].to_decimal() == Decimal("1200.00")

    # 3. Configure per_sqft + percentage_of_base + taxable (explicit 18% GST) via API, then generate Feb 2027 bill
    tok1 = create_access_token("admin1", society_id=str(ids.soc1), role=ROLE_SOCIETY_ADMIN)
    with patch("app.core.security.get_db", return_value=db), \
         patch("app.api.v1.billing.get_db", return_value=db), \
         patch("app.services.billing_service.get_client", return_value=fake_client):
        client = TestClient(app)
        h_maint = client.post(
            "/api/v1/billing/charge-heads",
            json={"code": "MAINT", "name": "Maintenance", "charge_category": "maintenance", "calculation_method": "per_sqft", "rate": "3.00", "tax_classification": "exempt", "effective_from": "2026-04-01"},
            headers={"Authorization": f"Bearer {tok1}"},
        ).json()
        client.post(
            "/api/v1/billing/charge-heads",
            json={"code": "NOC", "name": "Non-Occupancy", "charge_category": "non_occupancy", "calculation_method": "percentage_of_base", "rate": "10.00", "base_charge_code": "MAINT", "tax_classification": "taxable", "gst_rate": "18.00", "effective_from": "2026-04-01"},
            headers={"Authorization": f"Bearer {tok1}"},
        )

        # flat1_s1 area = 1000 sqft -> MAINT = 3000.00; NOC = 10% of 3000 = 300.00 + 18% GST (54.00) = 354.00 -> Total = 3354.00
        feb_bill = await generate_bill(
            db,
            BillGenerateRequest(
                flat_id=str(ids.flat1_s1),
                period_year=2027,
                period_month=2,
                bill_date=date(2027, 2, 1),
                use_configured_charges=True,
            ),
            society_id=ids.soc1,
        )
        assert feb_bill["current_charges"].to_decimal() == Decimal("3354.00")

        # 4. Updating MAINT rate later must NOT retroactively alter Feb 2027 historical bill
        client.patch(
            f"/api/v1/billing/charge-heads/{h_maint['id']}",
            json={"rate": "5.00"},
            headers={"Authorization": f"Bearer {tok1}"},
        )
        stored_feb = await db.bills.find_one({"_id": feb_bill["_id"]})
        assert stored_feb["current_charges"].to_decimal() == Decimal("3354.00")
        assert stored_feb["line_items"][0]["configured_rate"].to_decimal() == Decimal("3.00")
