# SocietyDesk — Phase 4.2 Implementation Report

**Scope:** Foundation, Multi-Society Tenancy, RBAC Authentication Upgrade & Idempotent Migration Preparation.

---

## 1. Files Created and Modified

### Created
- `backend/app/core/rbac.py`: Canonical roles (`PLATFORM_ADMIN`, `SOCIETY_ADMIN`, `COMMITTEE_MEMBER`, `ACCOUNTANT`, `STAFF`, `RESIDENT`), permission set, `AuthContext`, `permissions_for_role`.
- `backend/app/db/tenant.py`: `tenant_query`, `tenant_counter_id`, and `tenant_storage_key` helpers.
- `backend/app/schemas/society.py`: `SocietyCreateRequest`, `SocietyUpdateRequest`, `SocietyResponse`.
- `backend/app/services/society_service.py`: `ensure_default_society`, `create_society`, `list_societies`, `get_society_by_id`, `update_society` with cross-society access rejection.
- `backend/app/api/v1/societies.py`: `GET/POST /api/v1/societies`, `GET/PATCH /api/v1/societies/{society_id}`.
- `backend/app/db/migrations/__init__.py` & `backend/app/db/migrations/m001_multi_society_foundation.py`: Versioned, idempotent migration with `dry_run=True` default, ambiguous record detection, counter migration, compound index creation, and explicitly gated `drop_legacy_global_indexes`.
- `backend/tests/test_phase42_tenancy_rbac.py`: Multi-society isolation, RBAC, resident flat-level authorization, legacy admin compatibility, and migration dry-run tests.

### Modified
- `backend/app/core/security.py`: Extended `create_access_token` with `uid`, `society_id`, `role`, `flat_ids`; added `get_current_auth_context`, `require_permission`, `assert_resident_flat_access`; preserved `get_current_admin` and `app.dependency_overrides[get_current_admin]` test compatibility.
- `backend/app/api/v1/auth.py`: Updated `/login` to check `users` (with optional `society_code`) and `admin_users` fallback, returning `role` and `society_id`; updated `/me` to return `role`, `permissions`, `society_id`, `flat_ids`, `csrf_token`.
- `backend/app/api/v1/router.py`: Registered `societies.router`.
- `backend/app/main.py`: Updated `_bootstrap_defaults` to ensure default `societies` record, `users` admin record, and `society_id`-tagged `billing_settings`.
- `backend/app/db/indexes.py`: Added `societies`, `roles`, `users` indexes and `society_id`-prefixed compound indexes without dropping legacy indexes.
- `backend/app/api/v1/reconciliation.py`: Deduplicated `/credits*` routes and added `require_permission(...)` + `society_id` scoping.
- `backend/app/api/v1/flats.py`, `billing.py`, `payments.py`, `summaries.py`: Added `require_permission(...)`, `tenant_query(auth.society_id, ...)`, `society_id` assignment on creates, and `assert_resident_flat_access` on resident-accessible bill/payment endpoints.
- `backend/app/services/billing_service.py`, `payment_service.py`, `credit_service.py`, `reconciliation_service.py`: Added optional `society_id: ObjectId | None = None`, tenant-scoped queries, `{society_id}:` counter keys, and `{society_id}/` storage key prefixes.

---

## 2. Society Tenancy Architecture
- `society_id` is derived exclusively from authenticated server-side `AuthContext` (JWT claims or `users`/default society lookup), never trusted from client request bodies.
- Sequence counters in `db.counters` use `tenant_counter_id(society_id, base_id)` (`{society_id}:bill_{YYYY}_{MM}`, `{society_id}:receipt_{YYYY}`).
- New DOCX storage keys use `tenant_storage_key(society_id, key)` (`{society_id}/bills/...`, `{society_id}/receipts/...`).
- Existing canonical `bills` field names (`accumulated_interest`, `approved_credit_applied`, `remaining_advance_credit`, `paid_principal`, `paid_interest`, `paid_current_charges`) and `Decimal128` arithmetic remain untouched.

---

## 3. Authentication & RBAC Changes
- Preserved `__Host-access_token` HttpOnly cookie, `jti` revocation (`revoked_tokens`), HMAC-SHA256 CSRF bound to `jti`, `X-Proxy-Secret`, `Origin` checks, and `login_rate_limits`.
- Added 6 canonical roles and 21 fine-grained permissions in `rbac.py`.
- `RESIDENT` callers are blocked from admin endpoints (`403`) and restricted to `flat_id in auth.flat_ids` on bill/payment reads and downloads.

---

## 4. Migration Script & Dry-Run Behavior
- `m001_multi_society_foundation.py` defaults to `dry_run=True` (zero DB writes), detects orphaned `residents`/`bills`/`payments` with missing/invalid `flat_id`, reports before/after counts per collection, migrates `counters` without resetting `seq`, and keeps `drop_legacy_global_indexes` behind `dry_run=False, approved=True`.
- Verified via unit test `test_migration_dry_run_and_gated_legacy_index_drop` against in-memory collections (not executed against MongoDB Atlas or production).

---

## 5. Test Results
- `backend\.venv\Scripts\python.exe -m pytest backend/tests --ignore=backend/tests/integration -q`: **84 passed** (79 existing unit tests + 5 new Phase 4.2 test functions) in 15.43s.

---

## 6. Known Limitations & Remaining Risks
- `excel.py` / `excel_service.py` still run under admin-only `get_current_admin` and have not yet been wired to `society_id`-scoped `import_batches` commits.
- User & role management CRUD (`/api/v1/admin/users`, `/roles`), society wings/committee/staff/vendors, double-entry accounting, and operations/communication modules are scheduled for subsequent Milestone 4 phases.
- Legacy global unique indexes (`flats.flat_number_1`, `bills.bill_number_1`, etc.) remain in `indexes.py` until production backfill completes and `drop_legacy_global_indexes(..., dry_run=False, approved=True)` is explicitly approved.

---

## 7. Local Testing Instructions
```powershell
backend\.venv\Scripts\python.exe -m pytest backend/tests --ignore=backend/tests/integration -q
```
Dry-run migration preview (against local dev DB only, never production):
```powershell
python -m app.db.migrations.m001_multi_society_foundation
```
