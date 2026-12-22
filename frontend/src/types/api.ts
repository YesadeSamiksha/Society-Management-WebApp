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
