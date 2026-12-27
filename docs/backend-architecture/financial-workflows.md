# SocietyDesk — Financial Integrity & Workflow Design

All financial mutations MUST execute inside `tx_utils.run_in_transaction` with `ReadConcern("majority")` and `WriteConcern("majority")`, using `decimal.Decimal` (`ROUND_HALF_UP`) and BSON `Decimal128`.

### Immutable Ledgers vs. Mutable Summary Balances
- **Immutable Append-Only Records (Never Overwritten/Deleted):** `payment_allocations`, `credit_transactions`, `interest_ledger`, `member_ledger_entries`, `journal_entries`, `accounting_transactions`, `audit_logs`, and `reconciliation_operations`.
- **Mutable Summary Balances (Updated Only Inside ACID Transactions with Optimistic Locking / Atomic `$inc`):** `bills` (`paid_principal`, `paid_interest`, `paid_current_charges`, `paid_amount`, `accumulated_interest`, `approved_credit_applied`, `remaining_advance_credit`, `balance_due`, `status`, `version`), `counters` (`seq`), `chart_of_accounts` (`current_balance`), and `bank_accounts` (`current_balance`).

---

## 1. Core Financial Workflows

### 1.1 Bill Generation (Single & Bulk)
1. **Idempotency & Sequence Allocation:** Caller supplies `Idempotency-Key` (plus unique `(society_id, flat_id, period_year, period_month)`). Bill numbers are allocated atomically inside `session` via `db.counters.find_one_and_update({"_id": f"{society_id}:bill_{period_year}_{period_month:02d}"}, {"$inc": {"seq": 1}}, upsert=True, return_document=ReturnDocument.AFTER, session=session)`.
2. **Transaction:**
   - Read active `maintenance_configs` (charge heads) and flat area/occupancy.
   - Compute `current_charges` from active heads (`Decimal128`).
   - Carry forward prior unpaid principal/interest (never treating `opening_credit_balance` as negative principal).
   - Insert `bills` (`version: 1`) + `member_ledger_entries` (debit `current_charges`) + optional `journal_entries` / `accounting_transactions` (Dr Member Receivable, Cr Maintenance Income heads).

### 1.2 Payment Recording, Partial Payments & Manual Allocation
1. **Explicit Allocation Rule:** Caller explicitly specifies `allocated_principal`, `allocated_interest`, `allocated_current_charges` (sum must equal `amount > 0`). No silent auto-allocation.
2. **Idempotency & Optimistic Concurrency:**
   - Check `payments` by `(society_id, idempotency_key)`; reject mismatched `request_hash` with `409`.
   - Match `bills` with `{_id: bill_id, society_id, version: expected_version}`. If modified concurrently, raise `OptimisticConcurrencyError` so `run_in_transaction` aborts and retries.
3. **Transaction Writes:**
   - Insert `payments` (`status: "Verified"`).
   - Insert immutable `payment_allocations` (one doc per non-zero bucket, unique `(society_id, payment_id, bucket)`).
   - Generate sequential `receipt_number` atomically inside `session` using `db.counters` key `f"{society_id}:receipt_{year}"` and insert `receipts`.
   - Update `bills` (`paid_principal`, `paid_interest`, `paid_current_charges`, `paid_amount`, `balance_due`, `status`, `version + 1`).
   - Insert `member_ledger_entries` (credit `amount`) and `journal_entries` (Dr Bank/Cash, Cr Member Receivable).

### 1.3 Payment Reversal
- **Immutable Reversal:** Original `payments` and `payment_allocations` remain intact; payment status transitions to `"Reversed"` and an immutable `audit_logs` entry is written.
- **Transaction:** Insert negative reversal `payment_allocations` (`entry_type: "reversal"`), restore `bills` (`paid_principal`, `paid_interest`, `paid_current_charges`, `paid_amount`, `balance_due`, `status`, `version + 1`), insert debit `member_ledger_entries`, post reversing `journal_entries`, and write `audit_logs`.

### 1.4 Advance Credit Application & Reversal (Preserving Phase 4.5B Guarantees)
- **Separation:** `opening_credit_balance` is stored separately from `previous_outstanding_principal` (which is `0` for credit-only historical rows). Negative historical AC interest values are preserved in `legacy_excel_fields` and flagged for manual review—never imported as payable interest.
- **Admin-Controlled Application:**
  - Inside `run_in_transaction`: verify `amount <= remaining_advance_credit` and `amount <= eligible_outstanding_charges` (`previous_outstanding_principal + accumulated_interest + (current_charges - paid_current_charges) - approved_credit_applied`).
  - Insert `credit_transactions` (`entry_type: "application"`, unique `(society_id, idempotency_key)`).
  - Update `bills` (`approved_credit_applied += amount`, `remaining_advance_credit -= amount`, `balance_due -= amount`, `version + 1`) — never allowing `balance_due < 0`.
  - Insert `member_ledger_entries` + `audit_logs`.
- **Reversal:** Insert `credit_transactions` (`entry_type: "reversal"`, unique `reverses_transaction_id`), restore `bills.approved_credit_applied`, `bills.remaining_advance_credit`, and `bills.balance_due`, and log reversal in `member_ledger_entries` + `audit_logs`.

### 1.5 Simple Interest Accrual
- Simple interest only (never compound interest on past interest, never charged on advance credits).
- Idempotency enforced via unique index `uniq_bill_accrual_period` on `(bill_id, period_start_date, period_end_date)` in `interest_ledger`.
- Backdated payment reconciliation triggers idempotent interest adjustment entries (`uniq_bill_reconciliation_ref`), never mutating past accrual rows.

### 1.6 Double-Entry Accounting & Bank Reconciliation
- **Balanced Voucher Invariant:** Every `journal_entries` document + its `accounting_transactions` lines are inserted in one MongoDB transaction after asserting `sum(debit) == sum(credit)` and `len(lines) >= 2`.
- **Bank Reconciliation:** Matching/unmatching a `bank_reconciliations` statement line atomically links `matched_journal_entry_id` and records `matched_by_user_id` + `matched_at` without altering posted voucher amounts.

---

## 2. Configurable Business Policies Requiring Confirmation

Do **not** hardcode these society-specific rules in code; store them in `billing_settings` / `societies` and confirm with the society's Managing Committee / CA before production rollout:
1. **Interest Rate & Day-Count Basis:** Existing backend defaults to `12% p.a.` / `360` days / `30` grace days; frontend mock UI displays `21% p.a.` / `15` grace days (Maharashtra Co-op Bye-Laws cap). Confirm exact rate, day-count (`360` vs `365`), and grace period.
2. **Interest Start Date & Component Order:** Confirm whether interest accrues from bill due date + grace period or bill date, and whether current charges ever accrue interest in the same cycle.
3. **GST Applicability:** Confirm whether society monthly maintenance exceeds statutory GST thresholds (e.g. ₹7,500/unit/month) and which charge heads attract GST.
4. **Non-Occupancy & Parking Rules:** Confirm percentage cap on Non-Occupancy Charges (per state bye-laws), conditional parking rates (2W vs 4W), and tenant-occupied triggers.
5. **Accounting Method & FY Cutoff:** Confirm accrual vs cash-basis reporting for AGM statements, Chart of Accounts mapping for each Charge Head, and Financial Year lock/closing date.
6. **Resident Portal Payments:** Confirm whether resident-submitted UPI references enter `"Pending Review"` until Treasurer/Accountant verification, or integrate a payment gateway later.
