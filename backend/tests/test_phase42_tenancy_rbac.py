from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from bson import ObjectId
from fastapi.testclient import TestClient

from app.core.rbac import (
    ROLE_ACCOUNTANT,
    ROLE_PLATFORM_ADMIN,
    ROLE_RESIDENT,
    ROLE_SOCIETY_ADMIN,
    ROLE_STAFF,
)
from app.core.security import create_access_token
from app.db.migrations.m001_multi_society_foundation import (
    drop_legacy_global_indexes,
    run_m001_migration,
)
from app.db.tenant import tenant_counter_id, tenant_query, tenant_storage_key
from app.main import app


class _InMemoryCursor:
    def __init__(self, docs):
        self._docs = list(docs)

    def sort(self, key, direction=1):
        if isinstance(key, list):
            for k, d in reversed(key):
                self._docs.sort(key=lambda doc: str(doc.get(k, "")), reverse=(d < 0))
        else:
            self._docs.sort(key=lambda d: str(d.get(key, "")), reverse=(direction < 0))
        return self

    async def to_list(self, length=1000):
        return self._docs[:length]


class _InMemoryCollection:
    def __init__(self, initial=None):
        self.docs = list(initial or [])
        self.indexes = {"_id_": {}}

    def _matches(self, doc, filt):
        for k, v in (filt or {}).items():
            if k == "$or":
                if not any(self._matches(doc, sub) for sub in v):
                    return False
                continue
            val = doc.get(k)
            if isinstance(v, dict):
                if "$exists" in v:
                    exists = k in doc
                    if exists != v["$exists"]:
                        return False
                if "$in" in v and val not in v["$in"]:
                    return False
                if "$nin" in v and val in v["$nin"]:
                    return False
                if "$ne" in v and val == v["$ne"]:
                    return False
            elif val != v:
                return False
        return True

    async def find_one(self, filt=None, session=None):
        for d in self.docs:
            if self._matches(d, filt):
                return d
        return None

    def find(self, filt=None, session=None):
        return _InMemoryCursor([d for d in self.docs if self._matches(d, filt)])

    async def count_documents(self, filt=None):
        return sum(1 for d in self.docs if self._matches(d, filt))

    async def distinct(self, field, filt=None):
        return list({d[field] for d in self.docs if self._matches(d, filt) and field in d})

    async def insert_one(self, doc, session=None):
        copy = dict(doc)
        if "_id" not in copy:
            copy["_id"] = ObjectId()
        self.docs.append(copy)
        return SimpleNamespace(inserted_id=copy["_id"])

    async def update_one(self, filt, update, session=None):
        for d in self.docs:
            if self._matches(d, filt):
                for k, v in update.get("$set", {}).items():
                    d[k] = v
                for k, v in update.get("$inc", {}).items():
                    d[k] = d.get(k, 0) + v
                return SimpleNamespace(matched_count=1, modified_count=1)
        return SimpleNamespace(matched_count=0, modified_count=0)

    async def find_one_and_update(self, filt, update, upsert=False, return_document=None, session=None):
        target = None
        for d in self.docs:
            if self._matches(d, filt):
                target = d
                break
        if target is None:
            if not upsert:
                return None
            target = dict(filt)
            self.docs.append(target)
        for k, v in update.get("$set", {}).items():
            target[k] = v
        for k, v in update.get("$inc", {}).items():
            target[k] = target.get(k, 0) + v
        return target

    async def update_many(self, filt, update):
        count = 0
        for d in self.docs:
            if self._matches(d, filt):
                for k, v in update.get("$set", {}).items():
                    d[k] = v
                count += 1
        return SimpleNamespace(matched_count=count, modified_count=count)

    async def create_indexes(self, indexes):
        return [getattr(idx, "document", {}).get("name", "idx") for idx in indexes]

    async def index_information(self):
        return dict(self.indexes)

    async def drop_index(self, name):
        self.indexes.pop(name, None)


def _make_fake_db():
    soc1 = ObjectId()
    soc2 = ObjectId()
    flat1_s1 = ObjectId()
    flat2_s1 = ObjectId()
    flat1_s2 = ObjectId()
    pay1_s1 = ObjectId()
    pay1_s2 = ObjectId()
    bill1_s1 = ObjectId()
    bill1_s2 = ObjectId()
    now = datetime.now(timezone.utc)

    db = MagicMock()
    db.societies = _InMemoryCollection([
        {"_id": soc1, "code": "soc-alpha", "name": "Alpha CHS", "financial_year_start": "04-01", "status": "Active", "created_at": now, "updated_at": now},
        {"_id": soc2, "code": "soc-beta", "name": "Beta CHS", "financial_year_start": "04-01", "status": "Active", "created_at": now, "updated_at": now},
    ])
    db.flats = _InMemoryCollection([
        {"_id": flat1_s1, "society_id": soc1, "flat_number": "A-101", "unit_area_sqft": "1000", "created_at": now},
        {"_id": flat2_s1, "society_id": soc1, "flat_number": "A-102", "unit_area_sqft": "1000", "created_at": now},
        {"_id": flat1_s2, "society_id": soc2, "flat_number": "A-101", "unit_area_sqft": "1200", "created_at": now},
    ])
    db.residents = _InMemoryCollection([])
    db.bills = _InMemoryCollection([
        {"_id": bill1_s1, "society_id": soc1, "flat_id": flat1_s1, "bill_number": "2612001", "period_year": 2026, "period_month": 12, "bill_month_label": "Dec 2026", "bill_date": now, "previous_outstanding_principal": "0.00", "current_charges": "1500.00", "accumulated_interest": "0.00", "total_payable": "1500.00", "paid_principal": "0.00", "paid_interest": "0.00", "paid_current_charges": "500.00", "paid_amount": "500.00", "balance_due": "1000.00", "status": "partial", "distribution_status": "distributed", "version": 1, "generated_at": now},
        {"_id": bill1_s2, "society_id": soc2, "flat_id": flat1_s2, "bill_number": "2612001", "period_year": 2026, "period_month": 12, "bill_month_label": "Dec 2026", "bill_date": now, "previous_outstanding_principal": "0.00", "current_charges": "2000.00", "accumulated_interest": "0.00", "total_payable": "2000.00", "paid_principal": "0.00", "paid_interest": "0.00", "paid_current_charges": "0.00", "paid_amount": "0.00", "balance_due": "2000.00", "status": "pending", "distribution_status": "distributed", "version": 1, "generated_at": now},
    ])
    db.payments = _InMemoryCollection([
        {"_id": pay1_s1, "society_id": soc1, "flat_id": flat1_s1, "bill_id": bill1_s1, "entry_type": "payment", "receipt_number": "RCPT-2026-00001", "amount": "500.00", "payment_mode": "UPI", "allocation_mode": "MANUAL", "policy_version": 1, "effective_payment_date": now, "recorded_at": now},
        {"_id": pay1_s2, "society_id": soc2, "flat_id": flat1_s2, "bill_id": bill1_s2, "entry_type": "payment", "receipt_number": "RCPT-2026-00001", "amount": "800.00", "payment_mode": "NEFT", "allocation_mode": "MANUAL", "policy_version": 1, "effective_payment_date": now, "recorded_at": now},
    ])
    db.payment_allocations = _InMemoryCollection([])
    db.receipts = _InMemoryCollection([])
    db.interest_ledger = _InMemoryCollection([])
    db.credit_transactions = _InMemoryCollection([])
    db.reconciliation_operations = _InMemoryCollection([])
    db.bill_distributions = _InMemoryCollection([])
    db.import_batches = _InMemoryCollection([])
    db.audit_logs = _InMemoryCollection([])
    db.admin_users = _InMemoryCollection([])
    db.billing_settings = _InMemoryCollection([])
    db.login_rate_limits = _InMemoryCollection([])
    db.revoked_tokens = _InMemoryCollection([])
    db.counters = _InMemoryCollection([])
    db.users = _InMemoryCollection([])
    db.roles = _InMemoryCollection([])
    db.wings = _InMemoryCollection([])
    db.committee_members = _InMemoryCollection([])
    db.staff = _InMemoryCollection([])
    db.vendors = _InMemoryCollection([])
    db.maintenance_configs = _InMemoryCollection([])
    db.member_ledger_entries = _InMemoryCollection([])

    return db, SimpleNamespace(
        soc1=soc1, soc2=soc2, flat1_s1=flat1_s1, flat2_s1=flat2_s1, flat1_s2=flat1_s2,
        pay1_s1=pay1_s1, pay1_s2=pay1_s2, bill1_s1=bill1_s1, bill1_s2=bill1_s2,
    )


def test_tenant_helpers():
    sid = ObjectId()
    assert tenant_query(sid, {"status": "Active"}) == {"status": "Active", "society_id": sid}
    assert tenant_query(None, {"status": "Active"}) == {"status": "Active"}
    assert tenant_counter_id(sid, "receipt_2026") == f"{sid}:receipt_2026"
    assert tenant_counter_id(None, "receipt_2026") == "receipt_2026"
    assert tenant_storage_key(sid, "bills/b1.docx") == f"{sid}/bills/b1.docx"
    assert tenant_storage_key(sid, f"{sid}/bills/b1.docx") == f"{sid}/bills/b1.docx"


def test_society_creation_and_cross_society_isolation():
    db, ids = _make_fake_db()
    platform_tok = create_access_token("super", role=ROLE_PLATFORM_ADMIN)
    soc1_admin_tok = create_access_token("admin1", society_id=str(ids.soc1), role=ROLE_SOCIETY_ADMIN)

    with patch("app.core.security.get_db", return_value=db), \
         patch("app.api.v1.societies.get_db", return_value=db), \
         patch("app.api.v1.flats.get_db", return_value=db), \
         patch("app.api.v1.payments.get_db", return_value=db):
        client = TestClient(app)

        # Platform admin can create a new society
        r_create = client.post(
            "/api/v1/societies",
            json={"code": "soc-gamma", "name": "Gamma Residency CHS"},
            headers={"Authorization": f"Bearer {platform_tok}"},
        )
        assert r_create.status_code == 201
        assert r_create.json()["code"] == "soc-gamma"

        # Society admin cannot create societies
        r_denied = client.post(
            "/api/v1/societies",
            json={"code": "soc-delta", "name": "Delta CHS"},
            headers={"Authorization": f"Bearer {soc1_admin_tok}"},
        )
        assert r_denied.status_code == 403

        # Society 1 admin cannot read Society 2 profile
        r_cross_soc = client.get(
            f"/api/v1/societies/{ids.soc2}",
            headers={"Authorization": f"Bearer {soc1_admin_tok}"},
        )
        assert r_cross_soc.status_code == 403

        # Society 1 admin only sees Society 1 flats (2 flats, not Society 2's flat)
        r_flats = client.get("/api/v1/flats", headers={"Authorization": f"Bearer {soc1_admin_tok}"})
        assert r_flats.status_code == 200
        assert len(r_flats.json()) == 2

        # Society 1 admin cannot access Society 2 flat or payment by ID
        assert client.get(f"/api/v1/flats/{ids.flat1_s2}", headers={"Authorization": f"Bearer {soc1_admin_tok}"}).status_code == 404
        assert client.get(f"/api/v1/payments/{ids.pay1_s2}", headers={"Authorization": f"Bearer {soc1_admin_tok}"}).status_code == 404


def test_resident_flat_authorization_and_rbac_permissions():
    db, ids = _make_fake_db()
    resident_tok = create_access_token(
        "res_a101",
        society_id=str(ids.soc1),
        role=ROLE_RESIDENT,
        flat_ids=[str(ids.flat1_s1)],
    )
    staff_tok = create_access_token("guard1", society_id=str(ids.soc1), role=ROLE_STAFF)
    acct_tok = create_access_token("acct1", society_id=str(ids.soc1), role=ROLE_ACCOUNTANT)

    with patch("app.core.security.get_db", return_value=db), \
         patch("app.api.v1.flats.get_db", return_value=db), \
         patch("app.api.v1.payments.get_db", return_value=db), \
         patch("app.api.v1.billing.get_db", return_value=db), \
         patch("app.api.v1.reconciliation.get_db", return_value=db):
        client = TestClient(app)

        # Resident /auth/me reflects role & flat_ids
        r_me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {resident_tok}"})
        assert r_me.status_code == 200
        assert r_me.json()["role"] == ROLE_RESIDENT
        assert r_me.json()["flat_ids"] == [str(ids.flat1_s1)]

        # Resident can view own flat's payments & bills
        assert client.get(f"/api/v1/payments/{ids.pay1_s1}", headers={"Authorization": f"Bearer {resident_tok}"}).status_code == 200
        r_bills = client.get("/api/v1/billing/bills", headers={"Authorization": f"Bearer {resident_tok}"})
        assert r_bills.status_code == 200
        assert len(r_bills.json()) == 1

        # Resident cannot create flats or access other society's payment
        assert client.post("/api/v1/flats", json={"flat_number": "Z-999", "unit_area_sqft": "900"}, headers={"Authorization": f"Bearer {resident_tok}"}).status_code == 403
        assert client.get(f"/api/v1/payments/{ids.pay1_s2}", headers={"Authorization": f"Bearer {resident_tok}"}).status_code == 404

        # Staff cannot create bills; Accountant cannot reverse payments or approve credits
        assert client.post("/api/v1/billing/bills", json={}, headers={"Authorization": f"Bearer {staff_tok}"}).status_code == 403
        assert client.post(f"/api/v1/payments/{ids.pay1_s1}/reverse", json={"idempotency_key": "k1", "reason": "test"}, headers={"Authorization": f"Bearer {acct_tok}"}).status_code == 403
        assert client.post(f"/api/v1/reconciliation/credits/{ids.bill1_s1}/apply", json={"amount": "100", "reason": "test", "idempotency_key": "k2"}, headers={"Authorization": f"Bearer {acct_tok}"}).status_code == 403


def test_legacy_admin_token_compatibility():
    db, _ids = _make_fake_db()
    legacy_tok = create_access_token("admin")
    with patch("app.core.security.get_db", return_value=db):
        client = TestClient(app)
        r = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {legacy_tok}"})
        assert r.status_code == 200
        assert r.json()["username"] == "admin"
        assert r.json()["role"] == ROLE_SOCIETY_ADMIN


@pytest.mark.asyncio
async def test_migration_dry_run_and_gated_legacy_index_drop():
    db, ids = _make_fake_db()
    orphan_resident_id = ObjectId()
    missing_flat_id = ObjectId()
    # Add legacy records without society_id + one orphaned resident
    await db.flats.insert_one({"_id": ObjectId(), "flat_number": "LEG-1"})
    await db.residents.insert_one({"_id": orphan_resident_id, "flat_id": missing_flat_id, "full_name": "Orphan"})
    await db.counters.insert_one({"_id": "receipt_2026", "seq": 42})

    # Dry-run must NOT mutate records
    dry = await run_m001_migration(db, dry_run=True, society_code="soc-alpha")
    assert dry["dry_run"] is True
    assert dry["counters"]["migrated"] == 1
    assert any(a["id"] == str(orphan_resident_id) for a in dry["ambiguous_records"])
    assert await db.flats.count_documents({"society_id": {"$exists": False}}) == 1
    assert await db.counters.find_one({"_id": f"{ids.soc1}:receipt_2026"}) is None

    # Apply mode backfills valid flats and migrates counters without touching orphan
    applied = await run_m001_migration(db, dry_run=False, society_code="soc-alpha")
    assert applied["dry_run"] is False
    assert applied["indexes_ensured"] is True
    assert await db.flats.count_documents({"society_id": {"$exists": False}}) == 0
    assert await db.residents.count_documents({"society_id": {"$exists": False}}) == 1
    scoped_counter = await db.counters.find_one({"_id": f"{ids.soc1}:receipt_2026"})
    assert scoped_counter is not None and scoped_counter["seq"] == 42

    # Legacy index drop must refuse when approved=False
    with pytest.raises(RuntimeError):
        await drop_legacy_global_indexes(db, dry_run=False, approved=False)
