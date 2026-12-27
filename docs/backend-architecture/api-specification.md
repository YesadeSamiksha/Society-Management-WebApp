# SocietyDesk — REST API Specification

Base Prefix: `/api/v1` (except `/health`).

## 1. Conventions

### 1.1 Standard Pagination & Filtering
List endpoints support:
- Query params: `page` (default `1`, min `1`), `page_size` (default `20`, max `100`), `search` (optional string), `sort_by`, `sort_dir` (`asc|desc`), plus module-specific filters (`status`, `wing_id`, `flat_id`, `financial_year`, `from_date`, `to_date`).
- Response envelope:
```json
{
  "items": [],
  "total": 96,
  "page": 1,
  "page_size": 20,
  "total_pages": 5
}
```

### 1.2 Error Response Convention
All errors return RFC-style FastAPI JSON without stack traces, internal paths, or PII:
- `400 Bad Request`: Validation/malformed file/business rule violation.
- `401 Unauthorized`: Missing, expired, or revoked JWT/cookie.
- `403 Forbidden`: Missing `X-Proxy-Secret`, invalid `Origin`, missing/invalid `X-CSRF-Token`, or insufficient role permission / cross-society access attempt.
- `404 Not Found`: Resource does not exist within caller's `society_id`.
- `409 Conflict`: Duplicate key, idempotency conflict (different payload hash), or optimistic version mismatch.
- `413 Payload Too Large`: Upload exceeds the 4 MB Vercel proxy limit (applies to all proxied multipart uploads including `/excel/inspect` and `/communication/documents`).
- `429 Too Many Requests`: Login rate limit exceeded (includes `Retry-After` header).

### 1.3 Monetary & Date Formats
- Monetary strings in JSON (`"1500.00"`), serialized from `Decimal128` (never IEEE-754 floats for financial mutations).
- Dates in ISO 8601 (`YYYY-MM-DD` / UTC `YYYY-MM-DDTHH:MM:SSZ`).

### 1.4 Tenancy & CORS Alignment
- **Society Derivation:** `society_id` is always derived from the authenticated `AuthContext` (JWT/cookie claims or `users` record), never accepted as an untrusted client override.
- **CORS Methods:** Standardized on `GET`, `POST`, `PATCH`, `DELETE`, `OPTIONS` (matching `backend/app/main.py` without requiring `PUT`).

---

## 2. Endpoint Catalogue by Module

### 2.1 Authentication & Session (`/api/v1/auth`)
| Method | Path | Auth / Permission | Request / Notes | Response |
|---|---|---|---|---|
| `POST` | `/auth/login` | Public (Rate-limited, Origin-checked) | Preserves `OAuth2PasswordRequestForm` (`application/x-www-form-urlencoded`: `username`, `password`; optional `society_code` query/form during multi-society migration) | Sets HttpOnly cookie, returns `access_token`, `token_type`, `csrf_token`, `user`, `role`, `permissions`, `society_id` |
| `GET` | `/auth/me` | Authenticated | — | Current user profile, `role`, `permissions`, `flat_ids`, `csrf_token` |
| `POST` | `/auth/logout` | Authenticated + CSRF | — | Clears cookie, inserts `jti` into `revoked_tokens` |

### 2.2 Society Management (`/api/v1/society`, `/api/v1/flats`, `/api/v1/residents`)
| Method | Path | Permission | Notes |
|---|---|---|---|
| `GET` | `/society/profile` | `society:read` | Returns active society profile |
| `PATCH` | `/society/profile` | `society:write` | Updates registration, PAN/TAN/GSTIN, contact info |
| `GET` / `POST` | `/society/wings` | `society:read` / `society:write` | List/create wings |
| `PATCH` | `/society/wings/{wing_id}` | `society:write` | Update wing details |
| `GET` / `POST` | `/flats` | `flats:read` / `flats:write` | Preserves & scopes existing `/flats` by `society_id` |
| `GET` / `PATCH` | `/flats/{flat_id}` | `flats:read` / `flats:write` | Unit detail & occupancy updates |
| `GET` / `POST` | `/residents` | `residents:read` / `residents:write` | Preserves & scopes `/residents` |
| `GET` / `PATCH` | `/residents/{resident_id}` | `residents:read` / `residents:write` | Resident updates |
| `GET` / `POST` / `DELETE` | `/society/committee` | `society:read` / `society:write` | Committee roster management |
| `GET` / `POST` / `PATCH` | `/society/staff` | `staff:read` / `staff:write` | Staff directory & shifts |
| `GET` / `POST` / `PATCH` | `/society/vendors` | `vendors:read` / `vendors:write` | Vendor & AMC registry |

### 2.3 Maintenance Billing (`/api/v1/billing`)
| Method | Path | Permission | Notes |
|---|---|---|---|
| `GET` | `/billing/summary` | `billing:read` | Dashboard KPIs & monthly billed/collected series |
| `GET` / `POST` | `/billing/charge-heads` | `billing:read` / `billing:config` | Configurable charge heads (`Fixed`, `Per Sq.Ft.`, `Conditional`) |
| `PATCH` | `/billing/charge-heads/{head_id}` | `billing:config` | Toggle active / update rate |
| `GET` / `POST` | `/billing/bills` | `billing:read` / `billing:write` | List bills (paginated/filtered) or create single bill |
| `GET` | `/billing/bills/{bill_id}` | `billing:read` (or Resident owning flat) | Full bill breakdown + line items |
| `POST` | `/billing/bills/bulk-generate` | `billing:write` | Preview or commit bulk cycle (`Idempotency-Key` required) |
| `GET` | `/billing/bills/{bill_id}/download` | `billing:read` (or Resident owning flat) | Streams `.docx` bill (`Content-Disposition: attachment`) |
| `POST` | `/billing/distributions` | `billing:write` | Marks bill distribution snapshot |

### 2.4 Payment Collection & Reconciliation (`/api/v1/payments`, `/api/v1/reconciliation`)
> **Note:** Deduplicate existing `/credits`, `/credits/{bill_id}/apply`, and `/credits/transactions/{tx_id}/reverse` routes in `backend/app/api/v1/reconciliation.py` during Phase 4.2.
| Method | Path | Permission | Notes |
|---|---|---|---|
| `GET` | `/payments/summary` | `payments:read` | Mode breakdown & collection totals |
| `GET` / `POST` | `/payments` | `payments:read` / `payments:write` | Record manual-allocation payment (`Idempotency-Key` + `bill_version`) |
| `GET` | `/payments/{payment_id}` | `payments:read` (or Resident owning flat) | Receipt & component allocation details |
| `POST` | `/payments/{payment_id}/reverse` | `payments:reverse` | Immutable reversal entry + bill restoration |
| `GET` | `/payments/{payment_id}/receipt/download` | `payments:read` (or Resident owning flat) | Streams `.docx` receipt |
| `GET` | `/payments/receipts` | `payments:read` | Paginated issued receipts list |
| `GET` | `/reconciliation/pending` | `reconciliation:read` | Lists `UNALLOCATED_HISTORICAL` & suspected duplicates |
| `POST` | `/reconciliation/payments/{payment_id}/allocate` | `reconciliation:write` | Explicit manual component allocation |
| `POST` | `/reconciliation/payments/{payment_id}/resolve-duplicate` | `reconciliation:write` | Marks duplicate status without deletion |

### 2.5 Dues, Interest, Credits & Member Ledger (`/api/v1/finance`, `/api/v1/billing/interest`, `/api/v1/reconciliation/credits`)
| Method | Path | Permission | Notes |
|---|---|---|---|
| `GET` | `/finance/dues` | `billing:read` | Outstanding bills & arrears summary |
| `GET` / `PATCH` | `/billing/interest/policy` | `billing:read` / `billing:config` | View/update interest rate & grace days |
| `POST` | `/billing/interest/accrue` | `billing:write` | Runs idempotent simple-interest accrual |
| `GET` | `/billing/interest/ledger` | `billing:read` | Lists immutable `interest_ledger` entries |
| `GET` | `/reconciliation/credits` | `credits:read` | Lists advance-credit records & negative AC flags |
| `POST` | `/reconciliation/credits/{bill_id}/apply` | `credits:approve` | Admin-approved credit application (`Idempotency-Key`) |
| `POST` | `/reconciliation/credits/transactions/{tx_id}/reverse` | `credits:approve` | Immutable credit reversal (`Idempotency-Key`) |
| `GET` | `/finance/ledger` | `ledger:read` (or Resident owning flat) | Paginated `member_ledger_entries` |

### 2.6 Accounting & Financial Reports (`/api/v1/accounting`, `/api/v1/reports`)
| Method | Path | Permission | Notes |
|---|---|---|---|
| `GET` | `/accounting/summary` | `accounting:read` | Cash/bank, income, expense, unmatched BRS counts |
| `GET` / `POST` / `PATCH` | `/accounting/coa` | `accounting:read` / `accounting:write` | Chart of Accounts |
| `GET` / `POST` | `/accounting/journal-entries` | `accounting:read` / `accounting:write` | Balanced Dr=Cr vouchers (`Idempotency-Key`) |
| `GET` / `POST` | `/accounting/income-expenses` | `accounting:read` / `accounting:write` | Filterable by `entry_type=Income\|Expense` |
| `GET` | `/accounting/general-ledger` | `accounting:read` | Account-filtered `accounting_transactions` |
| `GET` / `POST` | `/accounting/bank-accounts` | `accounting:read` / `accounting:write` | Society bank & cash accounts |
| `GET` / `POST` | `/accounting/bank-reconciliation` | `accounting:read` / `accounting:write` | Import statement / match-unmatch entries |
| `GET` / `PATCH` | `/accounting/budgets` | `accounting:read` / `accounting:write` | Annual budget vs YTD actuals (`PATCH` aligned with CORS) |
| `GET` | `/reports/{report_type}` | `reports:read` | `trial-balance`, `balance-sheet`, `income-expenditure`, `receipts-payments`, `cash-book`, `bank-book`, `collection`, `expense`, `outstanding`, `member-ledger`, `audit` |
| `GET` | `/reports/{report_type}/export` | `reports:read` | Streams `.xlsx` or `.csv` report |

### 2.7 Operations, Communication & Administration
| Module Prefix | Endpoints | Permissions |
|---|---|---|
| `/api/v1/operations/complaints` | `GET`, `POST`, `GET /{id}`, `PATCH /{id}` | `complaints:read`, `complaints:write`, `complaints:manage` |
| `/api/v1/operations/visitors` | `GET`, `POST`, `POST /{id}/checkout` | `visitors:read`, `visitors:write` |
| `/api/v1/operations/parking` | `GET`, `POST`, `PATCH /{slot_id}` | `parking:read`, `parking:write` |
| `/api/v1/operations/facilities` | `GET`, `POST`, `PATCH /{booking_id}/status` | `facilities:read`, `facilities:book`, `facilities:approve` |
| `/api/v1/operations/assets` | `GET`, `POST`, `PATCH /{id}` | `assets:read`, `assets:write` |
| `/api/v1/operations/inventory` | `GET`, `POST`, `PATCH /{id}` | `inventory:read`, `inventory:write` |
| `/api/v1/operations/attendance` | `GET`, `POST` | `staff:read`, `staff:write` |
| `/api/v1/communication/notices` | `GET`, `POST`, `PATCH /{id}`, `DELETE /{id}` | `notices:read`, `notices:write` |
| `/api/v1/communication/announcements` | `GET`, `POST` | `notices:write` |
| `/api/v1/communication/meetings` | `GET`, `POST`, `PATCH /{id}` | `meetings:read`, `meetings:write` |
| `/api/v1/communication/documents` | `GET`, `POST` (4 MB max, `{society_id}/documents/...` S3 key), `GET /{id}/download` (auth + `society_id` + visibility check, `asyncio.to_thread`) | `documents:read`, `documents:write` |
| `/api/v1/communication/notifications` | `GET`, `POST /mark-read` | Authenticated |
| `/api/v1/admin/users` & `/roles` | `GET`, `POST`, `PATCH` | `admin:users` |
| `/api/v1/admin/settings` & `/audit-logs` | `GET`, `PATCH` / `GET` | `admin:settings` / `admin:audit` |
| `/api/v1/resident/*` | `dashboard`, `bills`, `payments`, `complaints`, `facilities`, `notices`, `profile` | `resident:portal` (strictly scoped to caller's `flat_ids`) |
| `/api/v1/excel/*` | `POST /inspect`, `POST /import/{batch_id}`, `GET /export` | `excel:import`, `excel:export` |
| `/api/v1/summaries/overview` | `GET` | `dashboard:read` |
