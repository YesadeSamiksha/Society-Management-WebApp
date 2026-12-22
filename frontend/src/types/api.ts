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
