# SocietyDesk — Phase 4.3A Implementation Report (Society Structure & People)

**Scope:** Wings, Committee Members, Staff, and Vendors (4.3A only; 4.3B/4.3C/4.3D not started).

---

## 1. Files Created and Modified

### Created
- `backend/app/schemas/society_structure.py`: Pydantic v2 schemas & validation for Wings, Committee Members, Staff (`Decimal` `monthly_salary >= 0`), and Vendors.
- `backend/app/services/society_structure_service.py`: Tenant-scoped CRUD, duplicate wing/staff/vendor prevention, cross-society `flat_id`/`resident_id`/`supervisor_staff_id` validation, `Decimal128` staff salary storage, and `society_id`-tagged audit logging.
- `backend/app/api/v1/society_structure.py`: Authenticated REST endpoints under `/api/v1/society/*`.
- `backend/tests/test_phase43a_society_structure.py`: Automated CRUD, validation, duplicate prevention, RBAC matrix, and cross-society isolation tests.

### Modified
- `backend/app/core/rbac.py`: Added `society_structure:read/write`, `staff:read/write`, `vendors:read/write` permissions; granted full 4.3A write access to `SOCIETY_ADMIN` & `PLATFORM_ADMIN`, read-only access to `ACCOUNTANT` & `COMMITTEE_MEMBER`, and removed default permissions from `ROLE_STAFF` (explicitly granted only).
- `backend/app/db/indexes.py`: Added compound `society_id`-prefixed indexes for `wings`, `committee_members`, `staff`, and `vendors`.
- `backend/app/api/v1/router.py`: Registered `society_structure.router`.
- `backend/tests/test_phase42_tenancy_rbac.py`: Added `wings`, `committee_members`, `staff`, `vendors` collections to `_make_fake_db()`.

---

## 2. Endpoints Implemented

| Method | Path | Required Permission | Notes |
|---|---|---|---|
| `GET` / `POST` | `/api/v1/society/wings` | `society_structure:read` / `:write` | Prevents duplicate `code` and case-insensitive `name` per society (`409`); auto-computes `total_units` |
| `GET` / `PATCH` | `/api/v1/society/wings/{wing_id}` | `society_structure:read` / `:write` | Tenant-scoped lookup (`404` cross-society); validates `supervisor_staff_id` in same society |
| `GET` / `POST` | `/api/v1/society/committee` | `society_structure:read` / `:write` | Validates optional `flat_id` and `resident_id` belong to caller's society |
| `PATCH` / `DELETE` | `/api/v1/society/committee/{member_id}` | `society_structure:read` / `:write` | `DELETE` sets `is_active = False` (preserves tenure history) |
| `GET` / `POST` | `/api/v1/society/staff` | `staff:read` / `staff:write` | Prevents duplicate `emp_code` per society (`409`); stores `monthly_salary` as `Decimal128` |
| `GET` / `PATCH` | `/api/v1/society/staff/{staff_id}` | `staff:read` / `staff:write` | Tenant-scoped lookup (`404` cross-society) |
| `GET` / `POST` | `/api/v1/society/vendors` | `vendors:read` / `vendors:write` | Prevents duplicate vendor `name` per society (`409`) |
| `GET` / `PATCH` | `/api/v1/society/vendors/{vendor_id}` | `vendors:read` / `vendors:write` | Tenant-scoped lookup (`404` cross-society) |

---

## 3. Indexes Added (`backend/app/db/indexes.py`)
- `wings`: `unique(society_id, code)` (`uniq_wing_society_code`), `unique(society_id, name)` (`uniq_wing_society_name`).
- `committee_members`: `idx(society_id, is_active, designation)` (`idx_committee_society_active`).
- `staff`: `unique(society_id, emp_code)` (`uniq_staff_society_emp_code`).
- `vendors`: `unique(society_id, name)` (`uniq_vendor_society_name`), `idx(society_id, service_category, status)` (`idx_vendor_society_cat`).

---

## 4. Test Results
- `backend\.venv\Scripts\python.exe -m pytest backend/tests --ignore=backend/tests/integration -q`: **95 passed** in 32.86s (92 prior tests + 3 new test suites in `test_phase43a_society_structure.py`).

---

## 5. Limitations & Local Testing
- Live MongoDB Atlas integration tests (`backend/tests/integration/`) were not executed (scheduled for Phase 4.3D).
- Run locally via:
```powershell
backend\.venv\Scripts\python.exe -m pytest backend/tests --ignore=backend/tests/integration -q
```
