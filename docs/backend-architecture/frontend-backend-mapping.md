# SocietyDesk — Frontend-to-Backend Integration Mapping

Inspects `frontend/src/context/AppStateContext.tsx`, `frontend/src/data/mock/*.ts`, and maps every frontend state slice to its target API endpoints and MongoDB collections.

---

## 1. Module & State Mapping

| Frontend State (`AppStateContext`) | Mock Type | Backend API Endpoints | MongoDB Collection(s) |
|---|---|---|---|
| `societyProfile` | `SocietyProfile` | `GET/PATCH /api/v1/society/profile` | `societies` |
| `wings` | `WingItem[]` | `GET/POST/PATCH /api/v1/society/wings` | `wings` |
| `units` | `UnitItem[]` | `GET/POST/PATCH /api/v1/flats` | `flats` |
| `members` | `MemberItem[]` | `GET/POST/PATCH /api/v1/residents` | `residents` |
| `committee` | `CommitteeMemberItem[]` | `GET/POST/DELETE /api/v1/society/committee` | `committee_members` |
| `staff` | `StaffItem[]` | `GET/POST/PATCH /api/v1/society/staff` | `staff` |
| `vendors` | `VendorItem[]` | `GET/POST/PATCH /api/v1/society/vendors` | `vendors` |
| `chargeHeads` | `ChargeHeadItem[]` | `GET/POST/PATCH /api/v1/billing/charge-heads` | `maintenance_configs` |
| `bills` | `BillRecord[]` | `GET/POST /api/v1/billing/bills`, `POST /bulk-generate`, `GET /{id}/download` | `bills`, `bill_distributions` |
| `payments` | `PaymentRecord[]` | `GET/POST /api/v1/payments`, `POST /{id}/reverse`, `GET /{id}/receipt/download` | `payments`, `payment_allocations`, `receipts` |
| `advanceCredits` | `AdvanceCreditRecord[]` | `GET /api/v1/reconciliation/credits`, `POST /{bill_id}/apply`, `POST /transactions/{tx_id}/reverse` | `bills`, `credit_transactions` |
| `ledgerEntries` | `LedgerEntry[]` | `GET /api/v1/finance/ledger` | `member_ledger_entries` |
| `accounts` | `AccountItem[]` | `GET/POST/PATCH /api/v1/accounting/coa` | `chart_of_accounts` |
| `journalEntries` | `JournalEntryItem[]` | `GET/POST /api/v1/accounting/journal-entries` | `journal_entries`, `accounting_transactions` |
| `incomeExpenses` | `IncomeExpenseItem[]` | `GET/POST /api/v1/accounting/income-expenses` | `income_expenses`, `journal_entries` |
| `bankRecon` | `BankReconciliationItem[]` | `GET/POST /api/v1/accounting/bank-reconciliation` | `bank_accounts`, `bank_reconciliations` |
| `budgets` | `BudgetItem[]` | `GET/PATCH /api/v1/accounting/budgets` | `budgets` |
| `complaints` | `ComplaintItem[]` | `GET/POST/PATCH /api/v1/operations/complaints` | `complaints` |
| `visitors` | `VisitorItem[]` | `GET/POST /api/v1/operations/visitors`, `POST /{id}/checkout` | `visitors` |
| `parking` | `ParkingSlotItem[]` | `GET/POST/PATCH /api/v1/operations/parking` | `parking_slots` |
| `facilities` | `FacilityBookingItem[]` | `GET/POST /api/v1/operations/facilities`, `PATCH /{id}/status` | `facility_bookings` |
| `assets` | `AssetItem[]` | `GET/POST/PATCH /api/v1/operations/assets` | `assets` |
| `inventory` | `InventoryItem[]` | `GET/POST/PATCH /api/v1/operations/inventory` | `inventory_items` |
| `attendance` | `AttendanceItem[]` | `GET/POST /api/v1/operations/attendance` | `staff_attendance` |
| `notices` | `NoticeItem[]` | `GET/POST/PATCH/DELETE /api/v1/communication/notices` | `notices` |
| `meetings` | `MeetingItem[]` | `GET/POST/PATCH /api/v1/communication/meetings` | `meetings` |
| `documents` | `DocumentItem[]` | `GET/POST /api/v1/communication/documents`, `GET /{id}/download` | `documents` |
| `users` | `UserRoleItem[]` | `GET/POST/PATCH /api/v1/admin/users` | `users`, `roles` |
| `auditLogs` | `AuditLogItem[]` | `GET /api/v1/admin/audit-logs` | `audit_logs` |

---

## 2. Identified Mismatches & Required Alignments

1. **Monetary Types (`number` vs `Decimal` string):** Frontend mock interfaces (`BillRecord`, `PaymentRecord`, `AccountItem`, etc.) use JS `number` for display. Backend APIs return decimal strings (`"1500.00"`) or formatted DTOs; frontend service adapters should parse strings for display (`formatINR`) and send string amounts on mutations (`POST /payments`, `POST /credits/{id}/apply`) to preserve `Decimal128` precision.
2. **Optimistic Concurrency & Idempotency:** Frontend `RecordPaymentPage` and `AdvancePaymentsPage` do not yet pass `bill_version` or an `Idempotency-Key` header. Live API hooks must include both (`crypto.randomUUID()` per submission attempt + `bill.version`).
3. **Field Name Differences (Existing Backend vs Frontend):**
   - Existing backend `bills` (canonical): `previous_outstanding_principal`, `imported_historical_interest`, `accumulated_interest`, `approved_credit_applied`, `remaining_advance_credit`, `opening_credit_balance`, `line_items[{code, description, amount}]` vs frontend mock `previousPrincipal`, `interest`, `creditApplied`, `lineItems[{label, amount}]`. API adapter/DTOs map cleanly without renaming backend DB fields.
   - Existing backend `flats` uses `flat_id` (`ObjectId` string) as primary key whereas frontend mock links by `flatNumber` (`"A-402"`). API responses should include both `id`/`flat_id` and denormalized `flat_number`/`member_name` for table display.
4. **Authentication & Portal Switching:** Currently `AdminLayout` / `ResidentLayout` allow one-click switching in demo mode. In live mode, `AuthContext` from `/api/v1/auth/me` gates Admin vs Resident routes by `role` and `permissions`.
5. **Server-Side Pagination:** `DataTable` currently paginates in-memory arrays (`pageSize = 8`). Large collections (`bills`, `payments`, `member_ledger_entries`, `audit_logs`) should migrate to server-side `page` / `page_size` / `search` params.

---

## 3. Recommended Migration Strategy (Mock -> Live APIs)

1. **Introduce `frontend/src/services/` API modules** using the existing cookie+CSRF Axios client (`frontend/src/api/client.ts`), typed with DTO adapters.
2. **Keep `AppStateContext` behind a feature/data-source boundary** or replace slice-by-slice with React hooks/async fetchers, starting with:
   - Wave 1: Auth (`/auth/login`, `/auth/me`, `/auth/logout`) + Society/Flats/Residents.
   - Wave 2: Billing, Payments, Reconciliation, Advance Credits, Member Ledger, DOCX downloads.
   - Wave 3: Accounting, Financial Reports, Excel Import/Export.
   - Wave 4: Operations, Communication, Administration, Resident Portal.
3. **Preserve Demo Fallback Mode (optional):** Gate mock mode behind an explicit dev-only flag if needed for offline UI demos, never in production (`APP_ENV=production`).
