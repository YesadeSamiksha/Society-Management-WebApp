# SocietyDesk — Backend Implementation Roadmap

Staged plan to evolve the existing `backend/` billing service into the full SocietyDesk ERP backend without breaking existing financial integrity, Excel import/export, or DOCX generation.

---

## Phase 1: Foundation, Tenancy & Auth Upgrade
1. **Deduplicate `reconciliation.py`:** Remove duplicate `/credits` route definitions (lines 51–84 vs 102–135).
2. **Multi-Society Tenancy (`societies`, `society_id`, `counters`):**
   - Add `societies` collection + `AuthContext` (`society_id`, `role`, `permissions`, `flat_ids`) dependency.
   - Follow the [architecture-review.md](file:///d:/Samiksha%20Folder/internship/Society-Management-WebApp/docs/backend-architecture/architecture-review.md#L56-L65) migration plan: pre-migration backup -> initial `societies` seed -> `society_id` backfill (including `{society_id}:` counter keys) -> compound tenant indexes -> balance/count verification -> drop legacy global unique indexes.
   - Prefix all new S3 storage keys with `{society_id}/` and ensure `StorageService` calls run inside `asyncio.to_thread`.
3. **RBAC & Resident Auth (`users`, `roles`):**
   - Extend `security.py` with `require_permission(...)`, role-permission mapping, and Resident `flat_ids` scoping while preserving `__Host-access_token` cookie, `jti` revocation, and CSRF checks.

## Phase 2: Society Structure & Billing Configuration
1. **Society & People APIs:** `society/profile`, `wings`, `committee`, `staff`, `vendors`, plus `society_id`-scoped `flats` & `residents`.
2. **Maintenance Config & Charge Heads (`maintenance_configs`):** CRUD for configurable charge heads; integrate with `billing_service.py` single & bulk bill generation.
3. **Unified `member_ledger_entries`:** Emit ledger entries inside existing `billing_service`, `payment_service`, `credit_service`, and `interest_engine` transactions.

## Phase 3: Double-Entry Accounting & Financial Reports
1. **Chart of Accounts & Bank Accounts:** Seed standard Indian CHS CoA (`Asset`, `Liability`, `Income`, `Expense`) per society.
2. **Journal Entries & Income/Expense:** Implement balanced Dr=Cr `journal_entries` + `accounting_transactions` inside `run_in_transaction`.
3. **Bank Reconciliation & Budgets:** Statement matching (`bank_reconciliations`) and annual budget tracking (`budgets`).
4. **Financial Reports Engine:** Aggregation endpoints + `.xlsx`/`.csv` exports for Trial Balance, Balance Sheet, Income & Expenditure, Receipts & Payments, Cash/Bank Books, Collection/Expense/Outstanding/Member Ledger/Audit schedules.

## Phase 4: Operations, Communication & Resident Portal
1. **Operations:** `complaints`, `visitors`, `parking_slots`, `facility_bookings`, `assets`, `inventory_items`, `staff_attendance`.
2. **Communication:** `notices`, `announcements`, `meetings`, `documents` (private S3 upload/download), `notifications`.
3. **Resident Portal Endpoints (`/api/v1/resident/*`):** Strict `flat_id in auth.flat_ids` isolation for bills, DOCX downloads, demo/pending payment submissions, complaints, facility requests, notices, and profile.

## Phase 5: Frontend Integration & End-to-End Verification
1. Connect `frontend/src/services/` slice-by-slice via `client.ts` (cookie + `X-CSRF-Token` + `Idempotency-Key` + `version`).
2. Run full backend unit + MongoDB Atlas integration suite (`society_management_test`), frontend `tsc && vite build`, and Playwright E2E regression tests before any deployment.
