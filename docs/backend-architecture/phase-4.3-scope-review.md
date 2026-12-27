# SocietyDesk — Phase 4.3 Scope Review & Implementation Proposal

**Status:** Proposal Only (Awaiting Approval — No Code Changes Made)  
**Scope Alignment:** Corresponds to Roadmap Phase 2 (*Society Structure & Billing Configuration*) in [implementation-roadmap.md](file:///d:/Samiksha%20Folder/internship/Society-Management-WebApp/docs/backend-architecture/implementation-roadmap.md), building directly on the verified multi-society & RBAC foundation from Milestones 4.2, 4.2.1, and 4.2.2.

---

## 1. Exact Objectives & Deliverables of Phase 4.3

1. **Complete Society Structure & People APIs:**
   - Buildings & Wings (`wings`)
   - Managing Committee Members (`committee_members`)
   - Staff & Employees (`staff`)
   - Vendors & AMC Providers (`vendors`)
   - Society Profile read/update (`GET/PATCH /api/v1/society/profile` scoped to authenticated `society_id`)
2. **Configurable Maintenance Charge Heads (`maintenance_configs`):**
   - CRUD endpoints for society-specific charge heads (`Fixed per Unit`, `Per Sq.Ft.`, `Conditional`), supporting `Decimal128` rates and active/inactive toggling.
   - Integration hook for `billing_service.generate_bill` / `bulk_generate_bills` so bill generation can compute `line_items` from configured charge heads when explicit line items are not overridden.
3. **Unified Member Ledger (`member_ledger_entries`):**
   - Append-only chronological statement per flat/member emitted inside the **same MongoDB ACID transaction** for bill generation, payment recording, payment reversal, advance credit application/reversal, and interest accrual.
   - Paginated/filterable `GET /api/v1/finance/ledger` endpoint (admin + flat-scoped resident access).

*(Note: Double-Entry Accounting & Financial Reports belong to Phase 4.4 / Roadmap Phase 3; Operations & Communication belong to Phase 4.5 / Roadmap Phase 4.)*

---

## 2. Backend Modules, APIs, Schemas & Collections Involved

| Area | New/Updated Files | Endpoints (`/api/v1/*`) | Collections |
|---|---|---|---|
| **Society & People** | `schemas/society_ops.py`, `services/society_ops_service.py`, `api/v1/society_structure.py` | `GET/PATCH /society/profile`, `GET/POST/PATCH /society/wings`, `GET/POST/DELETE /society/committee`, `GET/POST/PATCH /society/staff`, `GET/POST/PATCH /society/vendors` | `societies` `[EXISTING]`, `wings` `[NEW]`, `committee_members` `[NEW]`, `staff` `[NEW]`, `vendors` `[NEW]` |
| **Maintenance Config** | `schemas/billing.py` (extend), `services/maintenance_config_service.py`, `api/v1/billing.py` (extend) | `GET/POST /billing/charge-heads`, `PATCH /billing/charge-heads/{head_id}` | `maintenance_configs` `[NEW]`, `billing_settings` `[EXISTING]` |
| **Member Ledger** | `schemas/ledger.py`, `services/ledger_service.py`, `api/v1/finance.py` | `GET /finance/ledger`, `GET /finance/dues` | `member_ledger_entries` `[NEW]` |
| **Indexes** | `db/indexes.py` | — | Compound `society_id`-prefixed unique & query indexes for all new collections |

---

## 3. Dependencies on Completed Multi-Society Architecture (4.2 – 4.2.2)
- Every new service & router MUST use `AuthContext` via `require_permission(...)` (`app/core/rbac.py`, `app/core/security.py`).
- Every MongoDB read/write MUST use `tenant_query(auth.society_id, ...)` (`app/db/tenant.py`) and assign `society_id` server-side.
- Every mutation MUST emit `write_audit_log(..., actor=auth.username, society_id=auth.society_id)` (`app/services/audit_service.py`).
- `billing_service.py`, `payment_service.py`, `credit_service.py` transactions (`tx_utils.run_in_transaction`) must emit `member_ledger_entries` inside the existing `_tx(session)` block.

---

## 4. Existing Functionality That Must Remain Compatible
- All **92 existing backend unit tests** (`pytest backend/tests --ignore=backend/tests/integration`).
- Canonical `bills` field names (`accumulated_interest`, `approved_credit_applied`, `remaining_advance_credit`, `paid_principal`, `paid_interest`, `paid_current_charges`, `line_items[{code, description, amount}]`).
- `Decimal128` + `ROUND_HALF_UP` precision (zero `float` arithmetic).
- Existing `POST /billing/bills` and `POST /billing/bills/bulk-generate` callers that pass explicit `line_items`.
- Existing Excel A–AK import/export, XLSM macro/filter/x14 preservation, and DOCX-first bill/receipt generation.
- `app.dependency_overrides[get_current_admin]` test compatibility.

---

## 5. Required Frontend Integration
- **None in Phase 4.3.** Per roadmap, frontend stays on mock data until backend APIs are complete and verified (Phase 5 / Frontend Integration). No frontend files will be modified during Phase 4.3.

---

## 6. Security & Tenant-Isolation Considerations
- **RBAC Permissions:** Use `societies:read/update`, `staff:read/write`, `vendors:read/write`, `billing:config` (add to `rbac.py` for `PLATFORM_ADMIN`, `SOCIETY_ADMIN`, `ACCOUNTANT`), `ledger:read` (with `assert_resident_flat_access` for `RESIDENT` callers).
- **Cross-Tenant Validation:** `wings`, `committee_members`, `staff`, `vendors`, `maintenance_configs`, and `member_ledger_entries` must validate that referenced `flat_id` / `resident_id` / `wing_id` belong to the same `auth.society_id`.
- **PII Protection:** Staff salaries/phones, vendor bank details (`bank_account_masked`), and resident PII must never be written to `audit_logs` or application logs.
- **Unverified Tenancy/Auth Concerns Remaining from 4.2.x:**
  1. Live MongoDB Atlas integration tests (`backend/tests/integration/`) have not yet been run against `society_management_test` for the new multi-society indexes and transactions.
  2. `users` / `roles` CRUD endpoints (`/api/v1/admin/users`, `/roles`) are not yet implemented (currently only bootstrapped default admin + token-based test users).
  3. Legacy global unique indexes (`flats.flat_number_1`, `bills.bill_number_1`, etc.) still exist until production backfill + explicit drop approval.

---

## 7. Financial Data Integrity Considerations
- **Atomic Ledger Emission:** `member_ledger_entries` inserts must share the same `AsyncClientSession` as `bills` / `payments` / `credit_transactions` so an `OptimisticConcurrencyError` or transient abort rolls back both balance updates and ledger entries together.
- **Idempotency on Ledger:** Enforce `unique(society_id, source_type, source_id)` on `member_ledger_entries` so transaction retries never create duplicate ledger rows.
- **No Unapproved Policy Hardcoding:** Charge head GST, conditional parking/non-occupancy rules, and interest rates must remain configurable per society (`maintenance_configs` / `billing_settings`), never hardcoded.

---

## 8. Required Unit & Integration Tests
- **Unit Tests:**
  - Wings, Committee, Staff, Vendors CRUD + cross-society `403`/`404` isolation + RBAC permission checks.
  - Maintenance charge head CRUD (`Fixed`, `Per Sq.Ft.`, `Conditional`), `Decimal128` rate validation, and `billing:config` permission enforcement.
  - Bill generation from active charge heads + backward compatibility with explicit `line_items`.
  - `member_ledger_entries` emission on bill, payment, payment reversal, credit application, and credit reversal + resident flat-scoped ledger access (`403` on other flats).
  - Full regression of all 92 existing unit tests.
- **Atlas Integration Tests (`society_management_test`):**
  - Verify `m001_multi_society_foundation` dry-run/apply and new Phase 4.3 compound indexes + ACID transaction rollback on `member_ledger_entries` under real `AsyncMongoClient`.

---

## 9. Recommended Implementation Sequence (Sub-Milestones)
1. **Phase 4.3A — Society Structure & People:** Add `wings`, `committee_members`, `staff`, `vendors` schemas, services, routers, indexes, and unit tests.
2. **Phase 4.3B — Maintenance Charge Heads Config:** Add `maintenance_configs` CRUD + `billing:config` permission + optional config-driven calculation in `billing_service.py` + unit tests.
3. **Phase 4.3C — Unified Member Ledger & Dues API:** Add `member_ledger_entries` emission inside `billing_service`, `payment_service`, `credit_service` transactions + `GET /api/v1/finance/ledger` & `GET /api/v1/finance/dues` + resident flat-scoping tests.
4. **Phase 4.3D — Verification & Atlas Integration Check:** Run full unit suite + isolated `society_management_test` integration verification.

---

## 10. Risks, Unresolved Decisions & Prerequisites

### Prerequisites & Decisions Requiring Your Approval Before Coding
1. **Confirm Charge Head & Billing Policy Rules:**
   - GST applicability threshold and rate handling on `maintenance_configs`.
   - Non-occupancy charge percentage cap and conditional parking rules.
   - Interest rate (`12%` vs `21%`), day-count (`360` vs `365`), grace period (`30` vs `15` days), and start date.
2. **Approve `billing:config` & `ledger:read` / `staff:*` / `vendors:*` RBAC Permission Assignments:** Confirm whether `ACCOUNTANT` can edit `maintenance_configs` or only `SOCIETY_ADMIN` / `TREASURER` (committee).
3. **Approve Phase 4.3 Sub-Milestone Sequence (4.3A -> 4.3B -> 4.3C -> 4.3D)** and whether `society_management_test` Atlas integration tests should be run during 4.3D.
