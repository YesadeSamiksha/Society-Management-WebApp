from datetime import datetime, timezone
from bson import ObjectId
import pytest
from fastapi.testclient import TestClient

from app.core.security import get_current_admin
from app.main import app
from tests.test_phase2b_excel import _FakeExcelDB


@pytest.fixture
def authed_client(monkeypatch):
    db = _FakeExcelDB()
    monkeypatch.setattr("app.api.v1.flats.get_db", lambda: db)
    app.dependency_overrides[get_current_admin] = lambda: "admin"
    client = TestClient(app)
    yield client, db
    app.dependency_overrides.clear()


def test_unauthorized_flats_and_residents_rejected():
    app.dependency_overrides.clear()
    client = TestClient(app, raise_server_exceptions=False)
    assert client.get("/api/v1/flats").status_code == 401
    assert client.post("/api/v1/flats", json={}).status_code == 401
    assert client.get("/api/v1/residents").status_code == 401
    assert client.post("/api/v1/residents", json={}).status_code == 401


def test_duplicate_flat_prevention_and_field_validation(authed_client):
    client, _ = authed_client

    # Invalid unit area (<= 0)
    bad_area = client.post("/api/v1/flats", json={"flat_number": "Z-101", "unit_area_sqft": "0"})
    assert bad_area.status_code == 422

    # Valid flat creation
    r1 = client.post(
        "/api/v1/flats",
        json={"flat_number": "  z-101 ", "wing": "Z", "area_label": "Flat Z-101", "unit_area_sqft": "650.00"},
    )
    assert r1.status_code == 201
    assert r1.json()["flat_number"] == "Z-101"

    # Duplicate flat (normalized)
    r2 = client.post("/api/v1/flats", json={"flat_number": "Z-101", "unit_area_sqft": "650.00"})
    assert r2.status_code == 409


def test_resident_flat_association_and_validation(authed_client):
    client, _ = authed_client
    flat_id = client.post("/api/v1/flats", json={"flat_number": "Z-201", "unit_area_sqft": "700.00"}).json()["id"]

    # Invalid email & phone
    bad_email = client.post(
        "/api/v1/residents",
        json={"flat_id": flat_id, "full_name": "SYNTHETIC ONE", "email": "not-an-email"},
    )
    assert bad_email.status_code == 422

    bad_phone = client.post(
        "/api/v1/residents",
        json={"flat_id": flat_id, "full_name": "SYNTHETIC ONE", "phone": "abc"},
    )
    assert bad_phone.status_code == 422

    # Valid resident
    res = client.post(
        "/api/v1/residents",
        json={
            "flat_id": flat_id,
            "full_name": "SYNTHETIC RESIDENT A",
            "phone": "9000000001",
            "email": "synth.a@example.invalid",
        },
    )
    assert res.status_code == 201

    flats = client.get("/api/v1/flats").json()
    assert flats[0]["associated_resident_name"] == "SYNTHETIC RESIDENT A"

    detail = client.get(f"/api/v1/flats/{flat_id}").json()
    assert len(detail["residents"]) == 1


def test_historical_record_protection_on_flat_and_resident_edits(authed_client):
    client, db = authed_client
    f1 = client.post("/api/v1/flats", json={"flat_number": "Z-301", "unit_area_sqft": "650.00"}).json()["id"]
    f2 = client.post("/api/v1/flats", json={"flat_number": "Z-302", "unit_area_sqft": "650.00"}).json()["id"]
    res_id = client.post(
        "/api/v1/residents",
        json={"flat_id": f1, "full_name": "SYNTHETIC RESIDENT B"},
    ).json()["id"]

    # Seed historical bill referencing flat f1 and resident res_id
    db.bills.docs.append({
        "_id": ObjectId(),
        "bill_number": "2701301",
        "flat_id": ObjectId(f1),
        "resident_id": ObjectId(res_id),
        "created_at": datetime.now(timezone.utc),
    })

    # Cannot rename flat_number when historical bills exist
    rename_resp = client.patch(f"/api/v1/flats/{f1}", json={"flat_number": "Z-999"})
    assert rename_resp.status_code == 409

    # Non-identifying edit (area_label) is allowed & preserves bills
    ok_flat = client.patch(f"/api/v1/flats/{f1}", json={"area_label": "Shop Z-301"})
    assert ok_flat.status_code == 200
    assert len(db.bills.docs) == 1

    # Cannot reassign resident's flat_id when historical bills exist
    reassign_resp = client.patch(f"/api/v1/residents/{res_id}", json={"flat_id": f2})
    assert reassign_resp.status_code == 409

    # Updating phone/is_active is allowed & preserves bills
    ok_res = client.patch(f"/api/v1/residents/{res_id}", json={"phone": "9000000002", "is_active": False})
    assert ok_res.status_code == 200
    assert len(db.bills.docs) == 1
