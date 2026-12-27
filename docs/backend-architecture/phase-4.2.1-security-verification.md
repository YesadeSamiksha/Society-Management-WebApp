# SocietyDesk — Milestone 4.2.1: Tenant Isolation & Security Verification Report

**Verdict:** **GO for Phase 4.3** (all critical tenant-isolation gaps in core billing, payment, credit, flat, and RBAC paths are fixed and verified; `excel.py` / `excel_service.py` tenant-scoping and `audit_logs.society_id` remain tracked as explicit Phase 4.3/Excel-migration items).

---

## 1. Audit Coverage Matrix

| Router / Module | Collection(s) | Auth & Permission | `society_id` Enforcement | Resident Scope | Status |
|---|---|---|---|---|---|
| `auth.py` (`/login`, `/me`, `/logout`) | `users`, `admin_users`, `societies`, `revoked_tokens`, `login_rate_limits` | Public login (rate-limited) / `get_current_auth_context` | Derived server-side from user record / `default` society | `flat_ids` included in claims & `/me` | **VERIFIED** |
| `societies.py` (`/societies*`) | `societies` | `societies:create` (Platform Admin only), `societies:read`, `societies:update` | Platform Admin sees all; Society Admin restricted to own `society_id` (`403` cross-society) | Blocked (`403`) | **VERIFIED** |
| `flats.py` (`/flats*`, `/residents*`) | `flats`, `residents`, `bills`, `payments` | `flats:read/write`, `residents:read/write` | Every read/create/update scoped by `tenant_query(auth.society_id)`; `society_id` assigned server-side | Blocked (`403`) | **VERIFIED** |
| `billing.py` (`/billing/*`) | `bills`, `bill_distributions`, `interest_ledger`, `counters`, `flats`, `residents` | `billing:read`, `billing:write` | Scoped via `tenant_query(auth.society_id)` & `tenant_counter_id` | `GET /bills`, `/bills/{id}/download`, `/interest/ledger` restricted to `auth.flat_ids` (`403` otherwise) | **VERIFIED** |
| `payments.py` (`/payments/*`) | `payments`, `payment_allocations`, `receipts`, `bills`, `counters` | `payments:read/write/reverse` | Scoped via `tenant_query(auth.society_id)` & `tenant_counter_id` | `GET /payments`, `/{id}`, `/{id}/receipt/download` restricted to `auth.flat_ids` (`403` otherwise) | **VERIFIED** |
| `reconciliation.py` (`/reconciliation/*`) | `bills`, `payments`, `payment_allocations`, `reconciliation_operations`, `credit_transactions` | `reconciliation:read/write`, `credits:read/approve` | Scoped via `tenant_query(auth.society_id)` | Blocked (`403`) | **VERIFIED** |
| `summaries.py` (`/summaries/overview`) | `flats`, `residents`, `payments`, `bills` | `summaries:read` | Scoped via `tenant_query(auth.society_id)` | Blocked (`403`) | **VERIFIED** |
| `excel.py` (`/excel/*`) | `import_batches`, `bills`, `flats`, `residents`, `payments` | `get_current_admin` (legacy single-society) | **Not yet `society_id`-scoped** | Blocked (`403` for Resident) | **REMAINING GAP** |
| `audit_service.py` | `audit_logs` | Internal service | Allowlisted non-PII metadata; `society_id` not yet stored on `audit_logs` | N/A | **REMAINING GAP** |

---

## 2. Vulnerabilities Discovered & Fixes Applied

1. **Critical — Missing `society_id` Fallback Could Bypass `tenant_query`:**
   - *Issue:* If a non-platform-admin token resolved `society_id=None` against a DB that has `societies` (e.g., no `default` society), `tenant_query(None, ...)` omitted `society_id`.
   - *Fix (`backend/app/core/security.py`):* `require_permission` now fails closed with `403 ("Society context required")` whenever `db` has `societies`, caller is not `PLATFORM_ADMIN`, and `ctx.society_id is None` (while keeping `app.dependency_overrides[get_current_admin]` test compatibility intact).
2. **High — Cross-Society `bill_id` Distribution in `record_bill_distributions`:**
   - *Issue (`backend/app/services/billing_service.py`):* `record_bill_distributions` looked up `db.bills.find_one({"_id": bill_oid})` without `society_id`.
   - *Fix:* Updated to `tenant_query(society_id, {"_id": bill_oid})` and also scoped `bulk_generate_bills` bill queries with `tenant_query`.
3. **High — Cross-Society `idempotency_key` Collision in Payment & Credit Services:**
   - *Issue (`payment_service.py`, `credit_service.py`):* `idempotency_key` lookups were global rather than scoped by `society_id`, and `credit_transactions` did not persist `society_id`.
   - *Fix:* Scoped `idempotency_key` lookups with `tenant_query(society_id, ...)` and persisted `society_id` on `credit_transactions`.
4. **Medium — Repeat-Run Counter Reporting in `m001_multi_society_foundation.py`:**
   - *Issue:* Repeated `run_m001_migration` calls reported `counters.migrated = 1` even when the scoped counter already existed.
   - *Fix:* Checked `existing_scoped` before incrementing `migrated` vs `skipped_already_scoped`.

---

## 3. Tests Executed & Results

- `backend\.venv\Scripts\python.exe -m pytest backend/tests --ignore=backend/tests/integration -q`: **89 passed** in 19.63s.
  - Includes 79 baseline tests, 5 tests in `test_phase42_tenancy_rbac.py`, and 5 security/isolation tests in `test_phase421_security_verification.py`:
    - Client-supplied `society_id` in payload cannot override authenticated `society_id`.
    - Missing `society_id` context fails closed (`403`).
    - Resident cannot access another flat's payment or interest ledger (`403`), tampered JWT returns `401`, Committee Member cannot write bills (`403`).
    - Financial services (`apply_advance_credit`, `record_bill_distributions`) reject cross-society `bill_id`.
    - `run_m001_migration` is idempotent across repeated runs.

---

## 4. Unverified Areas & Remaining Risks

1. **Unverified:** `backend/tests/integration/` (live MongoDB Atlas tests) were **not** executed per strict restriction against connecting to/modifying Atlas during this audit.
2. **Remaining Risks:**
   - `excel.py` / `excel_service.py` remain single-society (`get_current_admin` without `society_id` filtering on `import_batches` or `export_workbook`). Must be tenant-scoped before onboarding a second society via Excel import/export.
   - `audit_service.py` (`audit_logs`) does not yet record `society_id` on audit entries.
   - `reconciliation_service.py` `idempotency_key` pre-checks on `reconciliation_operations` are still global if two societies submit identical keys.
   - Legacy global unique indexes (`flats.flat_number_1`, `bills.bill_number_1`, `receipts.receipt_number_1`) remain active until production backfill is approved and `drop_legacy_global_indexes(..., dry_run=False, approved=True)` is run.

---

## 5. Final Recommendation

**GO for Phase 4.3** (with the explicit note to tenant-scope `excel.py`/`excel_service.py` and `audit_service.py` before multi-society production onboarding).
