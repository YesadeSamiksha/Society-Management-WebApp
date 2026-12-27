# SocietyDesk — Phase 4.4B.2 Implementation Report: Operational GL Posting Hooks

**Status:** Implemented and Verified (Phase 4.4B.3 has **not** started)

---

## 1. Files Changed & Created

### Modified
- `backend/app/services/accounting_foundation_service.py` — Added `session: Optional[AsyncClientSession] = None` to `compute_accounting_readiness` so readiness checks inside active MongoDB transactions read from the transaction snapshot.
- `backend/app/services/journal_posting_service.py`:
  - Added `DuplicateResourceError` recovery to `approve_and_post_opening_balance` (returning the committed `Posted` opening-balance draft deterministically if posted concurrently).
  - Implemented `post_operational_gl_event(...)` with opt-in gating (`accounting_enabled=False` → no-op), incomplete-config fail-closed enforcement, `accounting_go_live_date` protection, `society_accounting_mappings` resolution, and same-session `post_journal_entry(..., allow_control_accounts=True, session=session)` execution.
- `backend/app/services/billing_service.py` — Wired `post_operational_gl_event` inside `_tx(session)` of `generate_bill` and `accrue_interest_for_bill`.
- `backend/app/services/payment_service.py` — Wired `post_operational_gl_event` inside `_tx(session)` of `record_payment` and `reverse_payment`.
- `backend/app/services/credit_service.py` — Wired `post_operational_gl_event` inside `_tx(session)` of `apply_advance_credit` and `reverse_advance_credit`.

### Created
- `backend/tests/test_phase44b2_operational_gl.py` — Unit tests for opt-in disabled no-op, incomplete-config fail-closed, pre-go-live skipping, and opening-balance `DuplicateResourceError` race recovery.
- `backend/tests/integration/test_phase44b2_operational_gl_integration.py` — Live MongoDB replica-set (`rs0` / `society_management_test`) integration tests for all 5 operational GL hooks, pre-go-live/disabled isolation, and same-session atomic rollback when GL posting fails.

---

## 2. Operational GL Posting Mappings

All accounts are resolved dynamically per society from `society_accounting_mappings` (never hardcoded IDs or rates):

| Operational Event | `source_module` | `voucher_type` | Debit Mapping Key | Credit Mapping Key |
|---|---|---|---|---|
| `billing_service.generate_bill` | `billing` | `Billing` | `member_receivables_control` | `maintenance_income` |
| `billing_service.accrue_interest_for_bill` | `interest` | `Billing` | `member_receivables_control` | `interest_income` |
| `payment_service.record_payment` | `payment` | `Receipt` | `cash` (if Cash) else `bank` | `member_receivables_control` |
| `payment_service.reverse_payment` | `payment_reversal` | `Reversal` | `member_receivables_control` | `cash` (if Cash) else `bank` |
| `credit_service.apply_advance_credit` | `credit_application` | `Journal` | `advance_credit_liability` | `member_receivables_control` |
| `credit_service.reverse_advance_credit` | `credit_reversal` | `Reversal` | `member_receivables_control` | `advance_credit_liability` |

---

## 3. Transaction Boundaries & Safeguards
- **Same-Session Atomicity:** Every GL hook runs inside the originating service's `run_in_transaction` `session`. Simulated GL failure during `generate_bill` or `record_payment` was verified on `rs0` to roll back the bill, payment, receipt, `member_ledger_entries`, and counters completely.
- **Opt-In & Go-Live Protection:** Disabled societies and events dated before `accounting_go_live_date` produce zero GL entries and preserve existing workflows unchanged.
- **Duplicate Prevention:** Guarded by `uniq_je_society_source` (`(society_id, source_module, source_id, voucher_type)`) and `uniq_acc_tx_society_je_line`.
- **Historical & Allocation Semantics Preserved:** `reconciliation_service.allocate_historical_payment` does not emit GL entries, and member-level allocation buckets remain in `payment_allocations`.

---

## 4. Test Results
- **Backend Unit & Security Suite (`backend/tests --ignore=backend/tests/integration`):** **PASS** — **113 passed, 6 warnings in 21.58s**.
- **Isolated Replica-Set Integration Suite (`rs0` / `society_management_test`):** **PASS** — **16 passed, 1 warning in 12.55s** (temporary `mongod` on `127.0.0.1:27018` stopped after testing; `localhost:27017` and production/Atlas untouched).
- **Frontend Isolation (`git status --short frontend`):** **PASS** — clean (zero frontend files modified).

---

## 5. Remaining Limitations
- Vendor invoices, general income/expenses (Phase 4.4B.3), and financial report endpoints (Phase 4.4C) are not yet implemented.
- Advance-credit *creation* from historical Excel imports remains an opening-balance cutover concern (not auto-posted to GL); only admin-approved applications and reversals post operational GL journals.
