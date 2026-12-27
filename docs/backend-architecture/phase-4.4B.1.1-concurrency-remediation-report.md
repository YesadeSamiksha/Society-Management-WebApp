# SocietyDesk — Phase 4.4B.1.1: Journal Concurrency & Exactly-Once Posting Remediation Report

**Status:** Remediated and Verified (Phase 4.4B.2 has **not** started)

---

## 1. Root Cause
In Phase 4.4B.1:
- `approve_and_post_journal` and `post_eligible_journal` read `journal_entries` **outside** a MongoDB transaction and then invoked `post_journal_entry(..., existing_draft_id=oid)`.
- Inside `post_journal_entry`, `idem_q["_id"] = {"$ne": existing_draft_id}` skipped the draft's own `idempotency_key`, `source_id` was `None` for manual journals, and `db.journal_entries.update_one` filtered only on `_id` without checking `status` inside the transaction.
- Consequently, two concurrent approval or direct-posting requests could both pass the outer status check and, upon `WriteConflict` retry, allocate two voucher numbers and insert duplicate `accounting_transactions` lines for the same `journal_entry_id`.

---

## 2. Concurrency-Safe Design & State-Transition Guarantees

1. **In-Transaction Authoritative Reads & Conditional State Transitions (`backend/app/services/journal_posting_service.py`):**
   - Wrapped `approve_and_post_journal` and `post_eligible_journal` in `run_in_transaction(db.client, _tx)`, re-reading `journal_entries` inside `session=s` and returning existing `Posted` lines idempotently if already posted.
   - Inside `post_journal_entry(existing_draft_id=...)`, re-verified `current_draft` status inside `session=s` and guarded the transition with a conditional update (`{"_id": je_oid, "status": current_draft["status"]}`, checking `modified_count == 1`).
   - Added deterministic `DuplicateResourceError` recovery outside `run_in_transaction` for concurrent `idempotency_key`, `(source_module, source_id, voucher_type)`, and `existing_draft_id` races so retries return the committed `Posted` journal without creating duplicates.
   - Guarded `reverse_journal_entry` with conditional `update_one({"_id": orig_oid, "status": "Posted"})` and `approve_and_post_opening_balance` with conditional `update_one({"_id": draft_oid, "status": "Draft"})`.

2. **Database-Level Uniqueness Guards (`backend/app/db/indexes.py`):**
   - Added `line_index` (`0, 1, ...`) to every `accounting_transactions` document and added `uniq_acc_tx_society_je_line` (`unique(society_id, journal_entry_id, line_index)`) to make duplicate lines for any journal physically impossible.
   - Added `uniq_ob_draft_society_posted` (`unique(society_id, status)` with `partialFilterExpression={"status": "Posted"}`) on `opening_balance_drafts` to enforce at most one posted opening-balance journal per society at the database level.

---

## 3. Files Changed
- `backend/app/services/journal_posting_service.py`
- `backend/app/db/indexes.py`
- `backend/tests/integration/test_phase44b1_journal_integration.py`

---

## 4. Live Replica-Set Concurrency & Regression Test Results

All concurrency tests ran against an isolated single-node MongoDB replica set (`rs0` on `127.0.0.1:27018`, `society_management_test`, stopped after testing):

| Scenario | Test Result | Verified Guarantees |
|---|---|---|
| Two concurrent `post_eligible_journal` calls on same `Draft` | **PASS** | Identical `voucher_no`, 2 `accounting_transactions` lines, counter incremented once |
| Two concurrent `approve_and_post_journal` calls on same `Pending_Approval` | **PASS** | Identical `voucher_no`, 2 `accounting_transactions` lines, counter incremented once |
| Two concurrent `post_journal_entry` calls with identical `idempotency_key` | **PASS** | Same `journal_entries._id` & `voucher_no`, 2 `accounting_transactions` lines |
| Two concurrent `post_journal_entry` calls with identical `(source_module, source_id, voucher_type)` | **PASS** | Same `journal_entries._id`, 2 `accounting_transactions` lines, total `Journal` counter `seq == 4` |
| Two concurrent `reverse_journal_entry` calls on same `Posted` journal | **PASS** | Exactly 1 `Reversal` journal created; second call rejected with `DuplicateResourceError` |
| Two concurrent `approve_and_post_opening_balance` calls on same draft | **PASS** | Identical `journal_entry_id`, exactly 1 `Opening` journal in `journal_entries` |

- **Full Isolated Replica-Set Integration Suite (`backend/tests/integration`):** **PASS** — **14 passed, 1 warning in 4.26s**.
- **Full Backend Unit & Security Suite (`backend/tests --ignore=backend/tests/integration`):** **PASS** — **111 passed, 6 warnings in 14.52s**.
- **Frontend & Existing Financial Services:** `git status --short frontend` and `git diff --stat` on `billing_service.py`, `payment_service.py`, `credit_service.py`, and `ledger_service.py` are clean.

---

## 5. Remaining Limitations
- Operational GL posting hooks (Phase 4.4B.2), vendor invoices & income/expenses (Phase 4.4B.3), and financial report endpoints (Phase 4.4C) remain unimplemented until Phase 4.4B.1.1 is approved.
