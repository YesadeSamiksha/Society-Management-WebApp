from unittest.mock import patch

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
from tests.test_phase42_tenancy_rbac import _InMemoryCollection, _make_fake_db


def _make_43a_db():
    db, ids = _make_fake_db()
    db.wings = _InMemoryCollection([])
    db.committee_members = _InMemoryCollection([])
    db.staff = _InMemoryCollection([])
    db.vendors = _InMemoryCollection([])
    return db, ids


def test_wings_crud_duplicate_prevention_and_isolation():
    db, ids = _make_43a_db()
    tok1 = create_access_token("admin1", society_id=str(ids.soc1), role=ROLE_SOCIETY_ADMIN)
    tok2 = create_access_token("admin2", society_id=str(ids.soc2), role=ROLE_SOCIETY_ADMIN)

    with patch("app.core.security.get_db", return_value=db), \
         patch("app.api.v1.society_structure.get_db", return_value=db):
        client = TestClient(app)

        # Create Wing A in Society 1
        r1 = client.post(
            "/api/v1/society/wings",
            json={"code": "a", "name": "Wing Alpha", "floors": 7, "units_per_floor": 4},
            headers={"Authorization": f"Bearer {tok1}"},
        )
        assert r1.status_code == 201
        w1 = r1.json()
        assert w1["code"] == "A"
        assert w1["total_units"] == 28
        assert w1["society_id"] == str(ids.soc1)

        # Duplicate wing name in Society 1 rejected (409)
        r_dup_name = client.post(
            "/api/v1/society/wings",
            json={"code": "B", "name": "wing alpha", "floors": 5, "units_per_floor": 2},
            headers={"Authorization": f"Bearer {tok1}"},
        )
        assert r_dup_name.status_code == 409

        # Same wing code/name allowed in Society 2
        r_soc2 = client.post(
            "/api/v1/society/wings",
            json={"code": "A", "name": "Wing Alpha", "floors": 4, "units_per_floor": 4},
            headers={"Authorization": f"Bearer {tok2}"},
        )
        assert r_soc2.status_code == 201

        # Cross-society read/update rejected (404)
        assert client.get(f"/api/v1/society/wings/{w1['id']}", headers={"Authorization": f"Bearer {tok2}"}).status_code == 404
        assert client.patch(f"/api/v1/society/wings/{w1['id']}", json={"floors": 8}, headers={"Authorization": f"Bearer {tok2}"}).status_code == 404

        # Update in Society 1 recalculates total_units
        r_upd = client.patch(
            f"/api/v1/society/wings/{w1['id']}",
            json={"floors": 8},
            headers={"Authorization": f"Bearer {tok1}"},
        )
        assert r_upd.status_code == 200
        assert r_upd.json()["total_units"] == 32


def test_committee_staff_vendors_crud_validation_and_isolation():
    db, ids = _make_43a_db()
    tok1 = create_access_token("admin1", society_id=str(ids.soc1), role=ROLE_SOCIETY_ADMIN)
    tok2 = create_access_token("admin2", society_id=str(ids.soc2), role=ROLE_SOCIETY_ADMIN)

    with patch("app.core.security.get_db", return_value=db), \
         patch("app.api.v1.society_structure.get_db", return_value=db):
        client = TestClient(app)

        # Committee: cross-society flat_id rejected (400)
        r_bad_flat = client.post(
            "/api/v1/society/committee",
            json={"name": "R. Kulkarni", "designation": "Chairman", "flat_id": str(ids.flat1_s2), "tenure_from": "2026-04-01"},
            headers={"Authorization": f"Bearer {tok1}"},
        )
        assert r_bad_flat.status_code == 400

        r_cm = client.post(
            "/api/v1/society/committee",
            json={"name": "R. Kulkarni", "designation": "Chairman", "flat_id": str(ids.flat1_s1), "tenure_from": "2026-04-01"},
            headers={"Authorization": f"Bearer {tok1}"},
        )
        assert r_cm.status_code == 201
        cm_id = r_cm.json()["id"]
        assert client.delete(f"/api/v1/society/committee/{cm_id}", headers={"Authorization": f"Bearer {tok2}"}).status_code == 404
        r_del = client.delete(f"/api/v1/society/committee/{cm_id}", headers={"Authorization": f"Bearer {tok1}"})
        assert r_del.status_code == 200 and r_del.json()["is_active"] is False

        # Staff: Decimal128 salary + duplicate emp_code + negative salary validation
        assert client.post(
            "/api/v1/society/staff",
            json={"emp_code": "ST-01", "full_name": "Ramesh", "department": "Security", "role_title": "Guard", "phone": "9800000001", "monthly_salary": "-100", "joined_on": "2026-01-01"},
            headers={"Authorization": f"Bearer {tok1}"},
        ).status_code == 422

        r_st = client.post(
            "/api/v1/society/staff",
            json={"emp_code": "st-01", "full_name": "Ramesh", "department": "Security", "role_title": "Guard", "phone": "9800000001", "monthly_salary": "18500.50", "joined_on": "2026-01-01"},
            headers={"Authorization": f"Bearer {tok1}"},
        )
        assert r_st.status_code == 201
        assert r_st.json()["emp_code"] == "ST-01"
        assert r_st.json()["monthly_salary"] == "18500.50"
        assert isinstance(db.staff.docs[0]["monthly_salary"], Decimal128)
        assert client.post(
            "/api/v1/society/staff",
            json={"emp_code": "ST-01", "full_name": "Dup", "department": "Security", "role_title": "Guard", "phone": "9800000002", "monthly_salary": "15000", "joined_on": "2026-01-01"},
            headers={"Authorization": f"Bearer {tok1}"},
        ).status_code == 409
        assert client.get(f"/api/v1/society/staff/{r_st.json()['id']}", headers={"Authorization": f"Bearer {tok2}"}).status_code == 404

        # Vendors: CRUD + duplicate name + cross-society isolation
        r_vn = client.post(
            "/api/v1/society/vendors",
            json={"name": "Kone Elevators", "service_category": "Lift AMC", "phone": "9811111111"},
            headers={"Authorization": f"Bearer {tok1}"},
        )
        assert r_vn.status_code == 201
        assert client.post(
            "/api/v1/society/vendors",
            json={"name": "kone elevators", "service_category": "Lift AMC", "phone": "9811111112"},
            headers={"Authorization": f"Bearer {tok1}"},
        ).status_code == 409
        assert client.patch(
            f"/api/v1/society/vendors/{r_vn.json()['id']}",
            json={"status": "Inactive"},
            headers={"Authorization": f"Bearer {tok2}"},
        ).status_code == 404

        # Audit logs tagged with society_id
        assert all(log["society_id"] == ids.soc1 for log in db.audit_logs.docs)


def test_rbac_matrix_for_phase_43a_endpoints():
    db, ids = _make_43a_db()
    acct_tok = create_access_token("acct1", society_id=str(ids.soc1), role=ROLE_ACCOUNTANT)
    comm_tok = create_access_token("comm1", society_id=str(ids.soc1), role=ROLE_COMMITTEE_MEMBER)
    staff_tok = create_access_token("staff1", society_id=str(ids.soc1), role=ROLE_STAFF)
    res_tok = create_access_token("res1", society_id=str(ids.soc1), role=ROLE_RESIDENT, flat_ids=[str(ids.flat1_s1)])

    with patch("app.core.security.get_db", return_value=db), \
         patch("app.api.v1.society_structure.get_db", return_value=db):
        client = TestClient(app)

        # Accountant & Committee Member: read-only (200 on GET, 403 on POST)
        for tok in (acct_tok, comm_tok):
            for path in ("/api/v1/society/wings", "/api/v1/society/committee", "/api/v1/society/staff", "/api/v1/society/vendors"):
                assert client.get(path, headers={"Authorization": f"Bearer {tok}"}).status_code == 200
            assert client.post("/api/v1/society/wings", json={"code": "Z", "name": "Z", "floors": 1, "units_per_floor": 1}, headers={"Authorization": f"Bearer {tok}"}).status_code == 403
            assert client.post("/api/v1/society/staff", json={"emp_code": "S9", "full_name": "X", "department": "D", "role_title": "R", "phone": "9999999", "monthly_salary": "1000", "joined_on": "2026-01-01"}, headers={"Authorization": f"Bearer {tok}"}).status_code == 403
            assert client.post("/api/v1/society/vendors", json={"name": "V9", "service_category": "C", "phone": "9999999"}, headers={"Authorization": f"Bearer {tok}"}).status_code == 403

        # Staff (default no permissions) & Resident: 403 on all 43A endpoints
        for tok in (staff_tok, res_tok):
            for path in ("/api/v1/society/wings", "/api/v1/society/committee", "/api/v1/society/staff", "/api/v1/society/vendors"):
                assert client.get(path, headers={"Authorization": f"Bearer {tok}"}).status_code == 403
