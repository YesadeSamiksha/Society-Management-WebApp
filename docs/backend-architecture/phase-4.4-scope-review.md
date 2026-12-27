# SocietyDesk — Phase 4.4: Double-Entry Accounting & Financial Reports Scope and Architecture Review

**Status:** Planning & Architecture Review (Documentation Only — No code, schema, index, or database changes made)

---

## 1. Existing Accounting & Financial Functionality Inventory

### Implemented in Backend (`backend/app/`)
- **Billing & Interest Subledger (`billing_service.py`, `interest_engine.py`, `maintenance_config_service.py`):**
  - Society-scoped bill generation (`bills`), daily simple interest accrual (`interest_ledger`), and configurable maintenance charge heads (`maintenance_configs`).
  - Canonical bill fields preserved: `previous_outstanding_principal`, `current_charges`, `accumulated_interest`, `approved_credit_applied`, `remaining_advance_credit`, `paid_principal`, `paid_interest`, `paid_current_charges`, `balance_due` (`Decimal128`).
- **Payments, Allocations & Receipts (`payment_service.py`, `reconciliation_service.py`):**
  - Atomic payment recording (`payments`, `payment_allocations`, `receipts`) with `idempotency_key` protection and immutable payment reversals.
  - Manual historical payment allocation (`UNALLOCATED_HISTORICAL` -> `ALLOCATED`) and duplicate review (`reconciliation_operations`).
- **Advance Credits (`credit_service.py`):**
  - Admin-approved credit application and immutable credit reversal (`credit_transactions`).
- **Unified Member Receivables Subledger (`ledger_service.py`):**
  - Append-only `member_ledger_entries` written inside the same MongoDB transaction (`run_in_transaction`) for `bill`, `interest`, `payment`, `payment_reversal`, `credit_application`, and `credit_reversal`.
  - APIs: `GET /api/v1/finance/ledger` and `GET /api/v1/finance/dues`.
- **Vendors (`society_structure_service.py`):**
  - Tenant-scoped `vendors` master collection (Phase 4.3A); vendor invoices/bills and vendor payments are **not** yet implemented.

### Not Yet Implemented in Backend
- **Double-Entry General Ledger:** No `chart_of_accounts`, `journal_entries`, `accounting_transactions`, `accounting_periods`, or `voucher` services, schemas, or APIs exist in `backend/app/`.
- **Treasury & Expenses:** No `income_expenses`, `vendor_invoices`, `bank_accounts`, `bank_reconciliations`, or `budgets` backend modules exist yet.
- **Financial Reports:** No `trial-balance`, `balance-sheet`, `income-expenditure`, `receipts-payments`, `cash-book`, `bank-book`, `cash-flow`, `expense-register`, or `vendor-outstanding` endpoints exist yet.

### Implemented in Frontend (`frontend/src/pages/` — Mock Data)
- **Accounting (`AccountingPages.tsx`):** `AccountingDashboardPage`, `ChartOfAccountsPage`, `JournalEntriesPage`, `IncomeManagementPage`, `ExpenseManagementPage`, `GeneralLedgerPage`, `CashBankPage`, `BankReconciliationPage`, `BudgetsPage`.
- **Reports (`ReportsPages.tsx`):** `ReportsDashboardPage`, `TrialBalancePage`, `BalanceSheetPage`, `IncomeExpenditurePage`, `ReceiptsPaymentsPage`, `CashBookPage`, `BankBookPage`, `CollectionReportsPage`, `ExpenseReportsPage`, `OutstandingReportsPage`, `MemberLedgerReportsPage`, `AuditReportsPage`, `CustomReportsPage`.

---

## 2. Proposed Double-Entry Accounting Architecture

### Core Accounting Invariants
1. **Strict Balancing:** Every posted `journal_entries` document must have `len(lines) >= 2`, every line has non-negative `debit` / `credit` (`Decimal128`, never both > 0 on the same line), and `sum(debit) == sum(credit) > 0`.
2. **Immutability:** Once a `journal_entries` record reaches `status="Posted"`, neither the header nor its `accounting_transactions` lines may be edited or deleted. Corrections occur exclusively through a separate reversing or adjusting journal entry (`reverses_journal_id` / `status="Reversed"`).
3. **Decimal128 Persistence:** All persisted monetary amounts (`debit`, `credit`, `total_amount`, `opening_balance`, `annual_budget`) use BSON `Decimal128` via `to_decimal128` / `round_currency`.
4. **Atomic Posting:** Header (`journal_entries`), lines (`accounting_transactions`), voucher counter increment, and audit log write (`audit_logs`) execute inside one `run_in_transaction` MongoDB session.

### Separation of Financial Truth (Subledgers vs. General Ledger)
| Layer | Authoritative Purpose | Source of Truth For |
|---|---|---|
| **`bills`, `payments`, `payment_allocations`, `credit_transactions`** | Operational billing, collections, and advance-credit state | Per-bill `balance_due`, component buckets (`paid_principal`, `paid_interest`, `paid_current_charges`), receipts |
| **`member_ledger_entries`** | Member-receivable subledger (flat-level chronological Dr/Cr) | Member Ledger Statement (`GET /api/v1/finance/ledger`), flat running receivable balance |
| **`chart_of_accounts`, `journal_entries`, `accounting_transactions`** | Society-wide Double-Entry General Ledger | Trial Balance, General Ledger, Income & Expenditure, Balance Sheet, Cash/Bank Books, Cash Flow |
| **`income_expenses`, `vendor_invoices`, `bank_reconciliations`** | Operational expense/vendor/BRS subledgers | Vendor Outstanding, Expense Register, Bank Reconciliation matching |

**Rule against duplicate truth:** Subledgers own flat/vendor/bank-statement granularity; the General Ledger owns account-level financial statements. Operational events post **summary/control-account** journal entries atomically inside the originating service transaction (or via an explicit posting policy), without duplicating flat-level allocation logic inside `accounting_transactions`.

---

## 3. Collection & Schema Design (Tenant-Scoped)

All collections below are strictly scoped by `society_id` (`ObjectId`, server-derived from `AuthContext`).

### 3.1 `chart_of_accounts`
- **Fields:** `_id`, `society_id`, `code`, `name`, `account_group` (`"Asset" | "Liability" | "Equity_Reserve" | "Income" | "Expense"`), `sub_group`, `normal_balance` (`"Debit" | "Credit"`), `parent_account_id` (optional), `is_system_control` (`bool`, e.g., Member Receivables Control, Advance Credit Liability Control, Bank/Cash Control), `is_active` (`bool`), `created_at`, `updated_at`.
- **Indexes:** `unique(society_id, code)`, `idx(society_id, account_group, is_active)`.

### 3.2 `accounting_periods`
- **Fields:** `_id`, `society_id`, `financial_year` (e.g., `"2026-2027"`), `period_start`, `period_end`, `status` (`"Open" | "Soft_Closed" | "Closed"`), `closed_by`, `closed_at`, `opening_balance_journal_id` (optional).
- **Indexes:** `unique(society_id, financial_year)`.
- **Purpose:** Prevents posting/reversing into closed financial years without explicit administrative reopening/adjustment rules.

### 3.3 `account_opening_balances` (or Opening Balance Journal)
- **Design:** Represented as an explicit `voucher_type="Opening"` journal entry in `journal_entries` + `accounting_transactions` for the start of a society's accounting go-live date (`total_debit == total_credit`), ensuring Trial Balance and Balance Sheet balance from day one without mutable shadow balances on `chart_of_accounts`.

### 3.4 `journal_entries` (Voucher Header)
- **Fields:** `_id`, `society_id`, `voucher_no`, `voucher_type` (`"Journal" | "Receipt" | "Payment" | "Contra" | "Billing" | "Adjustment" | "Opening" | "Reversal"`), `voucher_date`, `financial_year`, `narration`, `source_module` (`"manual" | "billing" | "interest" | "payment" | "credit" | "expense" | "vendor_invoice" | "opening"`), `source_id` (`ObjectId` or `None`), `status` (`"Draft" | "Posted" | "Reversed"`), `reverses_journal_id` (optional), `total_amount` (`Decimal128`), `idempotency_key`, `created_by`, `approved_by` (optional), `posted_at`, `created_at`.
- **Indexes:**
  - `unique(society_id, voucher_no)`
  - `unique(society_id, idempotency_key)` (partial on string)
  - `unique(society_id, source_module, source_id, voucher_type)` (partial when `source_id` exists — prevents double-posting of operational events)
  - `idx(society_id, financial_year, voucher_date, status)`

### 3.5 `accounting_transactions` (Journal Entry Lines)
- **Fields:** `_id`, `society_id`, `journal_entry_id`, `account_id` (`chart_of_accounts._id`), `entry_date`, `financial_year`, `debit` (`Decimal128`), `credit` (`Decimal128`), `narration`, `party_type` (optional: `"flat" | "vendor" | "bank"`), `party_id` (optional `ObjectId`), `created_at`.
- **Indexes:**
  - `idx(society_id, account_id, entry_date)`
  - `idx(society_id, journal_entry_id)`
  - `idx(society_id, financial_year, account_id)`

### 3.6 `society_accounting_mappings`
- **Fields:** `_id`, `society_id`, `event_key` (e.g., `maintenance_receivable`, `maintenance_income`, `interest_income`, `advance_credit_liability`, `vendor_payable`, `default_bank`), `coa_account_id`, `updated_by`, `updated_at`.
- **Indexes:** `unique(society_id, event_key)`.
- **Purpose:** Eliminates hardcoded account IDs across societies; missing mappings fail validation cleanly (`400`/`422`) instead of guessing.

### 3.7 `vendor_invoices` & `income_expenses`
- **`vendor_invoices`:** `_id`, `society_id`, `vendor_id`, `invoice_no`, `invoice_date`, `due_date`, `expense_account_id`, `tax_amount` (`Decimal128`), `total_amount` (`Decimal128`), `paid_amount` (`Decimal128`), `balance_due` (`Decimal128`), `status` (`"Draft" | "Approved" | "Partially_Paid" | "Paid" | "Voided"`), `journal_entry_id`, `idempotency_key`, `created_at`. Index: `unique(society_id, vendor_id, invoice_no)`.
- **`income_expenses`:** `_id`, `society_id`, `entry_type` (`"Income" | "Expense"`), `entry_date`, `coa_account_id`, `bank_account_id`, `vendor_id` (optional), `vendor_invoice_id` (optional), `mode`, `reference_no`, `amount` (`Decimal128`), `status` (`"Cleared" | "Pending" | "Reversed"`), `journal_entry_id`, `idempotency_key`, `created_at`.

### 3.8 `bank_accounts`, `bank_reconciliations`, `budgets`
- Aligned with `docs/backend-architecture/mongodb-schema.md` Sections 3.4–3.5 (`bank_accounts` linked to `coa_account_id`, `bank_reconciliations` matching statement lines to `journal_entry_id`, `budgets` unique on `(society_id, financial_year, coa_account_id)`).

---

## 4. Debit/Credit Mapping for Financial Events

All account references below resolve via the society's `society_accounting_mappings` / `maintenance_configs` / `bank_accounts.coa_account_id` — **never hardcoded IDs**.

| Financial Event | Debit Account (Role) | Credit Account (Role) | Source Record | Posting Timing |
|---|---|---|---|---|
| **Maintenance Bill Generation** | Member Maintenance Receivables (Asset) | Maintenance Income / Charge-Head Income Accounts (+ Tax Payable if GST configured) | `bills` (`current_charges`) | Atomic inside `generate_bill` |
| **Interest Accrual** | Member Maintenance Receivables (Asset) | Interest on Late Dues Income (Income) | `interest_ledger` | Atomic inside `accrue_interest_for_bill` |
| **Payment Receipt & Allocation** | Cash / Bank Account (`bank_accounts.coa_account_id`) | Member Maintenance Receivables (Asset) *(or Advance Credit Liability for overpayment if enabled)* | `payments` | Atomic inside `record_payment` |
| **Advance Credit Receipt** | Cash / Bank Account (Asset) | Member Advance Credit Liability (Liability) | `payments` / `credit_transactions` | Atomic on receipt |
| **Advance Credit Application** | Member Advance Credit Liability (Liability) | Member Maintenance Receivables (Asset) | `credit_transactions` (`application`) | Atomic inside `apply_advance_credit` |
| **Vendor Invoice (Approval)** | Expense / Asset Account(s) (+ Input Tax if applicable) | Vendor / Accounts Payable (Liability) | `vendor_invoices` | Atomic on invoice approval/posting |
| **Vendor Payment** | Vendor / Accounts Payable (Liability) | Cash / Bank Account (Asset) | `income_expenses` (`Expense`) | Atomic on payment recording |
| **Direct Expense / Direct Income** | Expense Account / Cash-Bank Account | Cash-Bank Account / Miscellaneous Income Account | `income_expenses` | Atomic on posting |
| **Bank Transfer (Contra)** | Destination Bank/Cash Account (Asset) | Source Bank/Cash Account (Asset) | `journal_entries` (`Contra`) | Atomic on posting |
| **Payment Reversal** | Member Maintenance Receivables (Asset) | Cash / Bank Account (Asset) | `payments` (reversal) | Atomic inside `reverse_payment` |
| **Credit Reversal** | Member Maintenance Receivables (Asset) | Member Advance Credit Liability (Liability) | `credit_transactions` (`reversal`) | Atomic inside `reverse_advance_credit` |
| **Opening Balance** | Opening Assets (Debits) | Opening Liabilities / Reserves (Credits) | `journal_entries` (`Opening`) | Admin-approved go-live posting |
| **Journal Adjustment** | User-selected Debit Account(s) | User-selected Credit Account(s) | `journal_entries` (`Journal`/`Adjustment`) | Atomic on posting/approval |

*Note on Payment Allocation:* Bucket allocations (`paid_principal`, `paid_interest`, `paid_current_charges`) remain in `payment_allocations` unless a society configures separate receivable sub-accounts for Principal vs. Interest; by default, a single Member Receivables control account avoids splitting cash receipts into artificial GL lines while `payment_allocations` + `bills` track bucket breakdown.

---

## 5. Voucher & Posting Lifecycle

1. **Voucher Numbering:** Society-scoped atomic counter via `tenant_counter_id(society_id, f"voucher_{voucher_type}_{financial_year}")`, formatted using society-configured prefix + FY + sequence (e.g., `JV-2627-0001`).
2. **Lifecycle States:**
   - `Draft`: Editable/validatable; zero impact on `accounting_transactions` or financial reports.
   - `Posted`: Validated (`Dr == Cr`, `>= 2` lines, active COA accounts, open `accounting_periods`, valid `Idempotency-Key`), written atomically to `journal_entries` + `accounting_transactions`. Immutable thereafter.
   - `Reversed`: Original `journal_entries.status` updated to `"Reversed"` only atomically alongside creation of a new compensating `Posted` voucher (`reverses_journal_id = original._id`) with swapped debits and credits.

---

## 6. Configurable Accounting Policies (Per Society)

No universal defaults may be hardcoded across societies:
- **Fiscal Year:** `societies.financial_year_start` (e.g., `04-01` vs. `01-01`).
- **Chart of Accounts:** Optional seeded template on society onboarding, fully customizable per society.
- **Voucher Numbering:** Prefix/reset cadence (`yearly` vs. `monthly`) per voucher type.
- **Period Closure:** `accounting_periods` lock/reopen rules and whether `Soft_Closed` permits `SOCIETY_ADMIN` adjustments.
- **Opening Balances:** Explicit go-live cutover date and opening-balance approval workflow.
- **Approval Requirements:** Whether manual journals, vendor invoices, or high-value expenses require `Draft -> Approved -> Posted` maker-checker flow.
- **Tax Treatment (GST/TDS):** Tax applicability, registration status, and tax payable/input credit COA mappings.

---

## 7. Financial Report Calculation Design

| Report | Primary Data Source | Calculation & Rules |
|---|---|---|
| **Trial Balance** | `accounting_transactions` (`status="Posted"`) + `chart_of_accounts` | Opening balance (entries `< from_date`), period Debits & Credits (`from_date..to_date`), closing Dr/Cr per account; asserts `Total Dr == Total Cr`. |
| **General Ledger** | `accounting_transactions` (`status="Posted"`) | Account-filtered chronological lines with opening balance, running balance (respecting `normal_balance`), and closing balance. |
| **Income & Expenditure Statement** | `accounting_transactions` for `Income` & `Expense` groups | Period `Income (Cr - Dr)` minus `Expense (Dr - Cr)` = Net Surplus / Deficit for `from_date..to_date`. |
| **Balance Sheet** | `accounting_transactions` (cumulative `<= as_of_date`) for `Asset`, `Liability`, `Equity_Reserve` + cumulative Surplus/Deficit | `Total Assets == Total Liabilities + Reserves + Cumulative Surplus/Deficit`. |
| **Cash Flow / Receipts & Payments** | `accounting_transactions` where `journal_entry_id` touches Cash/Bank COA accounts | Direct-method inflow/outflow classification by counterparty account group (`Operating` / `Investing` / `Financing`). |
| **Cash Book / Bank Book** | `accounting_transactions` filtered to Cash COA / specific `bank_accounts.coa_account_id` | Chronological receipts/payments with opening and closing cash/bank balance. |
| **Bank Reconciliation (BRS)** | `bank_reconciliations` + Bank Book (`accounting_transactions`) | Book balance + unpresented cheques - uncredited deposits = Bank statement balance. |
| **Outstanding Maintenance Report** | Operational subledger (`bills` via `GET /api/v1/finance/dues`) | Authoritative bill-level `balance_due`; excludes unreconciled historical bills (`balance_due=None`) with count flagged. |
| **Collection Register** | Operational subledger (`payments` + `payment_allocations` + `receipts`) | Verified receipts by date, mode, flat, and allocation bucket (excluding voided/reversed net or showing reversals explicitly). |
| **Expense Register** | `income_expenses` (`entry_type="Expense"`) + `vendor_invoices` | Chronological/category-wise expenses linked to `journal_entry_id` and vendor. |
| **Vendor Outstanding Report** | `vendor_invoices` (`status` in `Approved`, `Partially_Paid`) | `total_amount - paid_amount` per vendor with aging buckets. |
| **Member Ledger Statement** | `member_ledger_entries` (`GET /api/v1/finance/ledger`) | Flat-level chronological receivable statement (already implemented in Phase 4.3C). |

---

## 8. RBAC & Tenant-Isolation Design

- **Tenant Scoping:** Every accounting query/mutation uses `auth.society_id` (`AuthContext`), never client-supplied `society_id`. Missing `society_id` fails closed (`403`).
- **Permissions (`backend/app/core/rbac.py`):**
  - `accounting:read`, `accounting:write`, `accounting:post`, `accounting:approve`, `accounting:reverse`, `periods:manage`, `reports:read`, `reports:export`.
  - **`SOCIETY_ADMIN`:** Full accounting, period management, approvals, reversals, and report access within their society.
  - **`ACCOUNTANT`:** Create/post/reconcile accounting entries and view/export financial reports; period closing and high-value approval/reversal gated by society policy if maker-checker is enabled.
  - **`COMMITTEE_MEMBER`:** Read-only access (`accounting:read`, `reports:read`).
  - **`STAFF`:** Denied by default (`403`).
  - **`RESIDENT`:** Denied on all GL, treasury, vendor, and society-wide financial reports (`403`); retains read-only access only to their own assigned flats' bills, receipts, and `member_ledger_entries`.
  - **`PLATFORM_ADMIN`:** Platform governance only; cannot mutate society accounting books without explicit scoped context.

---

## 9. Migration Strategy & Coexistence with Historical Data

1. **No Automatic Historical Backfill:** Existing historical `bills`, `payments`, `reconciliation_operations`, and `credit_transactions` must **not** be automatically converted into `journal_entries`.
2. **Double-Posting Risk:** If historical reconciled or unreconciled records were auto-posted *after* a society enters its audited Opening Balance journal, assets/income would be double-counted.
3. **Safe Cutover Strategy:**
   - **Step 1:** Complete historical payment reconciliation (Phase 4.7) and verify `society_id` backfill (`m001`).
   - **Step 2:** Society configures `chart_of_accounts`, `society_accounting_mappings`, and `accounting_periods` with an explicit **Accounting Go-Live Date**.
   - **Step 3:** Admin posts a single balanced `Opening` journal entry (`journal_entries`) representing audited opening Assets, Member Receivables control total, Advance Credit Liability control total, Bank balances, and Reserves as of Go-Live Date.
   - **Step 4:** Operational events dated **on or after** Go-Live Date (and with `society_accounting_mappings` configured) atomically emit `journal_entries` + `accounting_transactions`, guarded by `unique(society_id, source_module, source_id, voucher_type)`.
   - **Opt-In / Graceful Coexistence:** During transition (before a society activates `society_accounting_mappings`), existing billing/payment/credit workflows continue to operate cleanly without breaking existing tests or unconfigured societies, or require explicit opt-in flag (`accounting_enabled`) per society.

---

## 10. Risks & Unresolved Business-Policy Decisions

### Key Risks
- **GL vs. Subledger Drift:** If manual journals post directly to Member Receivables Control or Bank Control accounts without subledger links, Trial Balance receivables may diverge from `GET /api/v1/finance/dues`. Mitigation: mark control accounts `is_system_control=True` and restrict direct manual postings (or flag control-account variance in reconciliation reports).
- **Pre-Existing Historical Unreconciled Bills:** Societies with `unreconciled_historical` bills (`balance_due=None`) cannot compute an exact Member Receivables opening balance until historical reconciliation is completed.

### Unresolved Business-Policy Decisions (Require Confirmation Before Implementation)
1. **Accounting Basis:** Accrual basis (bill generation recognizes income) vs. Cash/Modified-Accrual basis for specific heads (e.g., interest income recognized on accrual vs. receipt)?
2. **Maker-Checker Approval:** Which operations (`manual journal`, `vendor invoice`, `expense > threshold`, `period close`, `journal reversal`) require two-person approval?
3. **Control Account Direct Posting:** Should manual journal entries be blocked from posting directly to Member Receivables / Advance Credit control accounts?
4. **GST & TDS Rules:** Whether GST applies to maintenance/non-occupancy/parking above statutory thresholds and whether TDS applies to vendor invoices.
5. **Accounting Go-Live Coupling:** Should GL posting be opt-in per society (`accounting_enabled` + configured `society_accounting_mappings`) so existing societies without COA configured are not disrupted?

---

## 11. Recommended Implementation Milestones

- **Phase 4.4A — Accounting Foundation & Chart of Accounts:** `chart_of_accounts`, `accounting_periods`, `society_accounting_mappings`, `bank_accounts`, Opening Balance journal, and COA/Period/Bank APIs + RBAC + unit tests.
- **Phase 4.4B — Journal Entries, Vouchers & Operational GL Integration:** `journal_entries`, `accounting_transactions`, `income_expenses`, `vendor_invoices`, atomic GL posting hooks in `billing_service`, `payment_service`, `credit_service`, reversal workflows, and idempotency/rollback tests.
- **Phase 4.4C — Bank Reconciliation, Budgets & Financial Reports:** `bank_reconciliations`, `budgets`, and `/api/v1/reports/*` (`trial-balance`, `general-ledger`, `income-expenditure`, `balance-sheet`, `cash-flow`, `cash-book`, `bank-book`, `collection`, `expense`, `vendor-outstanding`) + `.xlsx`/`.csv` exports.
- **Phase 4.4D — Isolated Replica-Set Integration & Reconciliation Verification:** End-to-end MongoDB transaction tests verifying `Total Dr == Total Cr`, GL-to-subledger reconciliation, period-close enforcement, and multi-society isolation.
