# SocietyDesk — Phase 4.4A Implementation Report: Accounting Foundation & Chart of Accounts

**Status:** Implemented and Verified (Phase 4.4B GL posting integration has **not** started)

---

## 1. Files Created & Modified

### Created
- `backend/app/schemas/accounting.py` — Pydantic v2 request/response schemas for Chart of Accounts, Accounting Periods, Society Accounting Configuration & Readiness, Society Accounting Mappings, Bank Accounts, and Opening Balance Drafts.
- `backend/app/services/accounting_foundation_service.py` — Tenant-scoped service layer for all Phase 4.4A foundation entities, hierarchy/control-account safeguards, period overlap/closed-period guards, readiness calculation, bank account masking, and balanced opening-balance draft validation.
- `backend/app/api/v1/accounting.py` — Versioned FastAPI router under `/api/v1/accounting` with RBAC enforcement.
- `backend/tests/test_phase44a_accounting_foundation.py` — Unit & RBAC tests.
- `backend/tests/integration/test_phase44a_accounting_integration.py` — Isolated MongoDB replica-set (`rs0` / `society_management_test`) integration test.

### Modified
- `backend/app/core/rbac.py` — Added `accounting:read` and `accounting:write` permissions (`PLATFORM_ADMIN` and `SOCIETY_ADMIN` read/write; `ACCOUNTANT` and `COMMITTEE_MEMBER` read-only; `STAFF` and `RESIDENT` denied).
- `backend/app/api/v1/router.py` — Registered `accounting.router`.
- `backend/app/db/indexes.py` — Added society-prefixed indexes for all 6 new collections (using `_create_indexes` helper to preserve compatibility with existing mocked unit tests).

---

## 2. New Collections & Schemas

1. **`chart_of_accounts`:** `society_id`, `code`, `name`, `account_group` (`Asset|Liability|Equity|Income|Expense`), `account_type`, `normal_balance` (`Debit|Credit`), `parent_account_id`, `description`, `is_active`, `is_system_account`, `is_protected_control`, `control_role`, audit metadata.
2. **`accounting_periods`:** `society_id`, `financial_year`, `start_date`, `end_date`, `status` (`Open|Soft_Closed|Closed`), `closed_by`, `closed_at`, `created_by`, timestamps.
3. **`society_accounting_configs`:** `society_id`, `accounting_enabled`, `accounting_go_live_date`, `accounting_configuration_status` (`Disabled|Not_Configured|In_Progress|Ready`), `accounting_basis`, `control_account_protection_enabled`, `maker_checker` (configurable per operation with nullable `approval_threshold_amount`), `gst_config`, `tds_config`.
4. **`society_accounting_mappings`:** `society_id`, `event_key`, `coa_account_id`, `updated_by`, `updated_at`.
5. **`bank_accounts`:** `society_id`, `account_display_name`, `bank_name`, `account_holder_name`, `masked_account_number` (plaintext `account_number` is never stored or returned), `ifsc_or_routing`, `coa_account_id`, `opening_balance` (`Decimal128`), `opening_balance_date`, `is_primary`, `is_active`.
6. **`opening_balance_drafts`:** `society_id`, `idempotency_key`, `go_live_date`, `supporting_reference`, `notes`, `status` (`Draft`), `total_debit` (`Decimal128`), `total_credit` (`Decimal128`), `lines` (`coa_account_id`, `account_code`, `account_name`, `debit`, `credit`, `narration`).

---

## 3. APIs & Permissions (`/api/v1/accounting`)

| Method & Path | Permission | Purpose |
|---|---|---|
| `GET /accounting/coa`, `GET /accounting/coa/{account_id}` | `accounting:read` | List/retrieve society COA |
| `POST /accounting/coa`, `PATCH /accounting/coa/{account_id}`, `POST /accounting/coa/seed-controls` | `accounting:write` | Create/update COA & idempotently seed protected control accounts |
| `GET /accounting/periods` | `accounting:read` | List accounting periods |
| `POST /accounting/periods`, `PATCH /accounting/periods/{period_id}` | `accounting:write` | Create/update periods (overlap & closed-period protected) |
| `GET /accounting/config`, `GET /accounting/readiness` | `accounting:read` | Read accounting config & readiness status |
| `PUT /accounting/config` | `accounting:write` | Update opt-in config, maker-checker & tax metadata |
| `GET /accounting/mappings`, `PUT /accounting/mappings` | `accounting:read` / `accounting:write` | Read/update event-to-COA mappings |
| `GET /accounting/bank-accounts` | `accounting:read` | List masked bank accounts |
| `POST /accounting/bank-accounts`, `PATCH /accounting/bank-accounts/{bank_account_id}` | `accounting:write` | Create/update bank accounts |
| `GET /accounting/opening-balances/drafts`, `POST /accounting/opening-balances/drafts` | `accounting:read` / `accounting:write` | List/create validated balanced opening-balance drafts |

---

## 4. Indexes Added (`backend/app/db/indexes.py`)
- `chart_of_accounts`: `unique(society_id, code)` (`uniq_coa_society_code`), `idx(society_id, parent_account_id, is_active)`, `idx(society_id, account_group, is_active)`.
- `accounting_periods`: `unique(society_id, financial_year)` (`uniq_acc_period_society_fy`), `idx(society_id, start_date, end_date, status)`.
- `society_accounting_configs`: `unique(society_id)` (`uniq_acc_cfg_society`).
- `society_accounting_mappings`: `unique(society_id, event_key)` (`uniq_acc_map_society_event`).
- `bank_accounts`: `unique(society_id, account_display_name)` (`uniq_bank_acc_society_name`), `idx(society_id, is_active, is_primary)`.
- `opening_balance_drafts`: `unique(society_id, idempotency_key)` (`uniq_ob_draft_society_idempotency`), `idx(society_id, status, go_live_date)`.

---

## 5. Tenant-Isolation, Configuration Readiness & Opening-Balance Safeguards
- **Tenant Isolation:** Every service function requires `auth.society_id` (`PermissionError` -> `403` when missing), scopes all MongoDB queries with `tenant_query`, and validates that parent accounts, mapping targets, bank COA links, and opening-balance COA lines belong to the same `society_id`.
- **Configuration Readiness (`compute_accounting_readiness`):**
  - `Disabled` when `accounting_enabled` is `False`.
  - `Ready` only when `accounting_go_live_date` is set, an `Open` period covers `accounting_go_live_date`, all 7 mandatory event keys (`maintenance_income`, `interest_income`, `member_receivables_control`, `advance_credit_liability`, `cash`, `bank`, `vendor_payable`) plus `tax_payable` (when GST/TDS is enabled) map to active same-society COA accounts, and at least one active `bank_accounts` record exists.
  - Otherwise `In_Progress` or `Not_Configured`.
- **Opening-Balance Safeguards:** Drafts require `len(lines) >= 2`, active same-society COA accounts, `supporting_reference`, matching `go_live_date` (when configured), and exact `total_debit == total_credit > 0` (`Decimal128`). Drafts are **not** posted to `journal_entries` or `accounting_transactions` in Phase 4.4A.

---

## 6. Test Results & Verification
- **Backend Unit & Security Suite (`backend/tests --ignore=backend/tests/integration`):** **PASS** — **108 passed, 6 warnings in 20.75s** (includes all existing tests plus `test_phase44a_accounting_foundation.py` with Phase 4.4A.1 hardening tests).
- **Isolated Replica-Set Integration Suite (`rs0` / `society_management_test`):** **PASS** — **12 passed, 1 warning in 5.22s** (temporary `mongod` on `127.0.0.1:27018` stopped after testing; `localhost:27017` and production/Atlas untouched).
- **Frontend Isolation (`git status --short frontend`):** **PASS** — clean (zero frontend files modified).
- **Financial Services Isolation (`git diff --stat`):** **PASS** — zero modifications to `billing_service.py`, `payment_service.py`, `credit_service.py`, or `ledger_service.py`.

---

## 7. Phase 4.4A.1 Hardening Additions
1. **Accrual Accounting Enforcement:**
   - `SocietyAccountingConfigUpdateRequest` (`backend/app/schemas/accounting.py`) and `update_accounting_config` (`backend/app/services/accounting_foundation_service.py`) reject `Cash` and `Modified_Accrual` whenever `accounting_enabled=True`, while preserving backward compatibility for disabled societies.
2. **Single Primary Bank Account Per Society:**
   - `create_bank_account` and `update_bank_account` atomically unset `is_primary=False` on other bank accounts within the same `society_id` inside `run_in_transaction` (when running on `AsyncDatabase`), force `is_primary=False` when deactivating an account, and reject `is_primary=True` on inactive accounts.
3. **API-Level & Platform Admin Scope Tests:**
   - Added HTTP `TestClient` tests for `PUT /accounting/config`, `PATCH /accounting/periods/{id}`, `PATCH /accounting/bank-accounts/{id}`, `PUT /accounting/mappings`, `GET /accounting/readiness`, and `POST /accounting/opening-balances/drafts`.
   - Verified `ROLE_PLATFORM_ADMIN` receives `403` without `society_id` and operates within an explicitly scoped `society_id` only.

---

## 8. Known Limitations & Explicit Scope Boundary
- **Phase 4.4B Not Started:** Operational GL posting hooks (`billing_service`, `payment_service`, `credit_service`), `journal_entries` / `accounting_transactions` posting, period-closing execution, and GST/TDS calculation engines are intentionally **not** implemented in Phase 4.4A.
- **Backward Compatibility Confirmed:** Societies with `accounting_enabled=False` or no accounting configuration continue using existing billing, payment, credit, and member-ledger workflows unchanged.
