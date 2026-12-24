import asyncio
import io
import subprocess
import time
import zipfile
from datetime import date
from pathlib import Path
import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.core.security import get_current_admin
from app.main import app, lifespan
from app.services import billing_service, document_service
from app.services.document_service import (
    DocumentTemplateNotFoundError,
    PdfConversionError,
    PdfConversionUnavailableError,
    convert_docx_bytes_to_pdf,
)
from tests.test_phase1_financial_integrity import _FakeClient
from tests.test_phase2b_excel import _FakeExcelDB


@pytest.fixture
def reliability_client(monkeypatch, tmp_path):
    db = _FakeExcelDB()
    client = _FakeClient()
    monkeypatch.setattr("app.api.v1.billing.get_db", lambda: db)
    monkeypatch.setattr("app.api.v1.flats.get_db", lambda: db)
    monkeypatch.setattr("app.api.v1.payments.get_db", lambda: db)
    monkeypatch.setattr(billing_service, "get_client", lambda: client)
    monkeypatch.setenv("LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    get_settings.cache_clear()
    app.dependency_overrides[get_current_admin] = lambda: "admin"
    tc = TestClient(app)
    yield tc, db
    app.dependency_overrides.clear()
    get_settings.cache_clear()


def _create_synthetic_bill(tc: TestClient) -> str:
    flat_resp = tc.post("/api/v1/flats", json={"flat_number": "Z-910", "unit_area_sqft": "700.00"})
    assert flat_resp.status_code == 201
    flat_id = flat_resp.json()["id"]
    bill_resp = tc.post(
        "/api/v1/billing/bills",
        json={
            "flat_id": flat_id,
            "period_year": 2027,
            "period_month": 4,
            "bill_date": "2027-04-01",
            "line_items": [
                {"code": "maintenance_charges", "description": "Maintenance Charges", "amount": "750.00"}
            ],
        },
    )
    assert bill_resp.status_code == 201
    return bill_resp.json()["id"]


def test_pdf_conversion_success_with_mocked_libreoffice(monkeypatch):
    monkeypatch.setattr(document_service.shutil, "which", lambda _: "/usr/bin/soffice")

    def fake_run(cmd, **kwargs):
        outdir = Path(cmd[cmd.index("--outdir") + 1])
        (outdir / "document.pdf").write_bytes(b"%PDF-1.4\n%synthetic-ok\n")
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(document_service.subprocess, "run", fake_run)
    pdf_bytes = convert_docx_bytes_to_pdf(b"PK\x03\x04synthetic-docx")
    assert pdf_bytes.startswith(b"%PDF-1.4")


def test_libreoffice_missing_failed_timed_out_and_empty_output(monkeypatch):
    # 1. Missing binary via shutil.which
    monkeypatch.setattr(document_service.shutil, "which", lambda _: None)
    with pytest.raises(PdfConversionUnavailableError):
        convert_docx_bytes_to_pdf(b"dummy")

    # Binary appears available for remaining cases
    monkeypatch.setattr(document_service.shutil, "which", lambda _: "/usr/bin/soffice")

    # 2. Missing binary at execution time (FileNotFoundError)
    def raise_fnf(cmd, **kwargs):
        raise FileNotFoundError("soffice not found")

    monkeypatch.setattr(document_service.subprocess, "run", raise_fnf)
    with pytest.raises(PdfConversionUnavailableError):
        convert_docx_bytes_to_pdf(b"dummy")

    # 3. Non-zero exit (CalledProcessError)
    def raise_cpe(cmd, **kwargs):
        raise subprocess.CalledProcessError(returncode=1, cmd=cmd, stderr=b"/internal/secret/path")

    monkeypatch.setattr(document_service.subprocess, "run", raise_cpe)
    with pytest.raises(PdfConversionError) as exc_info:
        convert_docx_bytes_to_pdf(b"dummy")
    assert "/internal/secret/path" not in str(exc_info.value)

    # 4. Timeout (TimeoutExpired)
    def raise_timeout(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=60)

    monkeypatch.setattr(document_service.subprocess, "run", raise_timeout)
    with pytest.raises(PdfConversionError) as exc_timeout:
        convert_docx_bytes_to_pdf(b"dummy")
    assert "timed out" in str(exc_timeout.value).lower()

    # 5. Missing output file
    monkeypatch.setattr(
        document_service.subprocess,
        "run",
        lambda cmd, **kwargs: subprocess.CompletedProcess(cmd, 0),
    )
    with pytest.raises(PdfConversionError):
        convert_docx_bytes_to_pdf(b"dummy")

    # 6. Empty output file
    def write_empty(cmd, **kwargs):
        outdir = Path(cmd[cmd.index("--outdir") + 1])
        (outdir / "document.pdf").write_bytes(b"")
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(document_service.subprocess, "run", write_empty)
    with pytest.raises(PdfConversionError):
        convert_docx_bytes_to_pdf(b"dummy")


async def test_docx_first_endpoints_reject_pdf_and_serve_valid_docx_without_libreoffice(
    reliability_client, monkeypatch
):
    tc, db = reliability_client
    bill_id = _create_synthetic_bill(tc)

    # Simulate Render Native Python where LibreOffice is absent
    monkeypatch.setattr(document_service.shutil, "which", lambda _: None)

    # Production download endpoints reject format=pdf
    assert tc.get(f"/api/v1/billing/bills/{bill_id}/download?format=pdf").status_code == 422
    assert tc.get(f"/api/v1/payments/{bill_id}/receipt/download?format=pdf").status_code == 422

    # Bill DOCX download returns valid DOCX ZIP package without LibreOffice
    bill_dl = tc.get(f"/api/v1/billing/bills/{bill_id}/download?format=docx")
    assert bill_dl.status_code == 200
    with zipfile.ZipFile(io.BytesIO(bill_dl.content), "r") as z:
        assert "word/document.xml" in z.namelist()

    # Local-dev helper still maps LibreOffice failures safely without leaking paths
    monkeypatch.setattr(document_service.shutil, "which", lambda _: "/usr/bin/soffice")

    def raise_cpe(cmd, **kwargs):
        raise subprocess.CalledProcessError(returncode=2, cmd=cmd, stderr=b"/secret/internal/dir")

    monkeypatch.setattr(document_service.subprocess, "run", raise_cpe)
    with pytest.raises(PdfConversionError) as exc_info:
        await billing_service.render_and_store_bill_document(db, bill_id, fmt="pdf")
    assert "/secret/internal/dir" not in str(exc_info.value)


def test_missing_template_and_cwd_independent_resolution(reliability_client, monkeypatch, tmp_path):
    tc, _ = reliability_client
    bill_id = _create_synthetic_bill(tc)

    # Works even when process CWD is changed away from backend/
    monkeypatch.chdir(tmp_path)
    ok_resp = tc.get(f"/api/v1/billing/bills/{bill_id}/download?format=docx")
    assert ok_resp.status_code == 200

    # Missing template returns controlled 500 without leaking filesystem path
    missing_dir = tmp_path / "missing_templates"
    missing_dir.mkdir()
    monkeypatch.setenv("TEMPLATES_DIR", str(missing_dir))
    get_settings.cache_clear()

    err_resp = tc.get(f"/api/v1/billing/bills/{bill_id}/download?format=docx")
    assert err_resp.status_code == 500
    assert str(missing_dir) not in err_resp.text


async def test_concurrent_document_requests_do_not_block_event_loop(monkeypatch, tmp_path):
    db = _FakeExcelDB()
    client = _FakeClient()
    monkeypatch.setattr("app.api.v1.billing.get_db", lambda: db)
    monkeypatch.setattr("app.api.v1.flats.get_db", lambda: db)
    monkeypatch.setattr(billing_service, "get_client", lambda: client)
    monkeypatch.setenv("LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    get_settings.cache_clear()
    app.dependency_overrides[get_current_admin] = lambda: "admin"

    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
            flat_resp = await ac.post("/api/v1/flats", json={"flat_number": "Z-911", "unit_area_sqft": "720.00"})
            flat_id = flat_resp.json()["id"]
            bill_resp = await ac.post(
                "/api/v1/billing/bills",
                json={
                    "flat_id": flat_id,
                    "period_year": 2027,
                    "period_month": 5,
                    "bill_date": "2027-05-01",
                    "line_items": [
                        {"code": "maintenance_charges", "description": "Maintenance Charges", "amount": "750.00"}
                    ],
                },
            )
            bill_id = bill_resp.json()["id"]

            real_render = billing_service.render_bill_docx_from_template

            def slow_docx_renderer(template_path: Path, context: dict) -> bytes:
                time.sleep(0.25)
                return real_render(template_path, context)

            monkeypatch.setattr(billing_service, "render_bill_docx_from_template", slow_docx_renderer)

            ticks = 0

            async def heartbeat():
                nonlocal ticks
                for _ in range(5):
                    await asyncio.sleep(0.04)
                    ticks += 1

            start = time.perf_counter()
            results = await asyncio.gather(
                heartbeat(),
                ac.get(f"/api/v1/billing/bills/{bill_id}/download?format=docx"),
                ac.get(f"/api/v1/billing/bills/{bill_id}/download?format=docx"),
                ac.get(f"/api/v1/billing/bills/{bill_id}/download?format=docx"),
            )
            elapsed = time.perf_counter() - start

            assert ticks == 5
            # 3 x 0.25s running concurrently should finish well under sequential 0.75s
            assert elapsed < 0.65
            for r in results[1:]:
                assert r.status_code == 200
                assert zipfile.is_zipfile(io.BytesIO(r.content))
    finally:
        app.dependency_overrides.clear()
        get_settings.cache_clear()


async def test_production_startup_rejects_default_secrets(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", "dev-secret-change-in-production")
    monkeypatch.setenv("ADMIN_PASSWORD", "admin123")
    get_settings.cache_clear()

    try:
        with pytest.raises(RuntimeError) as exc_info:
            async with lifespan(app):
                pass
        msg = str(exc_info.value)
        assert "SECRET_KEY" in msg
        assert "ADMIN_PASSWORD" in msg
        # Secret values must never appear in startup errors
        assert "dev-secret-change-in-production" not in msg
        assert "admin123" not in msg
    finally:
        get_settings.cache_clear()


async def test_development_startup_remains_functional(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    get_settings.cache_clear()

    async def fake_connect_db():
        return _FakeExcelDB()

    async def fake_noop(*_args, **_kwargs):
        return None

    monkeypatch.setattr("app.main.connect_db", fake_connect_db)
    monkeypatch.setattr("app.main.ensure_indexes", fake_noop)
    monkeypatch.setattr("app.main._bootstrap_defaults", fake_noop)
    monkeypatch.setattr("app.main.close_db", fake_noop)

    try:
        async with lifespan(app):
            pass
    finally:
        get_settings.cache_clear()
