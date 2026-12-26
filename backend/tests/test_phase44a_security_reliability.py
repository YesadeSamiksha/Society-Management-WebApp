import asyncio
import io
import threading
import time
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
import httpx
import pytest
from fastapi.testclient import TestClient
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.core.config import Settings, get_settings
from app.core.security import get_current_admin, hash_password
from app.main import app, lifespan
from app.services import excel_service
from tests.test_phase1_financial_integrity import _FakeCollection
from tests.test_phase2b_excel import _FakeExcelDB, _build_synthetic_xlsx, _valid_row


class _RateLimitCollection:
    def __init__(self, yield_delay: float = 0.0):
        self.docs: list[dict] = []
        self._seq = 1
        self.yield_delay = yield_delay

    def _matches(self, doc: dict, query: dict) -> bool:
        for k, v in query.items():
            if isinstance(v, dict):
                val = doc.get(k)
                if "$lte" in v and (val is None or not (val <= v["$lte"])):
                    return False
                if "$lt" in v and (val is None or not (val < v["$lt"])):
                    return False
                if "$gt" in v and (val is None or not (val > v["$gt"])):
                    return False
            elif doc.get(k) != v:
                return False
        return True

    async def find_one(self, query: dict):
        if self.yield_delay:
            await asyncio.sleep(self.yield_delay)
        for d in self.docs:
            if self._matches(d, query):
                return dict(d)
        return None

    async def insert_one(self, doc: dict):
        if self.yield_delay:
            await asyncio.sleep(self.yield_delay)
        for existing in self.docs:
            if existing.get("key") == doc.get("key"):
                raise DuplicateKeyError("Duplicate key on login_rate_limits.key")
        stored = dict(doc)
        stored.setdefault("_id", f"rl_{self._seq}")
        self._seq += 1
        self.docs.append(stored)

    async def delete_one(self, query: dict):
        if self.yield_delay:
            await asyncio.sleep(self.yield_delay)
        for i, d in enumerate(self.docs):
            if self._matches(d, query):
                self.docs.pop(i)
                return

    async def delete_many(self, query: dict):
        if self.yield_delay:
            await asyncio.sleep(self.yield_delay)
        self.docs = [d for d in self.docs if not self._matches(d, query)]

    async def find_one_and_update(self, query: dict, update: dict, upsert: bool = False, return_document=None):
        if self.yield_delay:
            await asyncio.sleep(self.yield_delay)
        target = None
        for d in self.docs:
            if self._matches(d, query):
                target = d
                break
        if target is None:
            if not upsert:
                return None
            target = {"_id": f"rl_{self._seq}"}
            self._seq += 1
            for k, v in query.items():
                if not isinstance(v, dict):
                    target[k] = v
            for k, v in update.get("$setOnInsert", {}).items():
                target[k] = v
            self.docs.append(target)

        for k, v in update.get("$inc", {}).items():
            target[k] = int(target.get(k, 0)) + int(v)
        return dict(target)


class _AuthTestDB(_FakeExcelDB):
    def __init__(self, yield_delay: float = 0.0):
        super().__init__()
        self.login_rate_limits = _RateLimitCollection(yield_delay=yield_delay)
        self.admin_users = _FakeCollection()
        self.admin_users.docs.append({
            "_id": "admin_1",
            "username": "admin",
            "password_hash": hash_password("SyntheticAdminPass!99"),
            "is_active": True,
            "last_login_at": None,
        })


@pytest.fixture
def auth_client(monkeypatch):
    db = _AuthTestDB()
    monkeypatch.setattr("app.api.v1.auth.get_db", lambda: db)
    get_settings.cache_clear()
    app.dependency_overrides.clear()
    tc = TestClient(app)
    yield tc, db
    app.dependency_overrides.clear()
    get_settings.cache_clear()


def test_login_rate_limiting_retry_after_and_reset(auth_client):
    tc, db = auth_client

    # 5 failed attempts return generic 401 without revealing username/password distinction
    for i in range(5):
        resp = tc.post(
            "/api/v1/auth/login",
            data={"username": "admin" if i % 2 == 0 else "nonexistent", "password": "wrong-password"},
        )
        assert resp.status_code == 401
        assert resp.json()["detail"] == "Incorrect username or password"

    # 6th attempt triggers 429 with Retry-After header
    blocked = tc.post("/api/v1/auth/login", data={"username": "admin", "password": "wrong-password"})
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) >= 1

    # Even with correct password while blocked, 429 is enforced
    blocked_valid = tc.post(
        "/api/v1/auth/login",
        data={"username": "admin", "password": "SyntheticAdminPass!99"},
    )
    assert blocked_valid.status_code == 429

    # Expired window resets automatically
    db.login_rate_limits.docs[0]["expires_at"] = datetime.now(timezone.utc) - timedelta(seconds=1)
    ok = tc.post(
        "/api/v1/auth/login",
        data={"username": "admin", "password": "SyntheticAdminPass!99"},
    )
    assert ok.status_code == 200
    token = ok.json()["access_token"]
    assert db.login_rate_limits.docs == []

    # Auth /me works with returned token
    me = tc.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["username"] == "admin"


async def test_concurrent_login_with_async_yield_and_shared_db_across_instances(monkeypatch):
    # yield_delay > 0 forces real async interleaving across concurrent coroutines
    shared_db = _AuthTestDB(yield_delay=0.02)
    monkeypatch.setattr("app.api.v1.auth.get_db", lambda: shared_db)
    get_settings.cache_clear()
    app.dependency_overrides.clear()

    transport1 = httpx.ASGITransport(app=app)
    transport2 = httpx.ASGITransport(app=app)
    async with (
        httpx.AsyncClient(transport=transport1, base_url="http://instance1") as c1,
        httpx.AsyncClient(transport=transport2, base_url="http://instance2") as c2,
    ):
        # 10 simultaneous first-time failed attempts across two independent client instances
        responses = await asyncio.gather(
            *[
                (c1 if i % 2 == 0 else c2).post(
                    "/api/v1/auth/login",
                    data={"username": "admin", "password": "bad"},
                )
                for i in range(10)
            ]
        )
        codes = [r.status_code for r in responses]
        assert codes.count(401) == 5
        assert codes.count(429) == 5
        for r in responses:
            if r.status_code == 429:
                assert int(r.headers["Retry-After"]) >= 1

        # Expired-window reset under concurrency: expire window, then fire 7 simultaneous requests
        shared_db.login_rate_limits.docs[0]["expires_at"] = datetime.now(timezone.utc) - timedelta(seconds=1)
        responses_after_expiry = await asyncio.gather(
            *[
                (c1 if i % 2 == 0 else c2).post(
                    "/api/v1/auth/login",
                    data={"username": "admin", "password": "bad"},
                )
                for i in range(7)
            ]
        )
        codes_after = [r.status_code for r in responses_after_expiry]
        assert codes_after.count(401) == 5
        assert codes_after.count(429) == 2

        # Expire again and verify successful login resets counter
        shared_db.login_rate_limits.docs[0]["expires_at"] = datetime.now(timezone.utc) - timedelta(seconds=1)
        ok = await c1.post(
            "/api/v1/auth/login",
            data={"username": "admin", "password": "SyntheticAdminPass!99"},
        )
        assert ok.status_code == 200
        assert shared_db.login_rate_limits.docs == []


def test_login_rate_limit_db_failure_fails_closed(monkeypatch):
    class _FailingRateLimitCollection:
        async def delete_many(self, *_args, **_kwargs):
            raise PyMongoError("Simulated MongoDB outage")

    db = _AuthTestDB()
    db.login_rate_limits = _FailingRateLimitCollection()
    monkeypatch.setattr("app.api.v1.auth.get_db", lambda: db)
    get_settings.cache_clear()
    app.dependency_overrides.clear()

    tc = TestClient(app)
    resp = tc.post(
        "/api/v1/auth/login",
        data={"username": "admin", "password": "SyntheticAdminPass!99"},
    )
    assert resp.status_code == 503
    assert "Simulated MongoDB outage" not in resp.text


def test_proxy_headers_ignored_when_trust_disabled(auth_client):
    tc, _ = auth_client
    assert get_settings().TRUST_PROXY_HEADERS is False

    # Forged X-Forwarded-For, True-Client-IP, and CF-Connecting-IP cannot bypass rate limit
    for _ in range(5):
        r = tc.post(
            "/api/v1/auth/login",
            data={"username": "admin", "password": "bad"},
            headers={
                "X-Forwarded-For": "203.0.113.10",
                "True-Client-IP": "203.0.113.11",
                "CF-Connecting-IP": "203.0.113.12",
            },
        )
        assert r.status_code == 401

    r_spoof = tc.post(
        "/api/v1/auth/login",
        data={"username": "admin", "password": "bad"},
        headers={
            "X-Forwarded-For": "198.51.100.99",
            "True-Client-IP": "198.51.100.100",
            "CF-Connecting-IP": "198.51.100.101",
        },
    )
    assert r_spoof.status_code == 429


def test_excel_upload_validation_size_and_export_path_safety(monkeypatch, tmp_path):
    db = _FakeExcelDB()
    monkeypatch.setattr("app.api.v1.excel.get_db", lambda: db)
    monkeypatch.setenv("LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    get_settings.cache_clear()
    app.dependency_overrides[get_current_admin] = lambda: "admin"

    try:
        tc = TestClient(app)

        # Valid XLSX upload
        valid_xlsx = _build_synthetic_xlsx([_valid_row()])
        r_xlsx = tc.post(
            "/api/v1/excel/inspect",
            files={"file": ("synthetic.xlsx", io.BytesIO(valid_xlsx), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        assert r_xlsx.status_code == 200

        # Valid XLSM upload (validates macro-enabled extension handling)
        r_xlsm = tc.post(
            "/api/v1/excel/inspect",
            files={"file": ("synthetic.xlsm", io.BytesIO(valid_xlsx), "application/vnd.ms-excel.sheet.macroEnabled.12")},
        )
        assert r_xlsm.status_code == 200

        # Valid CSV upload
        csv_bytes = b"Sr.No,Bill Month,Bill No,Flat No\n"
        r_csv = tc.post(
            "/api/v1/excel/inspect",
            files={"file": ("synthetic.csv", io.BytesIO(csv_bytes), "text/csv")},
        )
        assert r_csv.status_code == 200

        # Malformed XLSX -> 400 with generic message
        r_bad_xlsx = tc.post(
            "/api/v1/excel/inspect",
            files={"file": ("corrupt.xlsx", io.BytesIO(b"not-a-zip-file"), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        assert r_bad_xlsx.status_code == 400
        assert "Invalid or corrupted spreadsheet" in r_bad_xlsx.json()["detail"]

        # Valid ZIP structure with malformed xl/workbook.xml -> 400 without parser internals
        bad_xml_buf = io.BytesIO()
        with zipfile.ZipFile(bad_xml_buf, "w") as zf:
            zf.writestr(
                "[Content_Types].xml",
                '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"></Types>',
            )
            zf.writestr("xl/workbook.xml", "<workbook><broken-unclosed-tag")
        r_bad_inner_xml = tc.post(
            "/api/v1/excel/inspect",
            files={"file": ("corrupt_inner.xlsx", io.BytesIO(bad_xml_buf.getvalue()), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        assert r_bad_inner_xml.status_code == 400
        assert "Invalid or corrupted spreadsheet" in r_bad_inner_xml.json()["detail"]

        # Malformed XLSM -> 400
        r_bad_xlsm = tc.post(
            "/api/v1/excel/inspect",
            files={"file": ("corrupt.xlsm", io.BytesIO(b"not-a-zip-file"), "application/vnd.ms-excel.sheet.macroEnabled.12")},
        )
        assert r_bad_xlsm.status_code == 400

        # Invalid UTF-8 CSV -> 400
        r_bad_csv = tc.post(
            "/api/v1/excel/inspect",
            files={"file": ("bad.csv", io.BytesIO(b"\xff\xfe\x00\x80"), "text/csv")},
        )
        assert r_bad_csv.status_code == 400

        # Oversized upload (> 4 MB) -> 413
        oversized = b"x" * (4 * 1024 * 1024 + 1024)
        r_big = tc.post(
            "/api/v1/excel/inspect",
            files={"file": ("big.csv", io.BytesIO(oversized), "text/csv")},
        )
        assert r_big.status_code == 413

        # Missing Excel export template -> 404 without internal path leakage
        missing_dir = tmp_path / "no_templates"
        missing_dir.mkdir()
        monkeypatch.setenv("TEMPLATES_DIR", str(missing_dir))
        get_settings.cache_clear()

        r_export = tc.get("/api/v1/excel/export?format=xlsm")
        assert r_export.status_code == 404
        assert str(missing_dir) not in r_export.text
        assert "Excel export template is missing" in r_export.json()["detail"]
    finally:
        app.dependency_overrides.clear()
        get_settings.cache_clear()


async def test_excel_upload_offloads_parsing_and_storage_without_blocking_event_loop(monkeypatch, tmp_path):
    db = _FakeExcelDB()
    monkeypatch.setattr("app.api.v1.excel.get_db", lambda: db)
    monkeypatch.setenv("LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    get_settings.cache_clear()
    app.dependency_overrides[get_current_admin] = lambda: "admin"

    main_thread_id = threading.get_ident()
    parse_thread_ids: list[int] = []
    storage_thread_ids: list[int] = []

    orig_parse = excel_service._parse_spreadsheet_bytes

    def slow_parse(ext: str, data: bytes):
        parse_thread_ids.append(threading.get_ident())
        time.sleep(0.15)
        return orig_parse(ext, data)

    def slow_put(self, key: str, data: bytes, content_type: str = "application/octet-stream"):
        storage_thread_ids.append(threading.get_ident())
        time.sleep(0.15)
        return key, "synthetic-sha"

    monkeypatch.setattr(excel_service, "_parse_spreadsheet_bytes", slow_parse)
    monkeypatch.setattr(excel_service.StorageService, "put_bytes", slow_put)

    try:
        valid_xlsx = _build_synthetic_xlsx([_valid_row()])
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
            ticks = 0

            async def heartbeat():
                nonlocal ticks
                for _ in range(5):
                    await asyncio.sleep(0.05)
                    ticks += 1

            start = time.perf_counter()
            results = await asyncio.gather(
                heartbeat(),
                ac.post(
                    "/api/v1/excel/inspect",
                    files={"file": ("a.xlsx", valid_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
                ),
                ac.post(
                    "/api/v1/excel/inspect",
                    files={"file": ("b.xlsx", valid_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
                ),
            )
            elapsed = time.perf_counter() - start

            assert ticks == 5
            assert elapsed < 0.55
            for r in results[1:]:
                assert r.status_code == 200
            assert all(tid != main_thread_id for tid in parse_thread_ids)
            assert all(tid != main_thread_id for tid in storage_thread_ids)
    finally:
        app.dependency_overrides.clear()
        get_settings.cache_clear()


async def test_session_lifetime_default_and_production_guard(monkeypatch):
    monkeypatch.delenv("ACCESS_TOKEN_EXPIRE_MINUTES", raising=False)
    s = Settings(_env_file=None)
    assert s.ACCESS_TOKEN_EXPIRE_MINUTES == 120

    # Production rejects excessively long token lifetime (e.g., 480)
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", "a-very-strong-production-secret-value")
    monkeypatch.setenv("ADMIN_PASSWORD", "StrongProdAdminPass!2026")
    monkeypatch.setenv("PROXY_SECRET", "StrongProdProxySecret!2026")
    monkeypatch.setenv("ACCESS_TOKEN_EXPIRE_MINUTES", "480")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError) as exc_info:
            async with lifespan(app):
                pass
        assert "ACCESS_TOKEN_EXPIRE_MINUTES" in str(exc_info.value)
    finally:
        get_settings.cache_clear()
