# SocietyDesk — MongoDB Database Architecture

All collections reside in MongoDB Atlas (`society_billing` / `society_management_prod`, isolated from `society_management_test`). Every multi-tenant collection includes `society_id: ObjectId` (indexed as the leading key of compound indexes) and `created_at` / `updated_at` UTC timestamps. All monetary fields use BSON `Decimal128`.

Each collection below is tagged as:
- **`[EXISTING — EXTEND WITH society_id]`**: Already present in `backend/app/` and preserved with its canonical field names.
- **`[NEW]`**: Proposed for Milestone 4 ERP modules.

---

## 1. Core Tenancy, Society & People Collections

### 1.1 `societies` `[NEW]`
- **Purpose:** Master profile, statutory IDs, and configurable society-level policies.
- **Key Fields:** `_id`, `code` (slug), `name`, `registration_no`, `registration_date`, `pan`, `tan`, `gstin`, `address`, `city`, `state`, `pincode`, `email`, `phone`, `financial_year_start` (e.g. `"04-01"`), `status` (`"Active"|"Suspended"`), `created_at`, `updated_at`.
- **Relationships:** Parent of all tenant-scoped collections via `society_id`.
- **Indexes & Constraints:** `unique(code)`, `unique(registration_no)` (sparse).
- **Validation:** Valid PAN/GSTIN formats when provided; `status` enum.

### 1.2 `wings` `[NEW]`
- **Purpose:** Buildings/wings within a society.
- **Key Fields:** `_id`, `society_id`, `code` (`"A"`), `name`, `floors`, `units_per_floor`, `total_units`, `supervisor_staff_id` (nullable `ObjectId`), `created_at`, `updated_at`.
- **Indexes:** `unique(society_id, code)`.
- **Validation:** `floors >= 1`, `units_per_floor >= 1`.

### 1.3 `flats` (Units) `[EXISTING — EXTEND WITH society_id]`
- **Purpose:** Flats/commercial units (extends existing `flats` collection).
- **Key Fields:** `_id`, `society_id`, `wing_id`, `flat_number` (`"A-402"`), `floor`, `unit_type` (`"2 BHK"|"3 BHK"|"4 BHK"|"Shop"`), `area_sqft` (`Decimal128`), `occupancy_status` (`"Owner Occupied"|"Tenant Occupied"|"Vacant"`), `primary_member_id`, `is_active`, `version`, `created_at`, `updated_at`.
- **Indexes:** `unique(society_id, flat_number)`, `idx(society_id, wing_id)`.
- **Validation:** `area_sqft > 0`; replaces global unique `flat_number` from legacy single-society schema.

### 1.4 `residents` (Members & Residents) `[EXISTING — EXTEND WITH society_id]`
- **Purpose:** Owners, co-owners, and tenants linked to units (extends existing `residents`).
- **Key Fields:** `_id`, `society_id`, `flat_id`, `user_id` (optional portal link), `full_name`, `role` (`"Owner"|"Co-Owner"|"Tenant"`), `phone`, `email`, `share_cert_no`, `move_in_date`, `move_out_date`, `is_active`, `created_at`, `updated_at`.
- **Indexes:** `idx(society_id, flat_id, is_active)`, `idx(society_id, email)` (sparse).
- **Validation:** Active phone/email format; PII masked in logs.

### 1.5 `committee_members` `[NEW]`
- **Purpose:** Managing Committee office-bearers and tenure tracking.
- **Key Fields:** `_id`, `society_id`, `resident_id`, `flat_id`, `designation` (`"Chairman"|"Hon. Secretary"|"Treasurer"|"Joint Secretary"|"Committee Member"`), `tenure_from`, `tenure_to`, `is_active`, `created_at`.
- **Indexes:** `idx(society_id, is_active, designation)`.

### 1.6 `staff` `[NEW]`
- **Purpose:** Society employees (managers, security, housekeeping, technicians).
- **Key Fields:** `_id`, `society_id`, `emp_code`, `full_name`, `department`, `role_title`, `phone`, `shift`, `monthly_salary` (`Decimal128`), `joined_on`, `status` (`"Active"|"Inactive"`).
- **Indexes:** `unique(society_id, emp_code)`.

### 1.7 `vendors` `[NEW]`
- **Purpose:** Service contractors & AMC providers.
- **Key Fields:** `_id`, `society_id`, `name`, `service_category`, `gstin`, `pan`, `phone`, `email`, `bank_account_masked`, `amc_expiry`, `status` (`"Active"|"Inactive"`).
- **Indexes:** `idx(society_id, service_category, status)`.

### 1.8 `users` & `roles` `[NEW]` (Migrates `[EXISTING]` `admin_users`)
- **Purpose:** Multi-user authentication & RBAC (replaces single `admin_users` while staying backward-compatible).
- **`roles` Fields:** `_id`, `society_id` (nullable for system templates), `name` (`"Super Admin"|"Treasurer"|"Accountant"|"Manager"|"Gate Security"|"Resident"`), `permissions` (`list[str]`, e.g. `billing:write`, `credits:approve`).
- **`users` Fields:** `_id`, `society_id`, `username`, `email`, `full_name`, `password_hash` (bcrypt), `role_id`, `flat_ids` (`list[ObjectId]` for Resident scope), `is_active`, `last_login_at`, `created_at`, `updated_at`.
- **Indexes:** `users`: `unique(society_id, username)`, `unique(email)`; `roles`: `unique(society_id, name)`.

---

## 2. Billing, Payments, Credits & Ledger Collections

### 2.1 `maintenance_configs` `[NEW]` & `billing_settings` `[EXISTING — EXTEND WITH society_id]`
- **Purpose:** Configurable society billing policies and charge heads.
- **`billing_settings`:** `_id`, `society_id`, `allocation_mode` (`"MANUAL"`), `policy_version`, `annual_interest_rate` (`Decimal128`), `day_count_basis` (e.g. `360`/`365` — *policy confirmation*), `grace_period_days`, `approaching_due_days`, `bill_prefix`, `receipt_prefix`, `updated_at`. Index: `unique(society_id)`.
- **`maintenance_configs` (Charge Heads):** `_id`, `society_id`, `code`, `name`, `basis` (`"Fixed per Unit"|"Per Sq.Ft."|"Conditional"`), `rate` (`Decimal128`), `gst_applicable` (`bool`), `gst_rate` (`Decimal128`), `income_account_id`, `is_active`, `version`. Index: `unique(society_id, code)`.

### 2.2 `bills` & `bill_distributions` `[EXISTING — EXTEND WITH society_id]`
- **Purpose:** Monthly maintenance bills and immutable distribution snapshots (preserves canonical field names from `billing_service.py` and `credit_service.py`).
- **`bills` (Canonical Fields Preserved):** `_id`, `society_id`, `flat_id`, `resident_id` (nullable), `bill_number`, `period_year`, `period_month`, `bill_month_label`, `bill_date`, `due_date`, `line_items` (`[{code, description, amount: Decimal128}]`), `previous_outstanding_principal` (`Decimal128`), `current_charges` (`Decimal128`), `imported_historical_interest` (`Decimal128`), `accumulated_interest` (`Decimal128`), `total_accrued_interest` (`Decimal128`), `approved_credit_applied` (`Decimal128`), `remaining_advance_credit` (`Decimal128`), `opening_credit_balance` (`Decimal128`), `total_payable` (`Decimal128`), `paid_principal` (`Decimal128`), `paid_interest` (`Decimal128`), `paid_current_charges` (`Decimal128`), `paid_amount` (`Decimal128`), `balance_due` (`Decimal128|None` for unreconciled legacy), `status` (`"undistributed"|"Pending"|"Partial"|"Paid"|"Overdue"`), `distribution_status`, `distribution_date`, `interest_accrual_start_date`, `last_interest_accrued_through_date`, `docx_storage_key`, `original_amount_in_words`, `record_type`, `negative_interest_review_required`, `legacy_excel_fields` (optional), `version` (int, optimistic locking), `created_at`, `updated_at`.
- **Indexes:** `unique(society_id, bill_number)`, `unique(society_id, flat_id, period_year, period_month)`, `idx(society_id, distribution_status, due_date)`, `idx(society_id, flat_id, status)`.
- **`bill_distributions`:** `_id`, `society_id`, `bill_id`, `flat_id`, `distribution_date`, `channel`, `snapshot`. Index: `unique(society_id, bill_id)`.

### 2.3 `payments` & `payment_allocations` `[EXISTING — EXTEND WITH society_id]`
- **Purpose:** Payment receipts and immutable component allocations/reversals.
- **`payments`:** `_id`, `society_id`, `flat_id`, `bill_id`, `amount` (`Decimal128`), `mode` (`"UPI"|"NEFT"|"Cheque"|"Cash"|"GPAY"`), `reference_no`, `effective_payment_date`, `status` (`"Verified"|"Pending Review"|"Reversed"|"UNALLOCATED_HISTORICAL"`), `idempotency_key`, `request_hash`, `import_batch_id` (optional), `recorded_by_user_id`, `created_at`.
- **Indexes:** `idx(society_id, flat_id, effective_payment_date)`, `unique(society_id, idempotency_key)` (partial `$type: "string"`).
- **`payment_allocations` (Immutable):** `_id`, `society_id`, `payment_id`, `bill_id`, `entry_type` (`"allocation"|"historical_reconciliation"|"reversal"`), `bucket` (`"principal"|"interest"|"current_charges"`), `amount` (`Decimal128`, negative on reversal), `created_by_user_id`, `created_at`.
- **Indexes:** `unique(society_id, payment_id, bucket)` (partial for active allocations), `idx(society_id, bill_id)`.

### 2.4 `receipts` `[EXISTING — EXTEND WITH society_id]`
- **Purpose:** Sequential, tamper-evident receipt numbering and DOCX storage reference.
- **Fields:** `_id`, `society_id`, `payment_id`, `receipt_number`, `issued_at`, `amount` (`Decimal128`), `docx_storage_key`.
- **Indexes:** `unique(society_id, receipt_number)`, `unique(society_id, payment_id)`.

### 2.5 `credit_transactions` & `interest_ledger` `[EXISTING — EXTEND WITH society_id]`
- **`credit_transactions`:** Immutable credit ledger (`opening_credit`, `application`, `reversal`, `adjustment`). Fields: `_id`, `society_id`, `flat_id`, `bill_id`, `entry_type`, `amount` (`Decimal128`), `reason`, `idempotency_key`, `reverses_transaction_id`, `actor_user_id`, `created_at`. Indexes: `unique(society_id, idempotency_key)`, `unique(reverses_transaction_id)` (partial `entry_type == "reversal"`), `idx(society_id, flat_id, created_at)`.
- **`interest_ledger`:** Immutable simple-interest accrual/reconciliation entries. Fields: `_id`, `society_id`, `flat_id`, `bill_id`, `entry_type` (`"accrual"|"reconciliation"|"reversal"`), `period_start_date`, `period_end_date`, `principal_base` (`Decimal128`), `rate` (`Decimal128`), `amount` (`Decimal128`), `trigger_reference_id`. Indexes: `unique(bill_id, period_start_date, period_end_date)` (partial `accrual`), `unique(bill_id, entry_type, trigger_reference_id, period_start_date, period_end_date)` (partial).

### 2.6 `member_ledger_entries` `[NEW]`
- **Purpose:** Unified chronological statement per flat/member for fast ledger views & statutory audit.
- **Fields:** `_id`, `society_id`, `flat_id`, `entry_date`, `source_type` (`"bill"|"payment"|"payment_reversal"|"credit_application"|"credit_reversal"|"interest"`), `source_id`, `ref_no`, `particulars`, `debit` (`Decimal128`), `credit` (`Decimal128`), `running_balance` (`Decimal128`), `created_at`.
- **Indexes:** `idx(society_id, flat_id, entry_date, created_at)`, `unique(society_id, source_type, source_id)`.

---

## 3. Double-Entry Accounting & Treasury Collections

### 3.1 `chart_of_accounts`
- **Fields:** `_id`, `society_id`, `code`, `name`, `group` (`"Asset"|"Liability"|"Income"|"Expense"`), `sub_group`, `opening_balance` (`Decimal128`), `current_balance` (`Decimal128`), `is_system_account` (`bool`), `is_active`.
- **Indexes:** `unique(society_id, code)`.

### 3.2 `journal_entries` & `accounting_transactions`
- **Purpose:** Balanced double-entry vouchers (`journal_entries`) and atomic account-line postings (`accounting_transactions`) used for General Ledger, Trial Balance, Balance Sheet, and Income & Expenditure.
- **`journal_entries`:** `_id`, `society_id`, `voucher_no`, `voucher_date`, `financial_year`, `narration`, `source_module`, `source_id`, `status` (`"Draft"|"Posted"|"Reversed"`), `total_amount` (`Decimal128`), `idempotency_key`, `posted_by_user_id`, `created_at`.
- **`accounting_transactions`:** `_id`, `society_id`, `journal_entry_id`, `account_id`, `entry_date`, `financial_year`, `debit` (`Decimal128`), `credit` (`Decimal128`), `created_at`.
- **Validation:** `sum(debit) == sum(credit)` and `len(lines) >= 2` enforced before posting inside MongoDB transaction.
- **Indexes:** `journal_entries`: `unique(society_id, voucher_no)`, `unique(society_id, idempotency_key)` (sparse); `accounting_transactions`: `idx(society_id, account_id, entry_date)`, `idx(society_id, financial_year)`.

### 3.3 `income_expenses`
- **Fields:** `_id`, `society_id`, `entry_type` (`"Income"|"Expense"`), `entry_date`, `category`, `account_id`, `bank_account_id`, `party_name`, `vendor_id` (optional), `mode`, `reference_no`, `amount` (`Decimal128`), `status` (`"Cleared"|"Pending"`), `journal_entry_id`, `created_by_user_id`, `created_at`.
- **Indexes:** `idx(society_id, entry_type, entry_date)`.

### 3.4 `bank_accounts` & `bank_reconciliations`
- **`bank_accounts`:** `_id`, `society_id`, `account_name`, `bank_name`, `account_no_masked`, `ifsc`, `coa_account_id`, `current_balance` (`Decimal128`), `is_primary`. Index: `unique(society_id, account_name)`.
- **`bank_reconciliations`:** `_id`, `society_id`, `bank_account_id`, `statement_date`, `particulars`, `tx_type` (`"Credit"|"Debit"`), `amount` (`Decimal128`), `book_ref`, `matched_journal_entry_id`, `status` (`"Matched"|"Unmatched"`), `matched_by_user_id`, `matched_at`. Index: `idx(society_id, bank_account_id, status, statement_date)`.

### 3.5 `budgets`
- **Fields:** `_id`, `society_id`, `financial_year`, `coa_account_id`, `head_name`, `annual_budget` (`Decimal128`), `updated_at`.
- **Indexes:** `unique(society_id, financial_year, coa_account_id)`.

---

## 4. Operations, Communication & Governance Collections

| Collection | Purpose | Key Fields & Relationships | Indexes & Constraints |
|---|---|---|---|
| `complaints` | Resident helpdesk tickets | `society_id`, `ticket_no`, `flat_id`, `resident_id`, `category`, `subject`, `description`, `priority`, `assigned_staff_id`, `status` (`Open\|In Progress\|Resolved`), `created_at` | `unique(society_id, ticket_no)`, `idx(society_id, flat_id, status)` |
| `visitors` | Main gate check-in/out log | `society_id`, `visitor_name`, `phone`, `flat_id`, `purpose`, `vehicle_no`, `entry_time`, `exit_time`, `status` (`Inside\|Checked Out`), `logged_by_user_id` | `idx(society_id, status, entry_time)` |
| `parking_slots` | 2W/4W parking allocation | `society_id`, `slot_code`, `zone`, `vehicle_type`, `flat_id` (nullable), `vehicle_number`, `status` (`Allocated\|Available`) | `unique(society_id, slot_code)`, `idx(society_id, flat_id)` |
| `facility_bookings` | Clubhouse/lawn/court booking | `society_id`, `facility_name`, `flat_id`, `resident_id`, `booking_date`, `time_slot`, `fee` (`Decimal128`), `status` (`Pending\|Approved\|Cancelled`) | `idx(society_id, facility_name, booking_date, status)` |
| `assets` | Elevators, DG, pumps, solar | `society_id`, `asset_code`, `name`, `category`, `location`, `purchase_date`, `next_service_date`, `value` (`Decimal128`), `status` | `unique(society_id, asset_code)` |
| `inventory_items` | Consumables & spares | `society_id`, `sku`, `name`, `category`, `quantity` (int), `unit`, `reorder_level`, `status` (`In Stock\|Low Stock`) | `unique(society_id, sku)` |
| `staff_attendance` | Daily staff shift log | `society_id`, `staff_id`, `attendance_date`, `check_in`, `check_out`, `status` (`Present\|Late\|Absent`) | `unique(society_id, staff_id, attendance_date)` |
| `notices` | Society circulars & alerts | `society_id`, `title`, `category`, `summary`, `pinned`, `published_by_user_id`, `published_at` | `idx(society_id, pinned, published_at)` |
| `announcements` | Multi-channel broadcasts | `society_id`, `audience`, `channel`, `message`, `sent_by_user_id`, `sent_at` | `idx(society_id, sent_at)` |
| `meetings` | AGM, SGM, Committee meetings | `society_id`, `title`, `meeting_type`, `meeting_date`, `venue`, `quorum_required`, `status` | `idx(society_id, meeting_date)` |
| `documents` | Bye-laws, AGM minutes, NOCs | `society_id`, `name`, `category`, `storage_key`, `size_bytes`, `visibility` (`All Residents\|Committee Only`), `uploaded_by_user_id`, `uploaded_at` | `idx(society_id, category, visibility)` |
| `notifications` | User/resident inbox alerts | `society_id`, `user_id` (nullable for broadcast), `title`, `module`, `is_read`, `created_at` | `idx(society_id, user_id, is_read, created_at)` |
| `audit_logs` | Immutable security/finance log | `society_id`, `actor_user_id`, `actor_role`, `action`, `module`, `target_id`, `details_redacted`, `created_at` | `idx(society_id, created_at, module)` |

---

## 5. Security, Counters, Import & Infrastructure Collections
- **`counters` `[EXISTING — EXTEND WITH society_id]`:** Atomic sequence generator for bill, receipt, and voucher numbers (`_id` scoped by society: `"{society_id}:bill_{YYYY}_{MM}"`, `"{society_id}:receipt_{YYYY}"`, `"{society_id}:voucher_{FY}"`; fields: `society_id`, `seq` (int), `updated_at`).
- **`reconciliation_operations` `[EXISTING — EXTEND WITH society_id]`:** Preserved (`unique(society_id, idempotency_key)`, `idx(society_id, payment_id, operation_type)`).
- **`import_batches` `[EXISTING — EXTEND WITH society_id]`:** Preserved (`idx(society_id, file_hash)`, staging data, `status`).
- **`login_rate_limits` `[EXISTING]`:** Preserved (`unique(key)`, TTL `expires_at` = 0).
- **`revoked_tokens` `[EXISTING]`:** Preserved (`unique(jti)`, TTL `expires_at` = 0).
