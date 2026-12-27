# SocietyDesk — Phase 4.4B.2.1: Payment Reversal Integrity Remediation Report

**Status:** Remediated and Verified (Phase 4.4B.3 has **not** started)

---

## 1. Files Changed
- `backend/app/services/journal_posting_service.py`:
  - Added optional `session: Optional[AsyncClientSession] = None` to `reverse_journal_entry` so operational services can invoke the core immutable reversal engine inside their own MongoDB ACID transaction.
- `backend/app/services/payment_service.py`:
  - Replaced `post_operational_gl_event(...)` in `reverse_payment` with an exact lookup of the original payment's posted GL journal (`source_module="payment"`, `source_id=orig_oid`, `voucher_type="Receipt"`, `status="Posted"`).
  - If no original posted GL journal exists (pre-go-live payments, disabled-era payments, or historical imports), no GL reversal journal is created while operational payment reversal and `member_ledger_entries` behavior remain intact.
  - When an original posted GL journal exists, `reverse_journal_entry(..., idempotency_key=f"pay-rev:{req.idempotency_key}", session=session)` reverses its exact posted `accounting_transactions` lines (preserving original `account_id`s and `Decimal128` amounts).
- `backend/tests/integration/test_phase44b2_operational_gl_integration.py`:
  - Updated reversal assertion in `test_integration_operational_gl_hooks_end_to_end_and_isolation`.
  - Added `test_integration_phase44b21_payment_reversal_integrity_and_edge_cases` covering all 8 required regression scenarios on live MongoDB `rs0`.

---

## 2. Transaction Boundaries & Exact Journal Behavior
- **Same-Session Atomicity:** `reverse_payment` passes its active `AsyncClientSession` into `reverse_journal_entry`. Original payment reversal, `payment_allocations` reversal, `member_ledger_entries` debit, original `journal_entries` status transition (`Posted -> Reversed`), compensating `Reversal` journal creation, and `audit_logs` all commit or roll back together.
- **Exact Line Reversal:** Even if `society_accounting_mappings` changes after the original payment is recorded, `reverse_payment` reverses the exact `account_id`s and `Decimal128` amounts from the original `accounting_transactions` lines.
- **Duplicate Prevention:** Guarded by `reverse_payment`'s `reverses_payment_id` check + `reverse_journal_entry`'s `uniq_je_society_source` (`(society_id, "journal_reversal", orig_je_id, "Reversal")`) and conditional `status="Posted"` update.

---

## 3. Backdated Interest (`interest_ledger`) Investigation
- During `record_payment`, backdated payments (`effective_payment_date < last_accrued_through_date`) insert a negative `reconciliation_reversal` entry into `interest_ledger`, reducing `accumulated_interest` on the bill without emitting a separate GL `interest_income` reduction journal.
- During `reverse_payment`, offsetting `recon_entries` restores `accumulated_interest` on the bill via `reversal_reconciliation_reversal_*` in `interest_ledger`. Because `record_payment` never posted a GL `interest_income` reduction, `reverse_payment` must **not** post a separate GL `interest_income` entry either (preventing double-counting of interest income).

---

## 4. Test Results
- **Backend Unit & Security Suite (`backend/tests --ignore=backend/tests/integration`):** **PASS** — **113 passed, 6 warnings in 33.84s**.
- **Isolated Replica-Set Integration Suite (`rs0` / `society_management_test`):** **PASS** — **17 passed, 1 warning in 13.12s** (temporary `mongod` on `127.0.0.1:27018` stopped after testing; `localhost:27017` and production/Atlas untouched).
  - Verified all 8 regression scenarios: pre-go-live payment reversal (no GL), disabled-era payment reversal (no GL), exact-account reversal after mapping change, duplicate reversal rejection, duplicate `record_payment` retry idempotency, overpayment rejection (`₹10,000` vs `₹8,000`), bill generation `Decimal128`/COA lines, and partial payment `Decimal128`/COA lines.
- **Frontend Isolation (`git status --short frontend`):** **PASS** — clean (zero frontend files modified).

---

## 5. Remaining Limitations
- Vendor invoices, general income/expenses (Phase 4.4B.3), and financial report endpoints (Phase 4.4C) are not yet implemented.
- Legacy global `receipt_number_1` unique index remains in `indexes.py` until explicit multi-society migration cutover (different societies in the same calendar year would collide on `RCPT-{YYYY}-00001` unless scoped).
