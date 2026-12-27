# SocietyDesk — Phase 4.3C Implementation Report (Unified Member Ledger & Outstanding Dues)

**Scope:** `member_ledger_entries`, atomic financial event integration, `GET /api/v1/finance/ledger`, and `GET /api/v1/finance/dues` (4.3C only; 4.3D not started).

---

## 1. Ledger Data Model & Debit/Credit Semantics
- **Collection:** `member_ledger_entries` (append-only, `Decimal128` amounts, tenant-scoped via `society_id`).
- **Fields:** `_id`, `society_id`, `flat_id`, `resident_id`, `transaction_date`, `entry_type`, `source_type`, `source_id`, `description`, `debit` (`Decimal128`), `credit` (`Decimal128`), `reference_number`, `metadata`, `created_at`.
- **Member-Receivable Semantics (Standard Housing Society Ledger):**
  - **Debit (`debit > 0, credit = 0.00`):** Increases member payable balance:
    - `bill`: Current charges (`current_charges`) on bill generation (excludes `previous_outstanding_principal` to prevent double-counting).
    - `interest`: Simple interest accrued (`accrual`).
    - `payment_reversal`: Offsetting debit when a payment is reversed.
    - `credit_reversal`: Offsetting debit when an applied advance credit is reversed.
  - **Credit (`credit > 0, debit = 0.00`):** Decreases member payable balance:
    - `payment`: Verified payment recorded.
    - `credit_application`: Admin-approved advance credit applied to eligible charges.

---

## 2. Financial Event Mapping, Transaction Boundaries & Idempotency
- **Atomic Same-Session Writes:** `record_ledger_entry(..., session=session)` executes inside the existing `run_in_transaction` `_tx(session)` block of:
  - `billing_service.generate_bill` & `accrue_interest_for_bill`
  - `payment_service.record_payment` & `reverse_payment`
  - `credit_service.apply_advance_credit` & `reverse_advance_credit`
- **Reconciliation Non-Duplication:** Historical payment allocation (`reconciliation_service.allocate_historical_payment`) reconciles component buckets of an already-paid historical payment and does **not** emit a duplicate payment credit entry.
- **Idempotency:** Enforced at both service level (`find_one` inside `session`) and index level via `unique(society_id, source_type, source_id, entry_type)` (`uniq_ledger_society_source_entry`).

---

## 3. APIs & RBAC Mapping
| Endpoint | Permission | Access Rules |
|---|---|---|
| `GET /api/v1/finance/ledger` | `ledger:read` | Filters: `flat_id`, `from_date`, `to_date`, `entry_type`, `page`, `page_size`. Computes `opening_balance` (entries before `from_date`), chronological `running_balance`, and `closing_balance`. `RESIDENT` restricted to `auth.flat_ids` (`403` otherwise); `STAFF` blocked (`403`). |
| `GET /api/v1/finance/dues` | `dues:read` | Filters: `wing`, `flat_id`. Aggregates canonical `bills` fields (`total_payable`, `paid_amount`, `approved_credit_applied`, `previous_outstanding_principal`, `accumulated_interest`, `balance_due`). Excludes unreconciled historical bills (`balance_reconciled=False` / `balance_due=None`) from numeric sums while reporting `unreconciled_bills_count`. Blocked for `RESIDENT` and `STAFF` (`403`). |

---

## 4. Historical Data Limitations & Proposed Backfill Strategy
- **Not Backfilled Automatically:** Existing historical `bills`, `payments`, and `credit_transactions` were preserved untouched.
- **Safe vs. Ambiguous Records:**
  - *Safe to backfill later:* Reconciled bills with valid `flat_id` and `society_id`, verified `payments` (`entry_type="payment"`), and `credit_transactions`.
  - *Ambiguous / Require Review:* `unreconciled_historical` bills (`balance_due=None`), `UNALLOCATED_HISTORICAL` payments pending manual reconciliation, suspected duplicates (`possible_duplicate=True`), and negative historical AC interest flags.
- **Proposed Strategy:** Separate dry-run backfill script after historical reconciliation closes, keyed by `(society_id, source_type, source_id, entry_type)` so it remains idempotent.

---

## 5. Indexes Added (`backend/app/db/indexes.py`)
- `member_ledger_entries`:
  - `unique(society_id, source_type, source_id, entry_type)` (`uniq_ledger_society_source_entry`)
  - `idx(society_id, flat_id, transaction_date, created_at)` (`idx_ledger_society_flat_date`)
  - `idx(society_id, entry_type, transaction_date)` (`idx_ledger_society_type_date`)

---

## 6. Test Results & Local Testing
- `backend\.venv\Scripts\python.exe -m pytest backend/tests --ignore=backend/tests/integration -q`: **101 passed** in 13.67s (98 existing tests + 3 new test suites in `test_phase43c_ledger_dues.py`).
- Known limitation: Live MongoDB Atlas integration tests (`backend/tests/integration/`) were not executed (scheduled for Phase 4.3D).
