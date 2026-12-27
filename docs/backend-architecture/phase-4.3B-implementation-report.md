# SocietyDesk — Phase 4.3B Implementation Report (Maintenance Charge Heads Configuration)

**Scope:** Maintenance Charge Heads Configuration & Opt-In Config-Driven Billing Snapshot (4.3B only; 4.3C/4.3D not started).

---

## 1. Schemas, Services & Collections
- **Collection:** `maintenance_configs` (tenant-scoped via `society_id`).
- **Created:**
  - `backend/app/schemas/maintenance_config.py`: `MaintenanceConfigCreateRequest`, `MaintenanceConfigUpdateRequest`, `MaintenanceConfigStatusRequest`, `MaintenanceConfigResponse` with cross-field validation (`effective_to >= effective_from`, `percentage_of_base` requires `base_charge_code` and `rate <= 100`, `tax_classification == "taxable"` requires explicit `gst_rate`).
  - `backend/app/services/maintenance_config_service.py`: CRUD + `set_charge_head_active` + `compute_configured_line_items` (snapshots `base_amount`, `gst_amount`, `calculation_method`, `configured_rate`, `tax_classification`, `gst_rate`, `config_version` into `bills.line_items`).
  - `backend/tests/test_phase43b_maintenance_config.py`: Full CRUD, validation, duplicate/cross-society isolation, RBAC, missing-config error, snapshot immutability, and `Decimal128` tests.
- **Modified:**
  - `backend/app/core/rbac.py`: Added `billing:config:read` & `billing:config:write` (`SOCIETY_ADMIN`/`PLATFORM_ADMIN` full access, `ACCOUNTANT`/`COMMITTEE_MEMBER` read-only, `STAFF` empty by default, `RESIDENT` blocked).
  - `backend/app/schemas/billing.py` & `backend/app/services/billing_service.py`: Added opt-in `use_configured_charges: bool = False` and `charge_codes` while preserving existing explicit `line_items` callers, canonical `bills` fields, `Decimal128` arithmetic, and transaction boundaries.
  - `backend/app/api/v1/billing.py`: Added `/api/v1/billing/charge-heads*` endpoints.
  - `backend/app/db/indexes.py`: Added `maintenance_configs` compound indexes.
  - `backend/tests/test_phase42_tenancy_rbac.py`: Added `maintenance_configs`, `$inc`, and `find_one_and_update` to `_InMemoryCollection`.

---

## 2. API Endpoints Implemented (`/api/v1/billing/charge-heads`)
| Method | Path | Permission | Notes |
|---|---|---|---|
| `GET` | `/api/v1/billing/charge-heads` | `billing:config:read` | Lists society charge heads (`active_only` filter) |
| `GET` | `/api/v1/billing/charge-heads/{head_id}` | `billing:config:read` | Tenant-scoped detail (`404` cross-society) |
| `POST` | `/api/v1/billing/charge-heads` | `billing:config:write` | `201`; prevents duplicate `code` per society (`409`) |
| `PATCH` | `/api/v1/billing/charge-heads/{head_id}` | `billing:config:write` | Partial update; increments `version`; never alters past bills |
| `PATCH` | `/api/v1/billing/charge-heads/{head_id}/status` | `billing:config:write` | Activates/deactivates charge head |

---

## 3. Calculation Methods & Financial Policy Safety
- **Supported Methods:** `fixed_amount`, `per_flat`, `per_sqft` (`rate * flat.unit_area_sqft`), and `percentage_of_base` (`base_amount * rate / 100` referencing an active `base_charge_code`).
- **No Hardcoded Policies:** No default GST rate, parking rate, non-occupancy rate, or interest policy is assumed. Missing active configuration (`use_configured_charges=True` with no matching configs) or missing explicit `gst_rate` on a `taxable` charge head raises a validation error.

---

## 4. Indexes Added (`backend/app/db/indexes.py`)
- `unique(society_id, code)` (`uniq_maint_cfg_society_code`)
- `idx(society_id, is_active, effective_from)` (`idx_maint_cfg_society_active`)

---

## 5. Test Results & Local Testing
- `backend\.venv\Scripts\python.exe -m pytest backend/tests --ignore=backend/tests/integration -q`: **98 passed** in 19.94s (95 existing tests + 3 new test suites in `test_phase43b_maintenance_config.py`).
- Known limitation: Live MongoDB Atlas integration tests (`backend/tests/integration/`) were not executed (scheduled for Phase 4.3D).
