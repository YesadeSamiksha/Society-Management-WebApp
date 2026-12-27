# Phase 4.1 — Architecture Corrections and Contract Alignment

Completed cross-document contract alignment based on [architecture-review.md](file:///d:/Samiksha%20Folder/internship/Society-Management-WebApp/docs/backend-architecture/architecture-review.md).

---

## 1. Changes Made Across Architecture Documents

1. **`mongodb-schema.md`:**
   - Aligned `bills` schema to canonical field names used in `billing_service.py` and `credit_service.py`: `accumulated_interest`, `total_accrued_interest`, `approved_credit_applied`, `remaining_advance_credit`, `paid_principal`, `paid_interest`, `paid_current_charges`, `bill_month_label`, `line_items[{code, description, amount}]`, `distribution_status`, `status` (including `"undistributed"`), `version`.
   - Added the `counters` collection (`[EXISTING — EXTEND WITH society_id]`) with society-scoped `_id` keys (`{society_id}:bill_{YYYY}_{MM}`, `{society_id}:receipt_{YYYY}`, `{society_id}:voucher_{FY}`).
   - Tagged all collections as `[EXISTING — EXTEND WITH society_id]` vs `[NEW]` and aligned `society_id`-prefixed compound indexes.
2. **`api-specification.md`:**
   - Documented deduplication of `backend/app/api/v1/reconciliation.py` `/credits*` routes.
   - Standardized update routes on `PATCH` (`PATCH /accounting/budgets`) to match `main.py` CORS `allow_methods` (`GET, POST, PATCH, DELETE, OPTIONS`).
   - Aligned `POST /api/v1/auth/login` with existing `OAuth2PasswordRequestForm` (`application/x-www-form-urlencoded`) + optional `society_code`.
   - Explicitly documented `society_id` derivation from authenticated `AuthContext`, `{society_id}/...` S3 document paths with `asyncio.to_thread`, and the 4 MB Vercel proxy upload limit across all proxied uploads (`/excel/inspect` and `/communication/documents`).
3. **`financial-workflows.md`:**
   - Aligned bill & credit field semantics (`approved_credit_applied`, `remaining_advance_credit`, `accumulated_interest`, `paid_principal`, `paid_interest`, `paid_current_charges`).
   - Documented atomic `counters` sequence allocation inside `session`.
   - Explicitly separated immutable append-only ledgers (`payment_allocations`, `credit_transactions`, `interest_ledger`, `member_ledger_entries`, `journal_entries`, `accounting_transactions`, `audit_logs`, `reconciliation_operations`) from mutable summary balances (`bills`, `counters`, `chart_of_accounts`, `bank_accounts`).
4. **`security-design.md`, `system-architecture.md`, `frontend-backend-mapping.md`, `implementation-roadmap.md`:**
   - Added `{society_id}/` S3 key prefixing, `asyncio.to_thread` offloading for `StorageService`, 4 MB upload enforcement across all proxied uploads, `PATCH` standardization, `admin_users` -> `users`/`roles` migration note, and canonical `bills` field mapping to frontend DTOs.

---

## 2. Existing Backend Contracts Preserved
- `Decimal128` monetary storage & `decimal_utils` (`ROUND_HALF_UP`, strict float rejection).
- `tx_utils.run_in_transaction` with `OptimisticConcurrencyError` & transient/commit retry.
- Existing `bills`, `payments`, `payment_allocations`, `credit_transactions`, `interest_ledger`, `reconciliation_operations`, `receipts`, `import_batches`, `login_rate_limits`, `revoked_tokens` structures and existing Phase 4.4 / 4.5B security & financial guarantees.
- `OAuth2PasswordRequestForm` login contract, `__Host-access_token` HttpOnly cookie, HMAC-SHA256 CSRF bound to `jti`, `X-Proxy-Secret`, and DOCX-first downloads.

---

## 3. Remaining Inconsistencies / Notes
- `reconciliation.py` still contains duplicate `/credits*` route definitions in source code (unchanged in Phase 4.1 per documentation-only restriction; scheduled as first code fix in Phase 4.2).
- Existing `backend/` test fixtures and single-society services do not yet pass `society_id` (will be addressed in Phase 4.2 alongside the migration script).

---

## 4. Decisions Still Requiring Approval (Unchanged — Do Not Hardcode)
1. **Interest rate & day-count basis** (`12%`/`360` vs `21%`/`365`).
2. **Grace period & interest start date** (`30` vs `15` days; bill date vs due date + grace).
3. **GST applicability & threshold** on maintenance charge heads.
4. **Non-occupancy charges** percentage cap & trigger rules.
5. **Parking charges** (2W vs 4W & conditional rules).
6. **Accounting basis** (accrual vs cash-basis statutory reports & CoA mappings).
7. **Financial-year closing** lock rules.
8. **Resident UPI payment verification** (`Pending Review` manual approval vs gateway).

---

## 5. Readiness for Phase 4.2
**READY FOR PHASE 4.2 (Foundation, Tenancy & Auth Upgrade).**  
All architecture documents are now internally consistent and aligned with existing `backend/` contracts. Phase 4.2 can safely begin with:
1. Deduplicating `reconciliation.py` routes.
2. Implementing `societies`, `AuthContext` (`society_id`, `role`, `permissions`, `flat_ids`), `users`/`roles`, and `society_id`-scoped `indexes.py` + migration utility (tested on `society_management_test`).
