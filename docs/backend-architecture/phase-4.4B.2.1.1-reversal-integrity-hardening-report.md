# SocietyDesk — Phase 4.4B.2.1.1: Reversal Idempotency & Tenant Isolation Hardening Report

**Status:** Hardened and Verified (Phase 4.4B.3 has **not** started)

---

## 1. Files Changed
- `backend/app/services/journal_posting_service.py`:
  - Hardened `reverse_journal_entry` idempotency lookup (`existing_idem` by `idempotency_key`):
    - Validates `society_id == soc_id`, `voucher_type == "Reversal"`, `source_module == "journal_reversal"`, `source_id == orig_oid`, and `reverses_journal_id == orig_oid`.
    - Returns the existing `Posted` reversal journal only when all checks pass.
    - Raises `DuplicateResourceError` if the `idempotency_key` belongs to any other journal or operation (never returns an unrelated journal).
- `backend/app/services/payment_service.py`:
  - Hardened tenant isolation in `reverse_payment`:
    - Validates `ObjectId.is_valid(payment_id)`.
    - Resolves `eff_society_id = society_id if society_id is not None else orig.get("society_id")`.
    - Scopes `already_reversed` lookup (`payments`), `bill` lookup (`bills`), and `bills.update_one` with `tenant_query(eff_society_id, ...)`.
    - Persists `"society_id": eff_society_id` on `reversal_doc` in `payments`.
    - Scopes `payment_allocations` (`{"payment_id": orig_oid, "bill_id": bill_oid}`) and `interest_ledger` (`{"trigger_reference_id": orig_oid, "bill_id": bill_oid}`) lookups through the validated `orig_oid` and `bill_oid` (compatible with legacy records lacking `society_id`).
- `backend/tests/test_phase44b2_operational_gl.py`:
  - Added `test_reversal_idempotency_key_cross_journal_rejection_and_same_journal_retry`.
- `backend/tests/integration/test_phase44b2_operational_gl_integration.py`:
  - Added cross-society `reverse_payment` rejection assertion to `test_integration_phase44b21_payment_reversal_integrity_and_edge_cases`.

---

## 2. Test Results
- **Backend Unit & Security Suite (`backend/tests --ignore=backend/tests/integration`):** **PASS** — **114 passed, 6 warnings in 14.36s**.
- **Isolated Replica-Set Integration Suite (`rs0` / `society_management_test`):** **PASS** — **17 passed, 1 warning in 5.08s** (temporary `mongod` on `127.0.0.1:27018` stopped after testing; `localhost:27017` and production/Atlas untouched).
- **Frontend Isolation (`git status --short frontend`):** **PASS** — clean (zero frontend files modified).

---

## 3. Remaining Limitations
- Vendor invoices, general income/expenses (Phase 4.4B.3), and financial report endpoints (Phase 4.4C) remain unimplemented until approved.
- Legacy global `receipt_number_1` unique index remains in `indexes.py` until explicit multi-society migration cutover.
