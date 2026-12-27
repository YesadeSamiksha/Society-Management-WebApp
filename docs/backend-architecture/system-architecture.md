# SocietyDesk — System Architecture

## 1. Existing Backend Condition (Phase 1 Inspection)

An inspection of `backend/` confirms a **working, production-hardened FastAPI billing & reconciliation backend** already exists (originally built for single-society billing, historical XLSM import, and DOCX generation).

### 1.1 Existing Folder Structure
- `backend/app/main.py`: FastAPI application factory (`create_app`), lifespan DB/index bootstrap, security/proxy/Origin middleware, CORS, `/health` endpoint.
- `backend/app/core/`: `config.py` (Pydantic Settings v2 + production secret validation), `security.py` (bcrypt, HS256 JWT with `jti`, `__Host-access_token` cookie + Bearer fallback, HMAC-SHA256 CSRF bound to `jti`, `revoked_tokens` check), `logging.py`.
- `backend/app/db/`: `client.py` (`AsyncMongoClient` with `ReadConcern("majority")` / `WriteConcern("majority")`), `decimal_utils.py` (`Decimal128` conversion, `ROUND_HALF_UP`, strict float rejection), `indexes.py` (`ensure_indexes`), `tx_utils.py` (`run_in_transaction` with transient & commit retry + `OptimisticConcurrencyError`).
- `backend/app/api/v1/`: `router.py`, `auth.py`, `flats.py`, `billing.py`, `payments.py`, `reconciliation.py`, `summaries.py`, `excel.py`.
- `backend/app/schemas/`: `common.py`, `billing.py`, `payment.py`, `resident.py`, `excel.py`.
- `backend/app/services/`: `billing_service.py`, `payment_service.py`, `allocation_strategy.py`, `interest_engine.py`, `credit_service.py`, `reconciliation_service.py`, `excel_service.py`, `document_service.py`, `storage_service.py`, `rate_limit_service.py`, `audit_service.py`.
- `backend/templates/`: Original Word bill template (`Invoice Bill Format_Final.docx`) and Excel templates (`Maintaince_Revise1.xlsm`, `Maintaince_Revise12.xlsm`).
- `backend/tests/`: Comprehensive unit + Atlas integration test suite (`test_phase1` through `test_phase45c`).

### 1.2 Existing Dependencies (`backend/pyproject.toml`)
- Core: `fastapi>=0.115.0`, `uvicorn[standard]>=0.32.0`, `pymongo>=4.9.0`, `pydantic>=2.9.0`, `pydantic-settings>=2.6.0`
- Auth & Security: `python-jose[cryptography]>=3.3.0`, `passlib[bcrypt]>=1.7.4`, `python-multipart>=0.0.12`
- Documents & Spreadsheets: `openpyxl>=3.1.5`, `pandas>=2.2.3`, `docxtpl>=0.19.0`, `python-docx>=1.1.2`, `lxml>=5.0.0`
- Storage: `boto3>=1.35.0`
- Dev/Test: `pytest>=8.3.0`, `pytest-asyncio>=0.24.0`, `httpx>=0.27.0`

### 1.3 Reusable Components vs. Conflicts & Gaps
- **Directly Reusable:**
  - `tx_utils.run_in_transaction`, `decimal_utils` (`Decimal128` + `ROUND_HALF_UP`), `rate_limit_service` (atomic MongoDB rate-limiter with TTL), `storage_service` (private S3 + local dev), `document_service` (DOCX bill/receipt generation), `excel_service` (positional A–AK + legacy accounting convention + XLSM preservation), and `security.py` (cookie/JWT/CSRF/revocation foundation).
- **Conflicts & Gaps for Full SocietyDesk ERP:**
  1. **Single-society vs. Multi-society isolation:** Current collections (`flats`, `bills`, `payments`, `billing_settings`, `audit_logs`, etc.) have no `society_id` field or compound tenant-scoped unique indexes (e.g., `flats.flat_number` is globally unique rather than `(society_id, flat_number)`).
  2. **Single-admin auth vs. Multi-role RBAC + Resident Portal:** `admin_users` & `get_current_admin` only authenticate a single `ADMIN_USERNAME`. SocietyDesk requires multi-user RBAC (`Super Admin`, `Treasurer`, `Accountant`, `Manager`, `Gate Security`) and a `Resident` portal role scoped to `(society_id, unit_ids)`.
  3. **Duplicate routes in `reconciliation.py`:** `reconciliation.py` currently registers `/credits`, `/credits/{bill_id}/apply`, and `/credits/transactions/{tx_id}/reverse` twice (lines 51–84 and 102–135). This must be deduplicated during Milestone 4.
  4. **Missing ERP modules:** No routers/collections yet for Societies, Wings, Committee, Staff, Vendors, Charge Heads config, Double-Entry Accounting (CoA, Journal Entries, Income/Expenses, Bank Recon, Budgets), Financial Reports, Operations (Complaints, Visitors, Parking, Facilities, Assets, Inventory, Attendance), Communication (Notices, Announcements, Meetings, Documents, Notifications), or User/Role Administration.
  5. **CORS methods:** `main.py` allows `["GET", "POST", "PATCH", "DELETE", "OPTIONS"]`; all new update endpoints standardize on `PATCH` (no `PUT` endpoints) to stay consistent with CORS.
  6. **S3 Storage & Event-Loop Offloading:** `StorageService` is synchronous and uses unprefixed keys (`bills/...`, `receipts/...`); all callers must offload via `asyncio.to_thread` and prefix new keys with `{society_id}/`.

---

## 2. Target Production Architecture

```
Browser (Admin ERP / Resident Portal)
   │  HTTPS (Same-Origin /api/v1/*, __Host-access_token HttpOnly cookie + X-CSRF-Token)
   ▼
Vercel Edge / Proxy (frontend/proxy.ts)
   │  Injects X-Proxy-Secret, strips hop-by-hop headers, disables API caching
   ▼
Render Native Python (FastAPI + Uvicorn, no Docker)
   │  Verifies X-Proxy-Secret, Origin, JWT+JTI revocation, CSRF, RBAC + society_id scope
   ├───────────────────────────┬───────────────────────────┐
   ▼                           ▼                           ▼
MongoDB Atlas (PyMongo Async)  Private S3-Compatible       In-Process DOCX Engine
- Read/WriteConcern: majority  - Bills/Receipts (.docx)    - python-docx / lxml
- ACID multi-doc transactions  - Society Docs / Uploads    - Original Word template
- Decimal128 financials        - Pre-signed / streamed     - Local PDF export by admin
```

### Key Architectural Principles
1. **DOCX-First Document Strategy:** Server generates `.docx` bills, receipts, and reports; PDF export is performed locally by the user (no LibreOffice on Render Native Python).
2. **Strict Financial Precision:** All monetary values stored as BSON `Decimal128`, computed in `decimal.Decimal` (`ROUND_HALF_UP`), never `float`.
3. **Immutable Ledgers & Acid Boundaries:** Bills, payment allocations, reversals, credit transactions, interest accruals, and journal entries use append-only/immutable ledger records wrapped in `run_in_transaction`.
4. **Tenant & Role Isolation:** Every domain document carries `society_id: ObjectId`; every service query/index scopes by `society_id`.
