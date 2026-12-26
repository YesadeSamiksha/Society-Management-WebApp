import io
import zipfile
import pytest
from fastapi.testclient import TestClient
from jose import jwt

from app.core.config import get_settings
from app.core.security import hash_password
from app.db import client as db_client_mod
from app.main import app, lifespan
from app.services import billing_service
from tests.test_phase1_financial_integrity import _FakeClient, _FakeCollection
from tests.test_phase2b_excel import _FakeExcelDB
from tests.test_phase44a_security_reliability import _RateLimitCollection


class _Phase44bDB(_FakeExcelDB):
    def __init__(self):
        super().__init__()
        self.login_rate_limits = _RateLimitCollection()
        self.revoked_tokens = _FakeCollection()
        self.admin_users = _FakeCollection()
        self.admin_users.docs.append({
            "_id": "admin_1",
            "username": "admin",
            "password_hash": hash_password("SyntheticAdminPass!99"),
            "is_active": True,
            "last_login_at": None,
        })


@pytest.fixture
def phase44b_env(monkeypatch, tmp_path):
    db = _Phase44bDB()
    client = _FakeClient()
    monkeypatch.setattr("app.api.v1.auth.get_db", lambda: db)
    monkeypatch.setattr("app.api.v1.flats.get_db", lambda: db)
    monkeypatch.setattr("app.api.v1.billing.get_db", lambda: db)
    monkeypatch.setattr("app.core.security.get_db", lambda: db)
    monkeypatch.setattr(billing_service, "get_client", lambda: client)
    monkeypatch.setenv("LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    prev_client = db_client_mod._client
    db_client_mod._client = client
    get_settings.cache_clear()
    app.dependency_overrides.clear()
    yield db
    app.dependency_overrides.clear()
    db_client_mod._client = prev_client
    get_settings.cache_clear()


def test_production_cookie_flags_jti_csrf_and_logout_revocation(phase44b_env, monkeypatch):
    db = phase44b_env
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", "StrongProdSecretKeyFor44bTests!2026")
    monkeypatch.setenv("ADMIN_PASSWORD", "StrongProdAdminPass!2026")
    monkeypatch.setenv("PROXY_SECRET", "StrongProxySecret!2026")
    monkeypatch.setenv("CORS_ORIGINS", "https://society-app.vercel.app")
    get_settings.cache_clear()

    tc = TestClient(app, base_url="https://society-app.vercel.app")

    # 1. Production login requires valid Origin and X-Proxy-Secret
    r_no_secret = tc.post(
        "/api/v1/auth/login",
        data={"username": "admin", "password": "SyntheticAdminPass!99"},
        headers={"Origin": "https://society-app.vercel.app"},
    )
    assert r_no_secret.status_code == 403

    r_bad_origin = tc.post(
        "/api/v1/auth/login",
        data={"username": "admin", "password": "SyntheticAdminPass!99"},
        headers={
            "X-Proxy-Secret": "StrongProxySecret!2026",
            "Origin": "https://evil.example.com",
        },
    )
    assert r_bad_origin.status_code == 403

    # 2. Valid login sets __Host-access_token with HttpOnly, Secure, SameSite=Lax, Path=/, no Domain
    r_login = tc.post(
        "/api/v1/auth/login",
        data={"username": "admin", "password": "SyntheticAdminPass!99"},
        headers={
            "X-Proxy-Secret": "StrongProxySecret!2026",
            "Origin": "https://society-app.vercel.app",
        },
    )
    assert r_login.status_code == 200
    body = r_login.json()
    assert body["csrf_token"]
    claims = jwt.get_unverified_claims(body["access_token"])
    assert "jti" in claims and len(claims["jti"]) >= 16

    set_cookie = r_login.headers.get("set-cookie", "")
    assert "__Host-access_token=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "Secure" in set_cookie
    assert "SameSite=lax" in set_cookie.lower() or "samesite=lax" in set_cookie.lower()
    assert "Path=/" in set_cookie
    assert "Domain=" not in set_cookie
    assert "Max-Age=7200" in set_cookie

    # Security & anti-caching headers present
    assert r_login.headers["x-content-type-options"] == "nosniff"
    assert "no-store" in r_login.headers["cache-control"]
    assert r_login.headers["strict-transport-security"].startswith("max-age=31536000")

    # 3. GET /auth/me works with cookie alone (no Bearer header) and returns csrf_token
    r_me = tc.get(
        "/api/v1/auth/me",
        headers={"X-Proxy-Secret": "StrongProxySecret!2026"},
    )
    assert r_me.status_code == 200
    csrf_token = r_me.json()["csrf_token"]
    assert csrf_token == body["csrf_token"]

    # 4. Mutating request with cookie requires X-CSRF-Token
    r_no_csrf = tc.post(
        "/api/v1/flats",
        json={"flat_number": "Z-990", "unit_area_sqft": "650.00"},
        headers={
            "X-Proxy-Secret": "StrongProxySecret!2026",
            "Origin": "https://society-app.vercel.app",
        },
    )
    assert r_no_csrf.status_code == 403

    r_bad_csrf = tc.post(
        "/api/v1/flats",
        json={"flat_number": "Z-990", "unit_area_sqft": "650.00"},
        headers={
            "X-Proxy-Secret": "StrongProxySecret!2026",
            "Origin": "https://society-app.vercel.app",
            "X-CSRF-Token": "invalid-csrf",
        },
    )
    assert r_bad_csrf.status_code == 403

    r_ok_flat = tc.post(
        "/api/v1/flats",
        json={"flat_number": "Z-990", "unit_area_sqft": "650.00"},
        headers={
            "X-Proxy-Secret": "StrongProxySecret!2026",
            "Origin": "https://society-app.vercel.app",
            "X-CSRF-Token": csrf_token,
        },
    )
    assert r_ok_flat.status_code == 201
    flat_id = r_ok_flat.json()["id"]

    # 5. Cookie-authenticated DOCX binary download works
    r_bill = tc.post(
        "/api/v1/billing/bills",
        json={
            "flat_id": flat_id,
            "period_year": 2027,
            "period_month": 6,
            "bill_date": "2027-06-01",
            "line_items": [
                {"code": "maintenance_charges", "description": "Maintenance Charges", "amount": "750.00"}
            ],
        },
        headers={
            "X-Proxy-Secret": "StrongProxySecret!2026",
            "Origin": "https://society-app.vercel.app",
            "X-CSRF-Token": csrf_token,
        },
    )
    assert r_bill.status_code == 201
    bill_id = r_bill.json()["id"]

    r_dl = tc.get(
        f"/api/v1/billing/bills/{bill_id}/download?format=docx",
        headers={"X-Proxy-Secret": "StrongProxySecret!2026"},
    )
    assert r_dl.status_code == 200
    assert "attachment;" in r_dl.headers["content-disposition"]
    assert zipfile.is_zipfile(io.BytesIO(r_dl.content))

    # 6. Logout revokes jti and clears cookie; reused token returns 401
    r_logout = tc.post(
        "/api/v1/auth/logout",
        headers={
            "X-Proxy-Secret": "StrongProxySecret!2026",
            "Origin": "https://society-app.vercel.app",
            "X-CSRF-Token": csrf_token,
        },
    )
    assert r_logout.status_code == 200
    assert len(db.revoked_tokens.docs) == 1
    assert db.revoked_tokens.docs[0]["jti"] == claims["jti"]

    r_after_logout = tc.get(
        "/api/v1/auth/me",
        headers={
            "X-Proxy-Secret": "StrongProxySecret!2026",
            "Authorization": f"Bearer {body['access_token']}",
        },
    )
    assert r_after_logout.status_code == 401


def test_health_endpoint_exempt_from_proxy_secret(phase44b_env, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", "StrongProdSecretKeyFor44bTests!2026")
    monkeypatch.setenv("ADMIN_PASSWORD", "StrongProdAdminPass!2026")
    monkeypatch.setenv("PROXY_SECRET", "StrongProxySecret!2026")
    get_settings.cache_clear()
    tc = TestClient(app)

    assert tc.get("/health").status_code == 200
    assert tc.get("/api/v1/auth/me").status_code == 403
    assert (
        tc.get("/api/v1/auth/me", headers={"X-Proxy-Secret": "StrongProxySecret!2026"}).status_code
        == 401
    )


def test_development_allows_requests_without_proxy_secret_when_configured(phase44b_env, monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("PROXY_SECRET", "StrongProxySecret!2026")
    get_settings.cache_clear()
    tc = TestClient(app)

    r_login = tc.post(
        "/api/v1/auth/login",
        data={"username": "admin", "password": "SyntheticAdminPass!99"},
    )
    assert r_login.status_code == 200
    r_me = tc.get("/api/v1/auth/me")
    assert r_me.status_code == 200
    assert r_me.json()["username"] == "admin"


def test_bearer_backward_compatibility_preserved(phase44b_env):
    tc = TestClient(app)
    r_login = tc.post(
        "/api/v1/auth/login",
        data={"username": "admin", "password": "SyntheticAdminPass!99"},
    )
    assert r_login.status_code == 200
    token = r_login.json()["access_token"]

    # Bearer-only client without cookies or CSRF header remains functional
    tc_bearer = TestClient(app)
    r_flat = tc_bearer.post(
        "/api/v1/flats",
        json={"flat_number": "Z-991", "unit_area_sqft": "700.00"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r_flat.status_code == 201


async def test_production_startup_requires_proxy_secret(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", "StrongProdSecretKeyFor44bTests!2026")
    monkeypatch.setenv("ADMIN_PASSWORD", "StrongProdAdminPass!2026")
    monkeypatch.setenv("ACCESS_TOKEN_EXPIRE_MINUTES", "120")
    monkeypatch.setenv("PROXY_SECRET", "")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError) as exc_info:
            async with lifespan(app):
                pass
        assert "PROXY_SECRET" in str(exc_info.value)
    finally:
        get_settings.cache_clear()
