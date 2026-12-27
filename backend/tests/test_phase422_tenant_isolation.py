import io
from unittest.mock import MagicMock, patch

import pytest
from bson import ObjectId
from fastapi.testclient import TestClient

from app.core.rbac import ROLE_SOCIETY_ADMIN
from app.core.security import create_access_token
from app.main import app
from app.schemas.payment import HistoricalDuplicateResolutionRequest
from app.services.audit_service import list_audit_logs, write_audit_log
from app.services.excel_service import commit_import_batch, export_workbook, inspect_and_stage_excel
from app.services.payment_service import IdempotencyConflictError
from app.services.reconciliation_service import resolve_historical_duplicate
from tests.test_phase2b_excel import _build_synthetic_xlsx, _valid_row
from tests.test_phase42_tenancy_rbac import _make_fake_db


@pytest.mark.asyncio
async def test_excel_cross_society_import_and_export_isolation(tmp_path):
    db, ids = _make_fake_db()
    fake_session = MagicMock()
    fake_client = MagicMock()
    fake_client.start_session.return_value.__aenter__.return_value = fake_session

    xlsx_bytes = _build_synthetic_xlsx([_valid_row(flat_no="C-301", bill_no="2612901")])

    with patch("app.services.excel_service.get_client", return_value=fake_client), \
         patch("app.services.storage_service.StorageService.put_bytes", side_effect=lambda k, d, *a, **kw: (k, "hash")):
        staged = await inspect_and_stage_excel(db, "soc1.xlsx", xlsx_bytes, society_id=ids.soc1)
        assert db.import_batches.docs[-1]["society_id"] == ids.soc1
        assert db.import_batches.docs[-1]["storage_key"].startswith(f"{ids.soc1}/imports/")

        # Society 2 cannot commit Society 1's staged batch
        with pytest.raises(ValueError, match="Import batch not found"):
            await commit_import_batch(db, staged["batch_id"], actor="admin2", society_id=ids.soc2)

        # Society 1 commits successfully and tags all created records with soc1
        summary = await commit_import_batch(db, staged["batch_id"], actor="admin1", society_id=ids.soc1)
        assert summary["bills_created"] == 1
        imported_flat = next(f for f in db.flats.docs if f["flat_number"] == "C-301")
        assert imported_flat["society_id"] == ids.soc1

    # Export isolation via API: Society 2 only receives Society 2 bills (not C-301 from Society 1)
    soc2_tok = create_access_token("admin2", society_id=str(ids.soc2), role=ROLE_SOCIETY_ADMIN)
    with patch("app.core.security.get_db", return_value=db), \
         patch("app.api.v1.excel.get_db", return_value=db):
        client = TestClient(app)
        resp = client.get(
            "/api/v1/excel/export?format=csv",
            headers={"Authorization": f"Bearer {soc2_tok}"},
        )
        assert resp.status_code == 200
        csv_text = resp.content.decode("utf-8")
        assert "C-301" not in csv_text


@pytest.mark.asyncio
async def test_audit_service_society_assignment_and_isolation():
    db, ids = _make_fake_db()
    await write_audit_log(db, action="soc1.event", entity_type="bill", society_id=ids.soc1, actor="admin1")
    await write_audit_log(db, action="soc2.event", entity_type="bill", society_id=ids.soc2, actor="admin2")
    await write_audit_log(db, action="platform.event", entity_type="society", society_id=None, actor="super")

    soc1_logs = await list_audit_logs(db, society_id=ids.soc1, is_platform_admin=False)
    assert [l["action"] for l in soc1_logs] == ["soc1.event"]
    assert soc1_logs[0]["scope"] == "society"

    plat_logs = await list_audit_logs(db, society_id=None, is_platform_admin=True)
    assert len(plat_logs) == 3
    assert any(l["scope"] == "platform" and l["society_id"] is None for l in plat_logs)

    with pytest.raises(PermissionError):
        await list_audit_logs(db, society_id=None, is_platform_admin=False)


@pytest.mark.asyncio
async def test_reconciliation_idempotency_isolated_across_societies():
    db, ids = _make_fake_db()
    # Prepare two historical unallocated payments (one in soc1, one in soc2)
    await db.bills.update_one({"_id": ids.bill1_s1}, {"$set": {"balance_reconciled": False, "balance_due": None, "status": "unreconciled_historical", "unallocated_paid_amount": "500.00"}})
    await db.bills.update_one({"_id": ids.bill1_s2}, {"$set": {"balance_reconciled": False, "balance_due": None, "status": "unreconciled_historical", "unallocated_paid_amount": "800.00"}})
    await db.payments.update_one({"_id": ids.pay1_s1}, {"$set": {"entry_type": "historical_import", "allocation_mode": "UNALLOCATED_HISTORICAL", "allocation_status": "unallocated", "possible_duplicate": True, "duplicate_review_status": "pending_review"}})
    await db.payments.update_one({"_id": ids.pay1_s2}, {"$set": {"entry_type": "historical_import", "allocation_mode": "UNALLOCATED_HISTORICAL", "allocation_status": "unallocated", "possible_duplicate": True, "duplicate_review_status": "pending_review"}})
    assert db.payments.docs[0]["possible_duplicate"] is True

    fake_session = MagicMock()
    fake_client = MagicMock()
    fake_client.start_session.return_value.__aenter__.return_value = fake_session

    shared_key = "shared-dup-resolve-key"
    req_s1 = HistoricalDuplicateResolutionRequest(idempotency_key=shared_key, decision="confirm_valid", reason="Verified s1")
    req_s2 = HistoricalDuplicateResolutionRequest(idempotency_key=shared_key, decision="void_duplicate", reason="Duplicate s2")

    with patch("app.services.reconciliation_service.get_client", return_value=fake_client):
        res1 = await resolve_historical_duplicate(db, str(ids.pay1_s1), req_s1, actor="admin1", society_id=ids.soc1)
        res2 = await resolve_historical_duplicate(db, str(ids.pay1_s2), req_s2, actor="admin2", society_id=ids.soc2)

        assert res1["decision"] == "confirm_valid"
        assert res2["decision"] == "void_duplicate"
        assert len(db.reconciliation_operations.docs) == 2
        assert db.reconciliation_operations.docs[0]["society_id"] == ids.soc1
        assert db.reconciliation_operations.docs[1]["society_id"] == ids.soc2

        # Same society reusing same key with different payload still raises 409 conflict
        with pytest.raises(IdempotencyConflictError):
            await resolve_historical_duplicate(
                db,
                str(ids.pay1_s1),
                HistoricalDuplicateResolutionRequest(idempotency_key=shared_key, decision="void_duplicate", reason="Tampered"),
                actor="admin1",
                society_id=ids.soc1,
            )
