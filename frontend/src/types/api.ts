export type NavSection =
  | "dashboard"
  | "residents_flats"
  | "bills"
  | "payments"
  | "outstanding_dues"
  | "excel";

export interface AdminUser {
  username: string;
  role: string;
  csrf_token?: string;
}

export interface DashboardSummary {
  total_flats: number;
  total_residents?: number;
  total_bills: number;
  total_payments?: number;
  undistributed_bills: number;
  within_deadline_bills: number;
  approaching_deadline_bills: number;
  overdue_bills: number;
  unreconciled_bills: number;
  outstanding_principal: string;
  accumulated_interest: string;
  total_amount_due: string;
  unreconciled_original_total: string;
  total_collected: string;
}

export interface FlatItem {
  id: string;
  flat_number: string;
  wing: string | null;
  area_label: string | null;
  unit_area_sqft: string;
  status: "occupied" | "vacant";
  is_active: boolean;
  associated_resident_id: string | null;
  associated_resident_name: string | null;
  has_financial_history: boolean;
  created_at: string;
}

export interface FlatDetail extends FlatItem {
  bills_count: number;
  payments_count: number;
  residents: {
    id: string;
    full_name: string;
    phone: string | null;
    email: string | null;
    resident_type: "owner" | "tenant";
    is_primary: boolean;
    is_active: boolean;
  }[];
}

export interface ResidentItem {
  id: string;
  flat_id: string;
  flat_number: string;
  full_name: string;
  phone: string | null;
  email: string | null;
  resident_type: "owner" | "tenant";
  is_primary: boolean;
  is_active: boolean;
  has_financial_history: boolean;
  created_at: string;
}

export interface ResidentDetail extends ResidentItem {
  bills_count: number;
}

export interface BillLineItem {
  code: string;
  description: string;
  amount: string;
}

export interface BillItem {
  id: string;
  bill_number: string;
  flat_id: string;
  flat_number: string;
  resident_name: string;
  period_year: number;
  period_month: number;
  bill_month_label: string;
  bill_date: string;
  line_items: BillLineItem[];
  previous_outstanding_principal: string;
  current_charges: string;
  unpaid_current_charges?: string;
  accumulated_interest: string;
  total_payable: string;
  paid_amount: string;
  balance_due: string | null;
  balance_reconciled: boolean;
  distribution_status: "undistributed" | "distributed";
  distribution_date: string | null;
  due_date: string | null;
  interest_accrual_start_date: string | null;
  days_overdue?: number | null;
  status: string;
  original_amount_in_words: string;
  amount_in_words: string;
}

export interface BulkBillGenerateResult {
  generated_count: number;
  skipped_count: number;
  bill_ids: string[];
}

export interface PaymentItem {
  id: string;
  entry_type: "payment" | "reversal" | "historical_import";
  flat_id: string;
  flat_number: string;
  resident_name: string;
  bill_id: string;
  bill_number: string;
  effective_payment_date: string;
  recorded_at: string;
  amount: string;
  payment_mode: string;
  reference_number: string | null;
  remarks: string | null;
  allocation_mode: string;
  allocation_status: string;
  policy_version: number;
  receipt_number: string;
  is_reversed: boolean;
  reverses_payment_id: string | null;
  reason: string | null;
  needs_admin_review: boolean;
  possible_duplicate: boolean;
}

export interface PaymentDetail extends PaymentItem {
  bill_month_label: string;
  allocations: {
    id: string;
    bucket: string;
    amount: string;
  }[];
  reversal: {
    id: string;
    receipt_number: string;
    reason: string | null;
    recorded_at: string;
    recorded_by: string | null;
  } | null;
}

export interface InterestLedgerEntry {
  id: string;
  bill_id: string;
  bill_number: string;
  flat_id: string;
  flat_number: string;
  entry_type: string;
  period_start_date: string;
  period_end_date: string;
  eligible_overdue_days: number;
  outstanding_principal_snapshot: string;
  annual_rate: string;
  daily_interest_amount: string;
  calculated_interest: string;
  trigger_type: string | null;
  trigger_reference_id: string | null;
  posted_at: string;
}

export interface ExcelRowValidationResult {
  row_number: number;
  flat_number: string | null;
  bill_number: string | null;
  bill_month: string | null;
  is_valid: boolean;
  record_type?: string;
  opening_credit_balance?: string;
  errors: string[];
  warnings: string[];
}

export interface ExcelInspectResponse {
  batch_id: string;
  filename: string;
  file_type: string;
  file_hash: string;
  sheets: string[];
  total_rows: number;
  valid_rows: number;
  error_rows: number;
  estimated_flats_count: number;
  estimated_residents_count: number;
  estimated_bills_count: number;
  estimated_historical_payments_count: number;
  estimated_advance_credit_count?: number;
  duplicate_file_warning: boolean;
  unsupported_extensions_warnings: string[];
  rows: ExcelRowValidationResult[];
}

export interface ExcelImportCommitResponse {
  batch_id: string;
  status: string;
  flats_created: number;
  flats_matched: number;
  bills_created: number;
  bills_skipped: number;
  payments_imported_unallocated: number;
  payments_flagged_for_review: number;
  error_rows_skipped: number;
}

export interface PendingReconciliationPayment {
  id: string;
  receipt_number: string;
  effective_payment_date: string;
  amount: string;
  payment_mode: string;
  reference_number: string | null;
  remarks: string | null;
  allocation_status: string;
  possible_duplicate: boolean;
  duplicate_review_status: string;
}

export interface PendingReconciliationBill {
  bill_id: string;
  bill_number: string;
  bill_month_label: string;
  flat_id: string;
  flat_number: string;
  resident_name: string;
  total_payable: string;
  imported_historical_interest: string;
  remaining_principal: string;
  remaining_interest: string;
  remaining_current_charges: string;
  paid_principal: string;
  paid_interest: string;
  paid_current_charges: string;
  balance_reconciled: boolean;
  status: string;
  payments: PendingReconciliationPayment[];
}

export interface CreditTransactionItem {
  id: string;
  entry_type: "application" | "reversal";
  amount: string;
  reason: string;
  approved_by: string;
  created_at: string;
  is_reversed: boolean;
  reverses_transaction_id: string | null;
}

export interface AdvanceCreditBill {
  bill_id: string;
  bill_number: string;
  bill_month_label: string;
  flat_id: string;
  flat_number: string;
  resident_name: string;
  record_type: string;
  previous_outstanding_principal: string;
  current_charges: string;
  imported_historical_interest: string;
  opening_credit_balance: string;
  approved_credit_applied: string;
  remaining_advance_credit: string;
  eligible_outstanding_charges: string;
  balance_due: string | null;
  balance_reconciled: boolean;
  status: string;
  negative_interest_review_required: boolean;
  source_opening_balance: string | null;
  source_interest_amount: string | null;
  source_m_total: string | null;
  source_grand_total: string | null;
  transactions: CreditTransactionItem[];
}
