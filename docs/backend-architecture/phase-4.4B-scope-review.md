# SocietyDesk — Phase 4.4B: Journal Posting Engine & Operational GL Integration Scope Review

**Status:** Planning & Scope Review Only (No code, schema, index, or database changes made)

---

## 1. Purpose & Architectural Guardrails

Phase 4.4B introduces the **Double-Entry Journal Posting Engine** (`journal_entries`, `accounting_transactions`, `income_expenses`, `vendor_invoices`) and connects operational financial events to the General Ledger established in Phase 4.4A (`chart_of_accounts`, `accounting_periods`, `society_accounting_configs`, `society_accounting_mappings`, `bank_accounts`, `opening_balance_drafts`).

All Phase 4.4B work must strictly enforce these 8 architectural decisions:
1. **Balanced Journals:** Every posted journal must satisfy `len(lines) >= 2`, non-negative `debit` / `credit` (`Decimal128`, never both > 0 on one line), and `sum(debit) == sum(credit) > 0`.
2. **Atomic Posting:** Journal header (`journal_entries`), lines (`accounting_transactions`), voucher sequence (`counters`), subledger/originating write, and `audit_logs` must execute inside the same `run_in_transaction` MongoDB session and roll back together on any failure.
3. **Idempotency:** Repeated or retried submissions of the same financial event or API request must never produce duplicate journals.
4. **Immutable Posted Journals:** Once `status == "Posted"`, headers and lines cannot be edited or deleted; corrections occur exclusively via compensating reversal/adjustment journals (`status="Reversed"` + new `Posted` reversal voucher).
5. **Control-Account Protection:** Ordinary manual journals must be blocked from posting directly to protected control accounts (`is_protected_control=True`, e.g., `member_receivables_control`, `advance_credit_liability`, `cash`, `bank`, `tax_payable`, `input_tax_credit`) so GL control totals remain reconciled with operational subledgers (`bills`, `member_ledger_entries`, `credit_transactions`, `bank_accounts`).
6. **Maker-Checker Enforcement:** Configurable per society and operation type (`manual_journals`, `vendor_invoices`, `expenses`, `period_closing`, `reversals`); when enabled, `approver != creator` is strictly enforced.
7. **Accounting Opt-In:** Societies with `accounting_enabled=False` must continue all existing billing, payment, credit, reconciliation, and member-ledger workflows unchanged.
8. **Go-Live Protection:** Events dated strictly before `accounting_go_live_date` (or historical imports) must **never** be automatically posted to the General Ledger.

---

## 2. Posting Engine Architecture

### Core Posting Service (`journal_posting_service.py`)
Centralize all GL writes through one internal posting primitive (`post_journal_entry(db, *, society_id, voucher_type, voucher_date, narration, lines, source_module, source_id, idempotency_key, actor, session=None, allow_control_accounts=False)`):
- **Period Gate:** Resolves `accounting_periods` covering `voucher_date` for `society_id`. Rejects posting if no `Open` period exists (`Soft_Closed` / `Closed` handling follows society policy).
- **Account Validation:** Verifies every `coa_account_id` exists in `chart_of_accounts` for `society_id`, is `is_active=True`, and—unless `allow_control_accounts=True` (reserved for automated operational subledger hooks or separately permissioned admin adjustments)—is **not** `is_protected_control=True`.
- **Balance & Decimal128 Validation:** Rounds via `round_currency`, persists via `to_decimal128`, asserts `sum(debit) == sum(credit) > 0`.
- **Voucher Numbering:** Allocates sequence atomically via `tenant_counter_id(society_id, f"voucher_{voucher_type}_{financial_year}")` inside `session`.
- **Idempotency:**
  - Manual/API journals: `unique(society_id, idempotency_key)`.
  - Operational subledger hooks: `unique(society_id, source_module, source_id, voucher_type)` (partial index when `source_id` exists).

---

## 3. Operational Event-to-GL Transaction Mappings & Opt-In Gate

### Pre-Posting Gate (`should_post_operational_gl(db, society_id, event_date, session=None)`)
1. Load `society_accounting_configs` for `society_id`.
2. If no config or `accounting_enabled is False`: **no-op** (return `None`; existing workflow proceeds unchanged).
3. If `accounting_enabled is True`:
   - If `accounting_configuration_status != "Ready"`: **fail closed** (raise `ValueError` / `400`, rolling back the transaction so an enabled-but-unconfigured society cannot silently drift out of sync with GL).
   - If `event_date < accounting_go_live_date` (or `entry_type == "historical_import"`): **no-op** (go-live protection; historical events are covered by the audited Opening Balance journal).

### Event Mapping Table (All Accounts Resolved via `society_accounting_mappings` / `bank_accounts`)
| Operational Service & Event | Debit Account | Credit Account | `source_module` / `source_id` | `allow_control_accounts` |
|---|---|---|---|---|
| `billing_service.generate_bill` (`current_charges > 0`) | `member_receivables_control` | `maintenance_income` *(or charge-head COA if mapped)* | `"billing"` / `bill._id` | `True` |
| `billing_service.accrue_interest_for_bill` (`interest > 0`) | `member_receivables_control` | `interest_income` | `"interest"` / `interest_ledger._id` | `True` |
| `payment_service.record_payment` | `bank` *(or `cash` for Cash mode)* | `member_receivables_control` | `"payment"` / `payment._id` | `True` |
| `payment_service.reverse_payment` | `member_receivables_control` | `bank` *(or `cash`)* | `"payment_reversal"` / `reversal_payment._id` | `True` |
| `credit_service.apply_advance_credit` | `advance_credit_liability` | `member_receivables_control` | `"credit_application"` / `credit_tx._id` | `True` |
| `credit_service.reverse_advance_credit` | `member_receivables_control` | `advance_credit_liability` | `"credit_reversal"` / `reversal_tx._id` | `True` |
| `vendor_invoices` (Approval/Posting) | Expense COA (`expense_general` / line COA) | `vendor_payable` | `"vendor_invoice"` / `invoice._id` | `True` |
| `income_expenses` (Expense / Vendor Payment) | `vendor_payable` or Expense COA | `bank` / `cash` | `"expense"` / `entry._id` | `True` |
| `income_expenses` (Direct Income) | `bank` / `cash` | Income COA | `"income"` / `entry._id` | `True` |

*Historical Reconciliation (`reconciliation_service.allocate_historical_payment`):* Does **not** emit GL entries (historical payments pre-date go-live and are already reflected in Opening Balances).

---

## 4. Failure Handling & Transaction Rollback

- **Same-Session Atomicity:** Operational hooks pass the active `session` into `post_journal_entry(..., session=session)`. Any failure in period validation, mapping lookup, or `accounting_transactions.insert_one` aborts the entire MongoDB transaction—no orphan bill, payment, credit, or ledger row is committed.
- **Transient Transaction Retries:** `run_in_transaction` retries `TransientTransactionError` / `UnknownTransactionCommitResult`; idempotency checks + unique indexes ensure retried transactions never double-post.
- **Missing Mapping / Closed Period:** Returns controlled HTTP `400` / `409` without exposing internal stack traces or raw database details.

---

## 5. Approval Lifecycle (Maker-Checker)

Driven by `society_accounting_configs.maker_checker` per operation (`manual_journals`, `vendor_invoices`, `expenses`, `reversals`):
- **Maker-Checker Disabled (or `amount < approval_threshold_amount` when threshold is configured):**
  - Authorized `SOCIETY_ADMIN` / `ACCOUNTANT` (per RBAC) may post directly (`Draft -> Posted`).
- **Maker-Checker Enabled (and `amount >= approval_threshold_amount` if threshold is set):**
  - Creation produces `status="Pending_Approval"` (`created_by = auth.username`, zero `accounting_transactions` written).
  - Approval endpoint (`POST .../approve`) checks `auth.username != doc["created_by"]` (`require_distinct_approver=True` → `403` on self-approval) and transitions `Pending_Approval -> Posted` atomically with `accounting_transactions` creation.
  - Rejection endpoint (`POST .../reject`) records `rejected_by`, `rejection_reason`, and `audit_logs` without posting to GL.

---

## 6. Reconciliation & Control-Account Safeguards

1. **Subledger-to-GL Control Consistency:**
   - `member_receivables_control` balance in `accounting_transactions` (plus Opening Balance) tracks post-go-live `member_ledger_entries` net debits/credits and `bills.balance_due` (excluding pre-go-live unreconciled historical bills).
   - `advance_credit_liability` tracks post-go-live `credit_transactions` and `bills.remaining_advance_credit`.
2. **Protected Control Account Guard:**
   - `POST /accounting/journal-entries` rejects lines targeting `is_protected_control=True` accounts (`403` / `400`), preventing manual drift between GL and subledgers.
   - Any future exceptional control-account adjustment will require a dedicated permission (`accounting:control_adjust`) and mandatory `supporting_reference` + maker-checker approval.
3. **Opening Balance Cutover:**
   - Posting an approved `opening_balance_drafts` record (`Draft -> Posted`) creates the single `voucher_type="Opening"` journal entry for `accounting_go_live_date`, transitioning the draft to `Posted` atomically so it cannot be posted twice.

---

## 7. Recommended Phase 4.4B Implementation Sequence

1. **4.4B.1 — Core Journal Engine & Opening Balance Posting:** `journal_entries`, `accounting_transactions`, `post_journal_entry`, `reverse_journal_entry`, maker-checker `Pending_Approval -> Posted`, protected control-account guard, and Opening Balance draft posting.
2. **4.4B.2 — Operational GL Hooks:** Wire `should_post_operational_gl` + `post_journal_entry` into `billing_service`, `payment_service`, and `credit_service` with full rollback, idempotency, go-live-date, and opt-in-disabled regression tests.
3. **4.4B.3 — Vendor Invoices & Income/Expenses:** Implement `vendor_invoices` and `income_expenses` CRUD + maker-checker approval + GL posting.
4. **4.4B.4 — Isolated Replica-Set Integration:** Verify `Total Dr == Total Cr`, rollback on GL failure, self-approval rejection, and two-society isolation on `rs0` (`society_management_test`).
