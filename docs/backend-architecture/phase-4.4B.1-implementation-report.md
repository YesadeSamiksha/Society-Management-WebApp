# SocietyDesk — Phase 4.4B.1 Implementation Report: Core Journal Engine & Opening Balance Posting

**Status:** Implemented and Verified (Phase 4.4B.2 operational GL hooks have **not** started)

---

## 1. Files Created & Modified

### Created
- `backend/app/schemas/journal.py` — Pydantic v2 schemas for journal lines, drafts, updates, approval/rejection/reversal actions, opening-balance approval, and paginated journal responses.
- `backend/app/services/journal_posting_service.py` — Core `post_journal_entry` engine, draft/submit/approve/reject/post lifecycle, immutable reversal engine (`reverse_journal_entry`), and `approve_and_post_opening_balance`.
- `backend/tests/test_phase44b1_journal_engine.py` — Unit, maker-checker, opening-balance, and HTTP RBAC tests.
- `backend/tests/integration/test_phase44b1_journal_integration.py` — Isolated MongoDB replica-set (`rs0` / `society_management_test`) integration test for transaction rollback (including counter rollback), concurrent postings, reversals, and opening-balance posting.

### Modified
- `backend/app/core/rbac.py` — Added `accounting:approve` and `accounting:reverse` permissions (`PLATFORM_ADMIN` and `SOCIETY_ADMIN` only; `ACCOUNTANT` and `COMMITTEE_MEMBER` remain read-only; `STAFF` and `RESIDENT` denied).
- `backend/app/db/indexes.py` — Added society-prefixed indexes for `journal_entries`, `accounting_transactions`, and `opening_balance_drafts.journal_entry_id`.
- `backend/app/schemas/accounting.py` & `backend/app/services/accounting_foundation_service.py` — Extended `OpeningBalanceDraftResponse` / `_serialize_ob_draft` with `Posted` status, `journal_entry_id`, `approved_by`, and `posted_at`.
- `backend/app/api/v1/accounting.py` — Added `/api/v1/accounting/journals*` and `/api/v1/accounting/opening-balances/drafts/{draft_id}/approve` endpoints.

---

## 2. Journal Schemas & Lifecycle

- **`journal_entries` (Header):** `society_id`, `voucher_no` (assigned only upon `Posted`), `voucher_type` (`Journal|Receipt|Payment|Contra|Billing|Adjustment|Opening|Reversal`), `journal_date`, `financial_year`, `narration`, `source_module`, `source_id`, `idempotency_key`, `status` (`Draft|Pending_Approval|Posted|Reversed|Rejected`), `total_debit` (`Decimal128`), `total_credit` (`Decimal128`), `lines`, `reverses_journal_id`, `reversed_by_journal_id`, `created_by`, `approved_by`, `rejected_by`, `rejection_reason`, `posted_at`, `created_at`, `updated_at`.
- **`accounting_transactions` (Posted Lines):** `society_id`, `journal_entry_id`, `account_id`, `account_code`, `account_name`, `entry_date`, `financial_year`, `debit` (`Decimal128`), `credit` (`Decimal128`), `description`, `party_type`, `party_id`, `reference`, `created_at`.

---

## 3. Posting Architecture, Idempotency & Voucher Numbering

- **`post_journal_entry`:** Executes inside `run_in_transaction` (or the caller's active `AsyncClientSession`). Validates `accounting_enabled=True` & `Ready`, `Open` accounting period covering `journal_date`, `>= 2` lines, strictly positive `debit` OR `credit` per line, exact `total_debit == total_credit > 0` (`Decimal128`), active same-society COA accounts, and blocks `is_protected_control=True` accounts unless `allow_control_accounts=True`.
- **Atomic Counter & Rollback:** Increments `tenant_counter_id(society_id, f"voucher_{voucher_type}_{financial_year}")` inside the same MongoDB transaction; verified in integration tests that mid-transaction failure rolls back the voucher counter, header, and lines together.
- **Idempotency:** Enforced in-session and via unique indexes on `(society_id, idempotency_key)` and `(society_id, source_module, source_id, voucher_type)`.

---

## 4. Maker-Checker & Reversal Safeguards

- **Maker-Checker:** Respects `society_accounting_configs.maker_checker.manual_journals` (`enabled`, `require_distinct_approver`, `approval_threshold_amount` — no hardcoded thresholds). When required, direct `POST /journals/{id}/post` is blocked (`403`), drafts enter `Pending_Approval` via `/submit`, self-approval (`actor == created_by`) is rejected (`403`), and `Rejected` drafts never write `accounting_transactions`.
- **Immutability & Reversals:** `update_journal_draft` rejects any journal whose status is not `Draft`. `reverse_journal_entry` atomically creates a `voucher_type="Reversal"` posted journal with swapped debits/credits (`reverses_journal_id = orig._id`) and marks the original `status="Reversed"` (`reversed_by_journal_id`), preventing duplicate reversals (`409`).

---

## 5. Opening Balance Posting Workflow

- `approve_and_post_opening_balance` verifies:
  1. Draft exists in `society_id` and is `Draft` (returns idempotently if already `Posted`; rejects if another `Posted` opening-balance draft exists for the society).
  2. Society accounting configuration is `Ready` and `draft.go_live_date == accounting_go_live_date`.
  3. Zero unreconciled historical bills (`balance_reconciled=False`) exist for the society.
  4. Posts via `post_journal_entry(..., voucher_type="Opening", source_module="opening_balance", allow_control_accounts=True)` and updates `opening_balance_drafts` (`status="Posted"`, `journal_entry_id`, `approved_by`, `posted_at`) in one atomic transaction.

---

## 6. APIs & RBAC

| Method & Path | Permission | Role Access |
|---|---|---|
| `GET /accounting/journals`, `GET /accounting/journals/{id}` | `accounting:read` | `PLATFORM_ADMIN` (scoped), `SOCIETY_ADMIN`, `ACCOUNTANT`, `COMMITTEE_MEMBER` |
| `POST /accounting/journals`, `PATCH /accounting/journals/{id}`, `POST /accounting/journals/{id}/submit`, `POST /accounting/journals/{id}/post` | `accounting:write` | `PLATFORM_ADMIN` (scoped), `SOCIETY_ADMIN` |
| `POST /accounting/journals/{id}/approve`, `POST /accounting/journals/{id}/reject`, `POST /accounting/opening-balances/drafts/{id}/approve` | `accounting:approve` | `PLATFORM_ADMIN` (scoped), `SOCIETY_ADMIN` |
| `POST /accounting/journals/{id}/reverse` | `accounting:reverse` | `PLATFORM_ADMIN` (scoped), `SOCIETY_ADMIN` |

`STAFF`, `RESIDENT`, and unscoped `PLATFORM_ADMIN` (`society_id=None`) receive `403`.

---

## 7. Indexes Added (`backend/app/db/indexes.py`)
- `journal_entries`: `uniq_je_society_fy_voucher` (`(society_id, financial_year, voucher_no)` partial on string), `uniq_je_society_idempotency` (`(society_id, idempotency_key)` partial on string), `uniq_je_society_source` (`(society_id, source_module, source_id, voucher_type)` partial on `objectId`), `idx_je_society_status_date`.
- `accounting_transactions`: `idx_acc_tx_society_je`, `idx_acc_tx_society_acc_date`, `idx_acc_tx_society_fy_acc`.
- `opening_balance_drafts`: `idx_ob_draft_society_je`.

---

## 8. Test Results & Verification
- **Backend Unit & Security Suite (`backend/tests --ignore=backend/tests/integration`):** **PASS** — **111 passed, 6 warnings in 20.74s**.
- **Isolated Replica-Set Integration Suite (`rs0` / `society_management_test`):** **PASS** — **13 passed, 1 warning in 5.15s** (temporary `mongod` on `127.0.0.1:27018` stopped after testing; `localhost:27017` and production/Atlas untouched).
- **Frontend & Existing Financial Services:** `git status --short frontend` and `git diff --stat` on `billing_service.py`, `payment_service.py`, `credit_service.py`, and `ledger_service.py` are clean.

---

## 9. Remaining Limitations
- Operational GL posting hooks (Phase 4.4B.2), vendor invoices & income/expenses (Phase 4.4B.3), and financial report endpoints (Phase 4.4C) are not yet implemented.
