# SocietyDesk — Phase 4.3D.2: Multi-Society Bill Number Remediation

---

## 1. Inspection Summary
- **`billing_service.py`:** `generate_bill` uses a society-scoped counter (`{society_id}:bill_{period_year}_{period_month:02d}`) and formats `bill_number` as `{YY}{MM}{seq:03d}` (e.g., `2604001`).
- **External & Internal Usage:** `bill_number` is displayed on generated Word bills (`Bill_No` MERGEFIELD in `document_service.py`), included in DOCX/PDF filenames (`Bill_{bill_number}.docx`), stored as `reference_number` in `member_ledger_entries` and `audit_logs`, and sorted numerically in `excel_service.py` (`int(b["bill_number"]) if str(b["bill_number"]).isdigit() else b["bill_number"]`).
- **Historical & Excel Behavior:** `excel_service.py` already scopes duplicate `bill_number` checks using `tenant_query(eff_society_id, {"bill_number": p["bill_number"]})`.
- **Root Cause of Collision:** `backend/app/db/indexes.py` still created a global unique index `bill_number_1` alongside a non-unique `idx_society_bill_number`. Two societies generating bills in the same month both start at `seq=1`, producing identical `bill_number` values that collided on `bill_number_1`.

---

## 2. Design Decision
- **Selected Design:** Preserve the existing `{YY}{MM}{seq:03d}` display format and replace the global `bill_number_1` unique index definition with a society-scoped unique index `uniq_society_bill_number` on `(society_id, bill_number)` with `partialFilterExpression={"society_id": {"$type": "objectId"}}`.
- **Why this design:**
  1. Preserves 100% compatibility with historical Excel bills, Word `Bill_No` MERGEFIELDs, receipt/ledger references, and numeric sorting in Excel exports.
  2. Enforces strict uniqueness within each society while allowing independent societies to use identical monthly sequence numbers.
  3. Uses a partial filter on `society_id` (`$type: "objectId"`) so pre-backfill legacy documents without `society_id` do not block `ensure_indexes(db)`.

---

## 3. Implementation & Migration Safety
- **`backend/app/db/indexes.py`:** Replaced `IndexModel([("bill_number", ASCENDING)], unique=True)` and non-unique `idx_society_bill_number` with `uniq_society_bill_number` (`unique=True`, `partialFilterExpression={"society_id": {"$type": "objectId"}}`).
- **`backend/app/db/migrations/m001_multi_society_foundation.py`:**
  - Added read-only `check_bill_number_index_readiness(db)` to detect bills missing `society_id` and duplicate `(society_id, bill_number)` pairs, reporting affected IDs and `safe_to_replace_index`.
  - Integrated `bill_number_readiness` into `run_m001_migration(..., dry_run=...)`.
  - Guarded `drop_legacy_global_indexes(db, dry_run=False, approved=True)` so it refuses (`RuntimeError`) to drop `bills.bill_number_1` if `missing_society_id_count > 0` or `duplicate_count > 0`.
  - No historical bills are rewritten or deleted; no production/Atlas index drops were executed.

---

## 4. Verification Results

| Check | Command / Scope | Status | Result |
|---|---|---|---|
| **Backend Unit & Security Suite** | `backend\.venv\Scripts\python.exe -m pytest backend/tests --ignore=backend/tests/integration -q` | **PASS** | **103 passed** in 20.12s (includes 2 new tests in `backend/tests/test_phase43d2_bill_number.py`) |
| **Isolated Replica-Set Integration Suite** | `$env:RUN_MONGO_INTEGRATION="1"; $env:MONGODB_URI="mongodb://127.0.0.1:27018/?replicaSet=rs0"; backend\.venv\Scripts\python.exe -m pytest backend/tests/integration -v` | **PASS** | **11 passed** in 3.13s on `rs0` (`society_management_test`) |
| **Cross-Society Same-Month Bill Number** | `test_integration_cross_society_same_month_bill_number_and_within_society_uniqueness` | **PASS** | Verified Society A and Society B both generated `seq=1` in the same year/month with identical `bill_number` without collision |
| **Duplicate Within Same Society** | `test_integration_cross_society_same_month_bill_number_and_within_society_uniqueness` | **PASS** | Verified duplicate `(society_id, bill_number)` insert raises `DuplicateKeyError` |
| **Migration Dry-Run & Repeat-Run** | `test_integration_phase43_indexes_and_m001_dry_run_in_single_loop` + `test_phase43d2_bill_number.py` | **PASS** | Verified read-only readiness check, repeat dry-run consistency, and refusal to drop `bill_number_1` when unsafe |
| **Frontend Isolation** | `git status --short frontend` | **PASS** | Clean (zero frontend files modified) |
| **Existing Pre-Migration Production/Atlas DB Drop** | Manual production index replacement | **NOT VERIFIED / NOT EXECUTED** | Blocked by design until `m001` backfill + `check_bill_number_index_readiness(db)` confirms `safe_to_replace_index == True` and explicit operator approval is given |

---

## 5. Required Production Cutover Steps (When Approved)
1. Take a restorable MongoDB Atlas backup.
2. Run `run_m001_migration(db, dry_run=True)` and inspect `bill_number_readiness` (`missing_society_id_count` and `duplicate_count`).
3. Run `run_m001_migration(db, dry_run=False)` to backfill `society_id` and create `uniq_society_bill_number`.
4. Re-run `check_bill_number_index_readiness(db)` and confirm `safe_to_replace_index == True` and `society_unique_index_present == True`.
5. Only then execute `drop_legacy_global_indexes(db, dry_run=False, approved=True)`.
