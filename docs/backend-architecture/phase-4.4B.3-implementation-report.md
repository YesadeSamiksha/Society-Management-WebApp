# SocietyDesk — Phase 4.4B.3 Implementation Report: Vendor Invoices & Income/Expenses

**Status:** Implemented and Unit-Verified (Stopped before Phase 4.4B.4 integration verification)

---

## 1. Files Created & Modified

### Created
- `backend/app/schemas/treasury.py` — Pydantic v2 schemas for `vendor_invoices` and `income_expenses` (`VendorInvoiceCreateRequest`, `VendorInvoiceResponse`, `IncomeExpenseCreateRequest`, `IncomeExpenseResponse`, `TreasuryActionRequest`).
- `backend/app/services/treasury_service.py` — Tenant-scoped vendor invoice and income/expense workflows with configurable GST/TDS, maker-checker approvals, atomic `post_journal_entry` GL posting, vendor payable settlement, and compensating reversals via `reverse_journal_entry`.
- `backend/tests/test_phase44b3_treasury.py` — Unit, maker-checker, GST/TDS, rollback, and HTTP RBAC tests.

### Modified
- `backend/app/db/indexes.py` — Added society-prefixed indexes for `vendor_invoices` (`uniq_vi_society_vendor_invno`, `uniq_vi_society_idempotency`, `idx_vi_society_status_date`) and `income_expenses` (`uniq_ie_society_idempotency`, `idx_ie_society_type_status_date`, `idx_ie_society_vendor_invoice`).
- `backend/app/api/v1/accounting.py` — Added `/api/v1/accounting/vendor-invoices*` and `/api/v1/accounting/income-expenses*` endpoints.

---

## 2. GL Posting & Configurable GST/TDS Semantics
- **No Hardcoded Statutory Rates:** GST (`input_tax_credit`) and TDS (`tax_payable`) are rejected if `gst_config.enabled` / `tds_config.enabled` is `False` on `society_accounting_configs`, and only computed from explicit invoice amounts or rates when enabled.
- **Vendor Invoice Approval (`source_module="vendor_invoice"`):**
  - `Dr` Expense/Asset COA (`base_amount`) + `Dr` `input_tax_credit` (`gst_amount` if > 0) = `Cr` `vendor_payable` (`net_payable`) + `Cr` `tax_payable` (`tds_amount` if > 0).
- **Direct Income (`source_module="income"`):** `Dr` Bank/Cash = `Cr` Income COA.
- **Direct Expense (`source_module="expense"`):** `Dr` Expense/Asset COA = `Cr` Bank/Cash.
- **Vendor Invoice Payment (`source_module="vendor_payment"`):** `Dr` `vendor_payable` = `Cr` Bank/Cash, atomically updating `paid_amount`, `balance_due`, and `status` (`Partially_Paid` / `Paid`) on `vendor_invoices`.
- **Compensating Reversals:** Uses `reverse_journal_entry` inside `run_in_transaction`; vendor invoice reversal requires `paid_amount == 0`, and vendor payment reversal atomically restores `vendor_invoices.balance_due` and `status`.

---

## 3. Maker-Checker & RBAC
- Enforces `maker_checker.vendor_invoices` and `maker_checker.expenses` (`Pending_Approval`, `approver != created_by`).
- `SOCIETY_ADMIN` & scoped `PLATFORM_ADMIN` can create/approve/reverse; `ACCOUNTANT` & `COMMITTEE_MEMBER` are read-only (`403` on writes); `STAFF` & `RESIDENT` are denied (`403`).

---

## 4. Verification Results
- **Backend Unit & Security Suite (`backend/tests --ignore=backend/tests/integration`):** **PASS** — **117 passed, 6 warnings in 15.55s**.
- **Frontend Isolation (`git status --short frontend`):** **PASS** — clean (zero frontend files modified).
- **Phase 4.4B.4 Integration Verification:** Not yet executed (scheduled next after review).
