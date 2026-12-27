# SocietyDesk — Phase 4.3D & 4.3D.1 Verification & Isolated MongoDB Integration Report

---

## 1. Environment & Database Isolation Confirmation
- **Target Test DB:** `society_management_test` (enforced by `REQUIRED_TEST_DB = "society_management_test"` in `backend/tests/integration/conftest.py`).
- **Isolated Replica-Set Instance (Phase 4.3D.1):** Dedicated single-node `mongod.exe` (`rs0`) started on `127.0.0.1:27018` with a scratch data directory (`mongo_rs0_data`), leaving the pre-existing standalone `localhost:27017` service untouched and stopped cleanly after testing.
- **Replica-Set Verification:** `db.admin.command("hello")` returned `{'setName': 'rs0', 'isWritablePrimary': True, 'me': '127.0.0.1:27018'}`.
- **Production Safety:** Production/Atlas databases and `backend/.env` were **not** accessed, modified, or migrated.

---

## 2. Exact Test Commands & Results

| Command | Scope | Result |
|---|---|---|
| `backend\.venv\Scripts\python.exe -m pytest backend/tests --ignore=backend/tests/integration -q` | Complete non-integration backend unit suite (auth, security, Excel, reconciliation, Phase 4.2/4.2.1/4.2.2, Phase 4.3A/4.3B/4.3C, Phase 4.3D.2) | **PASS** — **103 passed** in 20.12s |
| `$env:RUN_MONGO_INTEGRATION="1"; $env:MONGODB_URI="mongodb://127.0.0.1:27018/?replicaSet=rs0"; backend\.venv\Scripts\python.exe -m pytest backend/tests/integration -v` | Isolated `society_management_test` integration suite on `rs0` (5 existing tests in `test_mongo_integration.py` + 6 Phase 4.3D/4.3D.2 tests in `test_phase43d_tenancy_ledger_integration.py`) | **PASS** — **11 passed** in 3.13s |
| `git status --short frontend` | Frontend isolation check | **PASS** — Clean (zero frontend files modified) |

---

## 3. Blockers Resolved (Phase 4.3D.1)

1. **`test_mongo_integration.py` `timedelta` defect (`FIXED`):**
   - Added missing `timedelta` import to `from datetime import date, datetime, timedelta, timezone` in `backend/tests/integration/test_mongo_integration.py`.
2. **Standalone `mongod` transaction blocker (`RESOLVED`):**
   - Launched an isolated single-node `rs0` replica set on `127.0.0.1:27018` without modifying `localhost:27017`. All 10 MongoDB ACID transaction, concurrency, ledger, credit, and isolation integration tests passed against `society_management_test`.
3. **Migration `m001` dry-run `AsyncMongoClient` error (`DIAGNOSED & VERIFIED`):**
   - Root cause was a CLI one-liner calling `asyncio.run(...)` twice on a single `AsyncMongoClient` instance (`RuntimeError: Cannot use AsyncMongoClient in different event loop`), not a bug in `m001_multi_society_foundation.py`.
   - Verified `await run_m001_migration(db, dry_run=True, society_code=...)` inside a single event loop in `test_integration_phase43_indexes_and_m001_dry_run_in_single_loop` (`PASS`, zero writes to `db.societies`).

---

## 4. Verification Classification Matrix

| Area | Status | Notes |
|---|---|---|
| **Non-Integration Unit & Security Suite** | **PASS** | 101/101 tests pass. |
| **Existing MongoDB Integration Suite (`test_mongo_integration.py`)** | **PASS** | 5/5 tests pass on `rs0` (`society_management_test`): indexes/duplicate rejection, ACID rollback, Decimal128 roundtrip + concurrent payments, concurrent historical reconciliation, atomic login rate limiting + TTL index. |
| **Bill, Payment, Credit & Reversal Ledger Atomicity** | **PASS** | Verified on `rs0`: `generate_bill` (`bill` debit), partial/full `record_payment` (`payment` credit), `reverse_payment` (`payment_reversal` debit), `apply_advance_credit` (`credit_application` credit), `reverse_advance_credit` (`credit_reversal` debit), `list_member_ledger`, and `get_outstanding_dues` all reconcile cleanly with `Decimal128`. |
| **Mid-Transaction Ledger Failure Rollback** | **PASS** | Verified on `rs0`: raising inside `record_ledger_entry` rolls back `generate_bill` and `record_payment` with zero orphan bills, payments, allocations, receipts, or ledger rows. |
| **Idempotency & Concurrent Bill/Ledger Ops** | **PASS** | Verified on `rs0`: duplicate `record_payment` returns existing payment without duplicate ledger rows; concurrent `generate_bill` calls produce distinct `bill_number`s and 2 `member_ledger_entries`. |
| **Two-Society Isolation & Resident RBAC** | **PASS** | Verified on `rs0`: `list_member_ledger` and `get_outstanding_dues` strictly isolate Society A vs Society B; `allowed_flat_ids` restricts resident access and raises `PermissionError` on unauthorized flats. |
| **Index & `m001` Dry-Run Verification** | **PASS** | Verified compound indexes on `societies`, `wings`, `committee_members`, `staff`, `vendors`, `maintenance_configs`, `member_ledger_entries`, `credit_transactions`; verified `m001` dry-run performs zero writes. |

---

## 5. Findings & Remaining Limitations

1. **Legacy Global `bill_number_1` Index (`RESOLVED IN CODEBASE — Phase 4.3D.2`):**
   - Replaced global `bill_number_1` in `backend/app/db/indexes.py` with society-scoped `uniq_society_bill_number` (`(society_id, bill_number)`, `unique=True`, `partialFilterExpression={"society_id": {"$type": "objectId"}}`) and added `check_bill_number_index_readiness(db)` to `m001_multi_society_foundation.py`. See `docs/backend-architecture/phase-4.3D.2-bill-number-remediation.md`. For pre-existing databases, dropping `bill_number_1` remains gated behind `drop_legacy_global_indexes(db, dry_run=False, approved=True)`.
2. **Ledger Unique Key Granularity:**
   - `uniq_ledger_society_source_entry` (`society_id`, `source_type`, `source_id`, `entry_type`) assumes 1 ledger row per `(source_id, entry_type)`. Future multi-line postings from one source will require a `line_index` field.

---

## 6. Recommended Next Milestone
- Resolve whether `bill_number_1` should be replaced by a compound `(society_id, bill_number)` unique index via the approved migration runbook or whether `bill_number` should include a society prefix before onboarding a second live society.
- Proceed to **Phase 4.4 (Double-Entry Accounting & Financial Reports)** or **Frontend Integration** as prioritized.
