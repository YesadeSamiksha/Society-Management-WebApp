import { Navigate, Route, Routes } from "react-router-dom";
import { AdminLayout } from "../layouts/AdminLayout";
import { ResidentLayout } from "../layouts/ResidentLayout";
import { AdminDashboardPage } from "../pages/dashboard/AdminDashboardPage";
import {
  BuildingsWingsPage,
  CommitteeMembersPage,
  FlatsUnitsPage,
  MembersResidentsPage,
  SocietyProfilePage,
  StaffEmployeesPage,
  VendorsPage,
} from "../pages/society/SocietyPages";
import {
  BillDetailsPage,
  BillGenerationWizardPage,
  BillingDashboardPage,
  BillsInvoicesPage,
  MaintenanceConfigurationPage,
} from "../pages/billing/BillingPages";
import {
  PaymentDashboardPage,
  PaymentDetailsPage,
  PaymentsListingPage,
  ReceiptsPage,
  RecordPaymentPage,
} from "../pages/payments/PaymentPages";
import {
  AdvancePaymentsPage,
  InterestManagementPage,
  MemberLedgerPage,
  OutstandingDuesPage,
} from "../pages/finance/FinancePages";
import {
  AccountingDashboardPage,
  BankReconciliationPage,
  BudgetsPage,
  CashBankPage,
  ChartOfAccountsPage,
  ExpenseManagementPage,
  GeneralLedgerPage,
  IncomeManagementPage,
  JournalEntriesPage,
} from "../pages/accounting/AccountingPages";
import {
  AuditReportsPage,
  BalanceSheetPage,
  BankBookPage,
  CashBookPage,
  CollectionReportsPage,
  CustomReportsPage,
  ExpenseReportsPage,
  IncomeExpenditurePage,
  MemberLedgerReportsPage,
  OutstandingReportsPage,
  ReceiptsPaymentsPage,
  ReportsDashboardPage,
  TrialBalancePage,
} from "../pages/reports/ReportsPages";
import {
  AssetManagementPage,
  ComplaintDetailsPage,
  ComplaintsDashboardPage,
  ComplaintsListingPage,
  FacilityBookingPage,
  InventoryManagementPage,
  ParkingManagementPage,
  StaffAttendancePage,
  VisitorManagementPage,
} from "../pages/operations/OperationsPages";
import {
  AnnouncementsPage,
  DocumentManagementPage,
  MeetingsAgmPage,
  NoticeBoardPage,
  NotificationsPage,
} from "../pages/communication/CommunicationPages";
import {
  AuditLogsPage,
  RolesPermissionsPage,
  SettingsPage,
  UserManagementPage,
} from "../pages/administration/AdminPages";
import {
  MyBillsPage,
  MyComplaintsPage,
  MyPaymentsPage,
  MyProfilePage,
  NoticesDocumentsPage,
  ResidentDashboardPage,
  ResidentFacilityBookingPage,
} from "../pages/resident/ResidentPages";

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<AdminLayout />}>
        <Route path="/" element={<AdminDashboardPage />} />

        {/* Society Management */}
        <Route path="/society/profile" element={<SocietyProfilePage />} />
        <Route path="/society/wings" element={<BuildingsWingsPage />} />
        <Route path="/society/units" element={<FlatsUnitsPage />} />
        <Route path="/society/members" element={<MembersResidentsPage />} />
        <Route path="/society/committee" element={<CommitteeMembersPage />} />
        <Route path="/society/staff" element={<StaffEmployeesPage />} />
        <Route path="/society/vendors" element={<VendorsPage />} />

        {/* Maintenance Billing */}
        <Route path="/billing" element={<BillingDashboardPage />} />
        <Route path="/billing/config" element={<MaintenanceConfigurationPage />} />
        <Route path="/billing/generate" element={<BillGenerationWizardPage />} />
        <Route path="/billing/bills" element={<BillsInvoicesPage />} />
        <Route path="/billing/bills/:billId" element={<BillDetailsPage />} />

        {/* Payment Collection */}
        <Route path="/payments/dashboard" element={<PaymentDashboardPage />} />
        <Route path="/payments" element={<PaymentsListingPage />} />
        <Route path="/payments/record" element={<RecordPaymentPage />} />
        <Route path="/payments/:paymentId" element={<PaymentDetailsPage />} />
        <Route path="/payments/receipts" element={<ReceiptsPage />} />

        {/* Dues & Credits */}
        <Route path="/finance/dues" element={<OutstandingDuesPage />} />
        <Route path="/finance/interest" element={<InterestManagementPage />} />
        <Route path="/finance/advances" element={<AdvancePaymentsPage />} />
        <Route path="/finance/ledger" element={<MemberLedgerPage />} />

        {/* Accounting */}
        <Route path="/accounting" element={<AccountingDashboardPage />} />
        <Route path="/accounting/coa" element={<ChartOfAccountsPage />} />
        <Route path="/accounting/journal" element={<JournalEntriesPage />} />
        <Route path="/accounting/income" element={<IncomeManagementPage />} />
        <Route path="/accounting/expenses" element={<ExpenseManagementPage />} />
        <Route path="/accounting/general-ledger" element={<GeneralLedgerPage />} />
        <Route path="/accounting/cash-bank" element={<CashBankPage />} />
        <Route path="/accounting/bank-reconciliation" element={<BankReconciliationPage />} />
        <Route path="/accounting/budgets" element={<BudgetsPage />} />

        {/* Financial Reports */}
        <Route path="/reports" element={<ReportsDashboardPage />} />
        <Route path="/reports/trial-balance" element={<TrialBalancePage />} />
        <Route path="/reports/balance-sheet" element={<BalanceSheetPage />} />
        <Route path="/reports/income-expenditure" element={<IncomeExpenditurePage />} />
        <Route path="/reports/receipts-payments" element={<ReceiptsPaymentsPage />} />
        <Route path="/reports/cash-book" element={<CashBookPage />} />
        <Route path="/reports/bank-book" element={<BankBookPage />} />
        <Route path="/reports/collection" element={<CollectionReportsPage />} />
        <Route path="/reports/expense" element={<ExpenseReportsPage />} />
        <Route path="/reports/outstanding" element={<OutstandingReportsPage />} />
        <Route path="/reports/member-ledger" element={<MemberLedgerReportsPage />} />
        <Route path="/reports/audit" element={<AuditReportsPage />} />
        <Route path="/reports/custom" element={<CustomReportsPage />} />

        {/* Operations */}
        <Route path="/operations/complaints" element={<ComplaintsDashboardPage />} />
        <Route path="/operations/complaints/list" element={<ComplaintsListingPage />} />
        <Route path="/operations/complaints/:complaintId" element={<ComplaintDetailsPage />} />
        <Route path="/operations/visitors" element={<VisitorManagementPage />} />
        <Route path="/operations/parking" element={<ParkingManagementPage />} />
        <Route path="/operations/facilities" element={<FacilityBookingPage />} />
        <Route path="/operations/assets" element={<AssetManagementPage />} />
        <Route path="/operations/inventory" element={<InventoryManagementPage />} />
        <Route path="/operations/attendance" element={<StaffAttendancePage />} />

        {/* Communication */}
        <Route path="/communication/notices" element={<NoticeBoardPage />} />
        <Route path="/communication/announcements" element={<AnnouncementsPage />} />
        <Route path="/communication/meetings" element={<MeetingsAgmPage />} />
        <Route path="/communication/documents" element={<DocumentManagementPage />} />
        <Route path="/communication/notifications" element={<NotificationsPage />} />

        {/* Administration */}
        <Route path="/admin/users" element={<UserManagementPage />} />
        <Route path="/admin/roles" element={<RolesPermissionsPage />} />
        <Route path="/admin/settings" element={<SettingsPage />} />
        <Route path="/admin/audit-logs" element={<AuditLogsPage />} />
      </Route>

      {/* Resident Portal */}
      <Route path="/resident" element={<ResidentLayout />}>
        <Route index element={<ResidentDashboardPage />} />
        <Route path="bills" element={<MyBillsPage />} />
        <Route path="payments" element={<MyPaymentsPage />} />
        <Route path="complaints" element={<MyComplaintsPage />} />
        <Route path="facilities" element={<ResidentFacilityBookingPage />} />
        <Route path="notices" element={<NoticesDocumentsPage />} />
        <Route path="profile" element={<MyProfilePage />} />
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
