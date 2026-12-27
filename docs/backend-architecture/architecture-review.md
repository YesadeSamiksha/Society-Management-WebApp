# SocietyDesk — Milestone 3.5 Architecture Review & Implementation Readiness

**Audit Scope:** All 7 documents in `docs/backend-architecture/` cross-checked against actual `backend/app/` source code (`main.py`, `core/config.py`, `core/security.py`, `db/indexes.py`, `db/tx_utils.py`, `db/decimal_utils.py`, `api/v1/auth.py`, `api/v1/reconciliation.py`, `services/billing_service.py`, `services/payment_service.py`, `services/credit_service.py`, `services/storage_service.py`) and `frontend/`.

---

## 1. Executive Verdict

**CONDITIONAL GO (Not Ready for Code Implementation Until Critical Schema/Migration Alignments & Business Policy Decisions Are Finalized).**

The existing FastAPI + PyMongo Async + MongoDB Atlas foundation (`tx_utils`, `decimal_utils`, `credit_service`, `payment_service`, `rate_limit_service`, cookie+CSRF+proxy security) is solid and production-grade for single-society billing. However, **2 Critical issues**, **5 High-priority issues**, and **6 unresolved society business policies** must be resolved in the architecture docs and approved before writing Milestone 4 code.

---

## 2. Prioritized Findings

### Critical Issues (Must Fix Before Milestone 4 Implementation)

1. **`bills` Field-Name Conflict Between `mongodb-schema.md` and Existing Code (`billing_service.py` / `credit_service.py`)**
   - **Finding:** Existing `bills` documents and services use `accumulated_interest`, `approved_credit_applied`, `remaining_advance_credit`, `paid_principal`, `paid_interest`, `paid_current_charges`, `bill_month_label`, `line_items[{code, description, amount}]`, and `status: "undistributed"`. `mongodb-schema.md` Section 2.2 instead wrote `accrued_interest`, `credit_applied`, `line_items[{charge_code, label, amount}]`, and omitted `paid_principal`/`paid_interest`/`paid_current_charges`/`remaining_advance_credit`.
   - **Impact:** Implementing the new schema names as written would break existing `credit_service.py`, `payment_service.py`, `billing_service.py`, and historical data.
   - **Required Correction:** Update `mongodb-schema.md` Section 2.2 to preserve the canonical existing `bills` field names and map them in API DTOs (`frontend-backend-mapping.md`).

2. **Missing `counters` Collection & Multi-Society Sequence Collision (`billing_service.py` / `payment_service.py`)**
   - **Finding:** Existing `_next_receipt_number()` (`payment_service.py`) uses `db.counters` with `_id = f"receipt_{year}"`, and `generate_bill()` (`billing_service.py`) uses `_id = f"bill_{period_year}_{period_month:02d}"`. Neither `counters` nor a `society_id` namespace prefix was documented in `mongodb-schema.md`.
   - **Impact:** Two societies generating bills or receipts in the same month/year would share counters and collide or skip numbers.
   - **Required Correction:** Add `counters` to `mongodb-schema.md` with tenant-scoped `_id` (`f"{society_id}:receipt_{year}"`, `f"{society_id}:bill_{period_year}_{period_month:02d}"`, `f"{society_id}:voucher_{fy}"`).

### High-Priority Issues

3. **Duplicate Route Definitions in `backend/app/api/v1/reconciliation.py`**
   - **Finding:** Lines 51–84 and 102–135 register `/credits`, `/credits/{bill_id}/apply`, and `/credits/transactions/{tx_id}/reverse` twice.
   - **Required Correction:** Remove the duplicate block as the first step of Milestone 4.

4. **CORS `PUT` Method Mismatch (`main.py` vs `api-specification.md`)**
   - **Finding:** `main.py` CORS `allow_methods` is `["GET", "POST", "PATCH", "DELETE", "OPTIONS"]`, while `api-specification.md` specifies `PUT /accounting/budgets`.
   - **Required Correction:** Standardize `PUT /accounting/budgets` to `PATCH /accounting/budgets` (or add `PUT` to `main.py` CORS).

5. **`/api/v1/auth/login` Content-Type & `society_code` Ambiguity (`auth.py` vs `api-specification.md`)**
   - **Finding:** `auth.py` expects `OAuth2PasswordRequestForm` (`application/x-www-form-urlencoded`), while `api-specification.md` lists `society_code` without specifying form-data vs JSON.
   - **Required Correction:** Document `POST /api/v1/auth/login` explicitly (either keep `OAuth2PasswordRequestForm` + optional `society_code` form field, or switch to a typed JSON login schema and update existing auth tests).

6. **S3 Storage Key Prefixing & Event-Loop Offloading (`storage_service.py`)**
   - **Finding:** `StorageService.put_bytes` and `get_bytes` are synchronous and create a new `boto3.client` per call; existing keys (`bills/...`, `receipts/...`) have no `society_id` prefix.
   - **Required Correction:** Require `f"{society_id}/..."` key prefixes on all new uploads, wrap all `StorageService` calls in `asyncio.to_thread`, and reuse/cache the boto3 client safely.

7. **Vercel 4 MB Upload Limit Applies to All Proxied Uploads (`api-specification.md` & `security-design.md`)**
   - **Finding:** The 4 MB Vercel proxy payload cap affects `/communication/documents` uploads as well as `/excel/inspect`.
   - **Required Correction:** Enforce the 4 MB streaming limit consistently on `/communication/documents` (or document direct pre-signed S3 upload if larger PDFs/bye-laws are needed later).

### Medium-Priority Issues

8. **`admin_users` -> `users` + `roles` Transition:** Document whether `admin_users` is migrated into `users` with `role="Super Admin"` or supported via dual-lookup during Phase 1.
9. **Financial Year (`2026-27`) Query Scoping:** `frontend` header has an active FY selector (`2026-27`, `2025-26`, `2024-25`). Ensure `bills`, `payments`, `journal_entries`, `accounting_transactions`, `budgets`, and `reports` accept `financial_year` (or date range) consistently.
10. **PII Redaction in `audit_logs`:** Enforce an explicit allowlist of safe metadata fields (`flat_id`, `bill_id`, `amount`, `voucher_no`) in `audit_service.py` so resident names/phones/emails are never written to `audit_logs` or application logs.

---

## 3. Multi-Society Migration Safety Plan (Do Not Execute Yet)

Existing single-society collections (`admin_users`, `billing_settings`, `flats`, `residents`, `bills`, `bill_distributions`, `interest_ledger`, `payments`, `payment_allocations`, `reconciliation_operations`, `receipts`, `import_batches`, `audit_logs`, `credit_transactions`, `counters`) have no `society_id` and use global unique indexes (e.g., `flats.flat_number`, `bills.bill_number`, `bills.(flat_id, period_year, period_month)`, `receipts.receipt_number`).

### Safe Migration Sequence
1. **Pre-Migration Backup:** Take an on-demand MongoDB Atlas snapshot and `mongodump` archive of the target database; verify restore into an isolated test database (`society_management_migration_test`).
2. **Create Initial Society:** Insert the default `societies` document (capturing `_id` as `DEFAULT_SOCIETY_ID`).
3. **Backfill `society_id` Idempotently:** Update every existing collection with `updateMany({"society_id": {"$exists": false}}, {"$set": {"society_id": DEFAULT_SOCIETY_ID}})`. For `counters`, migrate `_id` keys (`receipt_2026` -> `{DEFAULT_SOCIETY_ID}:receipt_2026`, `bill_2026_12` -> `{DEFAULT_SOCIETY_ID}:bill_2026_12`) without resetting `seq`.
4. **Create Compound Tenant Indexes:** Build all new `society_id`-prefixed unique and query indexes (`unique(society_id, flat_number)`, `unique(society_id, bill_number)`, `unique(society_id, receipt_number)`, `unique(society_id, idempotency_key)`, etc.).
5. **Verify Before Dropping Old Indexes:** Assert document counts before == after per collection, zero docs with missing `society_id`, and sum of `bills.balance_due` + `payments.amount` unchanged. Only after verification, drop the legacy non-tenant unique indexes (`flat_number_1`, `bill_number_1`, `receipt_number_1`, etc.).
6. **Rollback Strategy:** If any verification check fails, restore from the pre-migration snapshot/dump or drop new indexes and revert application code to the pre-migration tag.

---

## 4. Financial Integrity & Security Review

- **Financial Integrity:** `Decimal128` + `decimal_utils.to_decimal` (rejects `float`) + `run_in_transaction` + `OptimisticConcurrencyError` (`version`) + `idempotency_key` (`409` on hash mismatch) provide strong protection against duplicate payments, double credit applications, and partial writes.
  - **Key Risk to Guard During Milestone 4:** When adding `member_ledger_entries` and `journal_entries` emission into `billing_service`, `payment_service`, and `credit_service`, all writes **must** occur inside the **same** `async def _tx(session)` transaction, with `unique(society_id, source_type, source_id)` on `member_ledger_entries` and `sum(debit) == sum(credit)` assertion before inserting `journal_entries` + `accounting_transactions`.
- **Security & Trust Boundaries:**
  - `__Host-access_token` HttpOnly cookie + `jti` revocation (`revoked_tokens` TTL) + HMAC-SHA256 CSRF + `X-Proxy-Secret` + exact `Origin` check + `login_rate_limits` TTL are already verified in `backend/app/`.
  - **Critical Gap for Multi-User/Resident Expansion:** Every new service function must accept `AuthContext(user_id, society_id, role, permissions, flat_ids)` and enforce `society_id` in **every** MongoDB filter (`find_one`, `update_one`, `aggregate`) plus `flat_id in auth.flat_ids` for `Resident` callers—including on `.docx` bill/receipt/document downloads.

---

## 5. Business Policy Checklist (Requires Owner / Committee Confirmation)

Do **not** hardcode these policies; confirm each before Milestone 4 billing/accounting implementation:

| # | Policy Area | Current State in Repo | Decision Required |
|---|---|---|---|
| 1 | **Interest Rate & Day-Count Basis** | Backend `12% p.a.` / `360` days; Mock UI `21% p.a.` / `15` grace days | Confirm exact annual simple interest rate, `360` vs `365` day-count basis |
| 2 | **Grace Period & Interest Start Date** | Backend `30` days; Mock UI `15` days | Confirm grace days and exact accrual start date (bill date vs due date + grace) |
| 3 | **GST Applicability** | Mock heads `gstApplicable: false` | Confirm statutory threshold (e.g., ₹7,500/unit/month) & which heads attract GST |
| 4 | **Non-Occupancy Charges** | Mock head `₹250` conditional | Confirm percentage cap (e.g., 10% of service charges) and tenant-occupied trigger |
| 5 | **Parking Charges** | Mock head `₹500` conditional | Confirm 2W vs 4W rates and multi-vehicle rules |
| 6 | **Accounting Basis** | Double-entry CoA + Cash/Bank Books | Confirm accrual vs cash-basis for AGM Income & Expenditure and CoA head mappings |
| 7 | **Financial Year Closing** | Header selector `2026-27` (`04-01` start) | Confirm FY lock/freeze rule preventing backdated edits after statutory audit |
| 8 | **UPI Payment Verification** | Resident mock submits UTR as `Pending Review` | Confirm manual Treasurer/Accountant verification workflow vs future payment gateway |

---

## 6. Deployment Architecture Review

- **Vercel (`frontend/proxy.ts`):** Serves SPA static assets, strips client `x-proxy-secret`, injects `PROXY_SECRET`, forwards cookies/CSRF/binary streams, disables API caching, enforces 4 MB upload limit.
- **Render Native Python (no Docker):** Runs FastAPI/Uvicorn, validates `X-Proxy-Secret` and `Origin`, executes Python `docxtpl`/`python-docx` DOCX generation without LibreOffice.
- **MongoDB Atlas:** Primary datastore (`ReadConcern`/`WriteConcern` `"majority"`), multi-document ACID transactions, TTL indexes (`login_rate_limits`, `revoked_tokens`). Ensure Atlas automated backups + Point-in-Time Recovery (PITR) are enabled and verified with an isolated restore drill.
- **Private S3-Compatible Storage:** Stores `.docx` bills, receipts, Excel imports, and society documents privately; streamed only through authenticated/authorized FastAPI endpoints. Enable bucket versioning and server-side encryption.
- **Risks to Watch:** Render free/starter cold starts + Vercel serverless proxy function timeout (keep bulk bill generation fast or batched) and Render `TRUST_PROXY_HEADERS=False` keeping IP-based login rate limiting conservative behind Vercel's edge IPs (consider supplementing IP rate limit with `username` rate-limit key in Milestone 4).

---

## 7. Implementation Readiness Checklist

- [ ] **Docs Updated:** Fix `bills` field names and add `counters` collection in `mongodb-schema.md`; align `PUT` vs `PATCH` and `/auth/login` format in `api-specification.md`; note 4 MB limit on all proxied uploads.
- [ ] **Business Policies Confirmed:** All 8 items in Section 5 signed off by society/product owner.
- [ ] **Migration Plan Approved:** Initial `societies` seed + `society_id` backfill + compound index swap tested on `society_management_test` / isolated migration DB.
- [ ] **Atlas & S3 Verified:** Confirm Atlas PITR/snapshots and S3 bucket versioning/encryption in target environments.
- [ ] **Milestone 4 Kickoff:** Begin with Phase 1 (deduplicate `reconciliation.py`, add `societies` + `society_id` indexes, RBAC + `AuthContext`).
