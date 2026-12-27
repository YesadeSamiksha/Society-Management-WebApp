# SocietyDesk — Milestone 4.2.2: Remaining Tenant Isolation Gaps Closeout

**Status:** **CLOSED — ALL IDENTIFIED TENANT-ISOLATION GAPS RESOLVED.**

---

## 1. Fixes Implemented

### 1.1 Excel Operations (`backend/app/api/v1/excel.py`, `backend/app/services/excel_service.py`)
- Replaced router-level `get_current_admin` with `require_permission("excel:import")` (`/inspect`, `/import/{batch_id}`) and `require_permission("excel:export")` (`/export`), passing `society_id=auth.society_id`.
- Updated `inspect_and_stage_excel`, `commit_import_batch`, and `export_workbook` to accept `society_id: Optional[ObjectId] = None`:
  - `import_batches` records store `society_id` and prefix `storage_key` via `tenant_storage_key(society_id, ...)`.
  - `commit_import_batch` scopes batch lookup, flat/resident/bill/payment lookups by `tenant_query(eff_society_id, ...)` and assigns `society_id` on all newly inserted records.
  - `export_workbook` exports only `tenant_query(society_id)` bills, flats, residents, and payments.
  - Preserved positional A–AK Excel mapping, legacy accounting convention, XLSM macro/filter/x14 preservation, and `UNALLOCATED_HISTORICAL` payment safeguards.

### 1.2 Audit Service (`backend/app/services/audit_service.py` + All Callers)
- Updated `write_audit_log(...)` to accept `society_id: Optional[ObjectId] = None` and `scope: Optional[str] = None` (`"society"` when `society_id` is set, `"platform"` when `None`), persisting append-only, allowlisted non-PII metadata.
- Added `list_audit_logs(db, *, society_id=None, is_platform_admin=False, limit=200)` enforcing tenant isolation (`PermissionError` if non-platform-admin lacks `society_id`).
- Updated all callers in `flats.py`, `billing_service.py`, `payment_service.py`, `credit_service.py`, `reconciliation_service.py`, and `excel_service.py` to pass `society_id`.

### 1.3 Reconciliation Idempotency (`backend/app/services/reconciliation_service.py`, `backend/app/db/indexes.py`)
- Scoped `reconciliation_operations` pre-checks and in-transaction `idempotency_key` lookups with `tenant_query(society_id, {"idempotency_key": req.idempotency_key})`.
- Persisted `society_id` on `reconciliation_operations` documents when `eff_society_id` is present.
- Added compound index `(society_id, idempotency_key)` on `reconciliation_operations` and `(society_id, created_at)` on `audit_logs` in `indexes.py` without dropping legacy indexes.

---

## 2. Files Changed
- `backend/app/api/v1/excel.py`
- `backend/app/services/excel_service.py`
- `backend/app/services/audit_service.py`
- `backend/app/services/reconciliation_service.py`
- `backend/app/services/billing_service.py`
- `backend/app/services/payment_service.py`
- `backend/app/services/credit_service.py`
- `backend/app/api/v1/flats.py`
- `backend/app/db/indexes.py`
- `backend/tests/test_phase42_tenancy_rbac.py` (test helper updates)
- `backend/tests/test_phase422_tenant_isolation.py` (new test suite)

---

## 3. Tests Executed & Results
- `backend\.venv\Scripts\python.exe -m pytest backend/tests --ignore=backend/tests/integration -q`: **92 passed** in 19.39s.
  - Covers Excel cross-society import/export isolation, `audit_logs` society vs platform scoping, cross-society reconciliation `idempotency_key` isolation + same-society `409` conflict enforcement, and all 89 prior unit/security/financial tests.

---

## 4. Remaining Gaps & Production-Readiness Assessment
- **Unverified Live Atlas Integration:** `backend/tests/integration/` was not executed in this milestone per restriction against Atlas connections.
- **Legacy Global Unique Indexes:** Legacy indexes (`flats.flat_number_1`, `bills.bill_number_1`, `receipts.receipt_number_1`, `reconciliation_operations.uniq_recon_idempotency_key`) remain in `indexes.py` until production backfill completes and `drop_legacy_global_indexes(..., dry_run=False, approved=True)` is explicitly approved.
- **Assessment:** **READY FOR PHASE 4.3** (Society Structure, Billing Config & Accounting Modules). All backend API routers and services now enforce server-derived `society_id` tenant isolation.
