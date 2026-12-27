export interface ChargeHeadItem {
  id: string;
  code: string;
  name: string;
  basis: "Fixed per Unit" | "Per Sq.Ft." | "Conditional";
  rate: number;
  gstApplicable: boolean;
  active: boolean;
}

export interface BillRecord {
  id: string;
  billNumber: string;
  flatNumber: string;
  memberName: string;
  monthLabel: string;
  billDate: string;
  dueDate: string;
  previousPrincipal: number;
  currentCharges: number;
  interest: number;
  creditApplied: number;
  totalPayable: number;
  paidAmount: number;
  balanceDue: number;
  status: "Paid" | "Partial" | "Overdue" | "Pending";
  lineItems: Array<{ label: string; amount: number }>;
}

export interface PaymentRecord {
  id: string;
  receiptNumber: string;
  date: string;
  flatNumber: string;
  memberName: string;
  billNumber: string;
  amount: number;
  mode: "UPI" | "NEFT" | "Cheque" | "Cash" | "GPAY";
  referenceNo: string;
  allocatedPrincipal: number;
  allocatedInterest: number;
  allocatedCurrent: number;
  status: "Verified" | "Pending Review" | "Reversed";
}

export interface AdvanceCreditRecord {
  id: string;
  flatNumber: string;
  memberName: string;
  billNumber: string;
  openingCredit: number;
  approvedApplied: number;
  remainingCredit: number;
  eligibleCharges: number;
  sourceNegativeInterestFlag: boolean;
  sourceInterestValue: number;
}

export interface LedgerEntry {
  id: string;
  date: string;
  flatNumber: string;
  particulars: string;
  refNo: string;
  debit: number;
  credit: number;
  balance: number;
}

export interface AccountItem {
  id: string;
  code: string;
  name: string;
  group: "Asset" | "Liability" | "Income" | "Expense";
  subGroup: string;
  balance: number;
}

export interface JournalEntryItem {
  id: string;
  voucherNo: string;
  date: string;
  narration: string;
  debitAccount: string;
  creditAccount: string;
  amount: number;
  status: "Posted" | "Draft";
}

export interface IncomeExpenseItem {
  id: string;
  date: string;
  type: "Income" | "Expense";
  category: string;
  party: string;
  mode: string;
  amount: number;
  status: "Cleared" | "Pending";
}

export interface BankReconciliationItem {
  id: string;
  date: string;
  bankParticulars: string;
  bookRef: string;
  amount: number;
  type: "Credit" | "Debit";
  status: "Matched" | "Unmatched";
}

export interface BudgetItem {
  id: string;
  head: string;
  annualBudget: number;
  actualYtd: number;
  variance: number;
}

export const INITIAL_CHARGE_HEADS: ChargeHeadItem[] = [
  { id: "ch-1", code: "MAINT", name: "Maintenance Charges", basis: "Per Sq.Ft.", rate: 3.0, gstApplicable: false, active: true },
  { id: "ch-2", code: "SINK", name: "Sinking Fund", basis: "Fixed per Unit", rate: 450, gstApplicable: false, active: true },
  { id: "ch-3", code: "REPAIR", name: "Major Repair Fund", basis: "Fixed per Unit", rate: 350, gstApplicable: false, active: true },
  { id: "ch-4", code: "WATER", name: "Water Charges", basis: "Fixed per Unit", rate: 300, gstApplicable: false, active: true },
  { id: "ch-5", code: "PARK", name: "4-Wheeler Parking", basis: "Conditional", rate: 500, gstApplicable: false, active: true },
  { id: "ch-6", code: "NOC", name: "Non-Occupancy Charges", basis: "Conditional", rate: 250, gstApplicable: false, active: true },
];

export const INITIAL_BILLS: BillRecord[] = [
  {
    id: "bill-1",
    billNumber: "GR-2612-A101",
    flatNumber: "A-101",
    memberName: "Rajesh Sharma",
    monthLabel: "Dec 2026",
    billDate: "2026-12-01",
    dueDate: "2026-12-21",
    previousPrincipal: 0,
    currentCharges: 4040,
    interest: 0,
    creditApplied: 0,
    totalPayable: 4040,
    paidAmount: 4040,
    balanceDue: 0,
    status: "Paid",
    lineItems: [
      { label: "Maintenance Charges (980 sq.ft)", amount: 2940 },
      { label: "Sinking Fund", amount: 450 },
      { label: "Major Repair Fund", amount: 350 },
      { label: "Water Charges", amount: 300 },
    ],
  },
  {
    id: "bill-2",
    billNumber: "GR-2612-A102",
    flatNumber: "A-102",
    memberName: "Meera Deshmukh",
    monthLabel: "Dec 2026",
    billDate: "2026-12-01",
    dueDate: "2026-12-21",
    previousPrincipal: 560,
    currentCharges: 4290,
    interest: 0,
    creditApplied: 0,
    totalPayable: 4850,
    paidAmount: 0,
    balanceDue: 4850,
    status: "Overdue",
    lineItems: [
      { label: "Maintenance Charges (980 sq.ft)", amount: 2940 },
      { label: "Sinking Fund", amount: 450 },
      { label: "Major Repair Fund", amount: 350 },
      { label: "Water Charges", amount: 300 },
      { label: "Non-Occupancy Charges", amount: 250 },
    ],
  },
  {
    id: "bill-3",
    billNumber: "GR-2612-A402",
    flatNumber: "A-402",
    memberName: "Vikram Joshi",
    monthLabel: "Dec 2026",
    billDate: "2026-12-01",
    dueDate: "2026-12-30",
    previousPrincipal: 0,
    currentCharges: 5560,
    interest: 0,
    creditApplied: 1310,
    totalPayable: 5560,
    paidAmount: 0,
    balanceDue: 4250,
    status: "Pending",
    lineItems: [
      { label: "Maintenance Charges (1320 sq.ft)", amount: 3960 },
      { label: "Sinking Fund", amount: 450 },
      { label: "Major Repair Fund", amount: 350 },
      { label: "Water Charges", amount: 300 },
      { label: "4-Wheeler Parking", amount: 500 },
    ],
  },
  {
    id: "bill-4",
    billNumber: "GR-2612-B201",
    flatNumber: "B-201",
    memberName: "Anil Gokhale",
    monthLabel: "Dec 2026",
    billDate: "2026-12-01",
    dueDate: "2026-12-21",
    previousPrincipal: 8200,
    currentCharges: 4040,
    interest: 160,
    creditApplied: 0,
    totalPayable: 12400,
    paidAmount: 0,
    balanceDue: 12400,
    status: "Overdue",
    lineItems: [
      { label: "Maintenance Charges (980 sq.ft)", amount: 2940 },
      { label: "Sinking Fund", amount: 450 },
      { label: "Major Repair Fund", amount: 350 },
      { label: "Water Charges", amount: 300 },
    ],
  },
  {
    id: "bill-5",
    billNumber: "GR-2612-D204",
    flatNumber: "D-204",
    memberName: "Sanjay Bansal",
    monthLabel: "Dec 2026",
    billDate: "2026-12-01",
    dueDate: "2026-12-21",
    previousPrincipal: 4000,
    currentCharges: 6140,
    interest: 60,
    creditApplied: 0,
    totalPayable: 10200,
    paidAmount: 3700,
    balanceDue: 6500,
    status: "Partial",
    lineItems: [
      { label: "Maintenance Charges (1680 sq.ft)", amount: 5040 },
      { label: "Sinking Fund", amount: 450 },
      { label: "Major Repair Fund", amount: 350 },
      { label: "Water Charges", amount: 300 },
    ],
  },
];

export const INITIAL_PAYMENTS: PaymentRecord[] = [
  {
    id: "pay-1",
    receiptNumber: "RCPT-2026-0412",
    date: "2026-12-08",
    flatNumber: "A-101",
    memberName: "Rajesh Sharma",
    billNumber: "GR-2612-A101",
    amount: 4040,
    mode: "UPI",
    referenceNo: "UTR63428910421",
    allocatedPrincipal: 0,
    allocatedInterest: 0,
    allocatedCurrent: 4040,
    status: "Verified",
  },
  {
    id: "pay-2",
    receiptNumber: "RCPT-2026-0413",
    date: "2026-12-12",
    flatNumber: "D-204",
    memberName: "Sanjay Bansal",
    billNumber: "GR-2612-D204",
    amount: 3700,
    mode: "NEFT",
    referenceNo: "HDFC000912847",
    allocatedPrincipal: 3700,
    allocatedInterest: 0,
    allocatedCurrent: 0,
    status: "Verified",
  },
  {
    id: "pay-3",
    receiptNumber: "RCPT-2026-0414",
    date: "2026-12-14",
    flatNumber: "B-304",
    memberName: "Kavita Iyer",
    billNumber: "GR-2612-B304",
    amount: 5560,
    mode: "Cheque",
    referenceNo: "CHQ-884120",
    allocatedPrincipal: 0,
    allocatedInterest: 0,
    allocatedCurrent: 5560,
    status: "Pending Review",
  },
];

export const INITIAL_ADVANCE_CREDITS: AdvanceCreditRecord[] = [
  {
    id: "ac-1",
    flatNumber: "A-402",
    memberName: "Vikram Joshi",
    billNumber: "GR-2612-A402",
    openingCredit: 2500,
    approvedApplied: 1310,
    remainingCredit: 1190,
    eligibleCharges: 4250,
    sourceNegativeInterestFlag: true,
    sourceInterestValue: -25.0,
  },
  {
    id: "ac-2",
    flatNumber: "C-502",
    memberName: "Neha Kapoor",
    billNumber: "GR-2612-C502",
    openingCredit: 1850,
    approvedApplied: 0,
    remainingCredit: 1850,
    eligibleCharges: 5060,
    sourceNegativeInterestFlag: true,
    sourceInterestValue: -18.5,
  },
];

export const INITIAL_LEDGER_ENTRIES: LedgerEntry[] = [
  { id: "le-1", date: "2026-10-01", flatNumber: "A-402", particulars: "Opening Advance Credit (Carried Forward)", refNo: "OB-2026", debit: 0, credit: 2500, balance: -2500 },
  { id: "le-2", date: "2026-12-01", flatNumber: "A-402", particulars: "Dec 2026 Maintenance Bill", refNo: "GR-2612-A402", debit: 5560, credit: 0, balance: 5560 },
  { id: "le-3", date: "2026-12-05", flatNumber: "A-402", particulars: "Approved Advance Credit Application", refNo: "CR-APP-018", debit: 0, credit: 1310, balance: 4250 },
  { id: "le-4", date: "2026-12-01", flatNumber: "B-201", particulars: "Opening Principal + Dec 2026 Bill", refNo: "GR-2612-B201", debit: 12240, credit: 0, balance: 12240 },
  { id: "le-5", date: "2026-12-22", flatNumber: "B-201", particulars: "Simple Interest Accrual (12% p.a.)", refNo: "INT-2612", debit: 160, credit: 0, balance: 12400 },
];

export const INITIAL_ACCOUNTS: AccountItem[] = [
  { id: "acc-1", code: "1001", name: "HDFC Bank — Society Current A/c", group: "Asset", subGroup: "Cash & Bank", balance: 1485200 },
  { id: "acc-2", code: "1002", name: "SBI Fixed Deposit (Sinking Fund)", group: "Asset", subGroup: "Investments", balance: 2850000 },
  { id: "acc-3", code: "1101", name: "Member Maintenance Receivable", group: "Asset", subGroup: "Receivables", balance: 214650 },
  { id: "acc-4", code: "2001", name: "Sinking Fund Reserve", group: "Liability", subGroup: "Reserves", balance: 2940000 },
  { id: "acc-5", code: "2002", name: "Member Advance Credits", group: "Liability", subGroup: "Member Advances", balance: 26668 },
  { id: "acc-6", code: "3001", name: "Maintenance Charges Income", group: "Income", subGroup: "Operating Income", balance: 3420000 },
  { id: "acc-7", code: "4001", name: "Security & Housekeeping Expense", group: "Expense", subGroup: "Facility Operations", balance: 1560000 },
  { id: "acc-8", code: "4002", name: "Lift & DG Maintenance", group: "Expense", subGroup: "Repairs & AMC", balance: 342000 },
];

export const INITIAL_JOURNAL_ENTRIES: JournalEntryItem[] = [
  { id: "je-1", voucherNo: "JV-2026-089", date: "2026-12-01", narration: "Monthly maintenance billing for Dec 2026 (96 units)", debitAccount: "Member Maintenance Receivable", creditAccount: "Maintenance Charges Income", amount: 428600, status: "Posted" },
  { id: "je-2", voucherNo: "JV-2026-090", date: "2026-12-10", narration: "Security retainer invoice for Dec 2026", debitAccount: "Security & Housekeeping Expense", creditAccount: "HDFC Bank — Society Current A/c", amount: 78000, status: "Posted" },
  { id: "je-3", voucherNo: "JV-2026-091", date: "2026-12-20", narration: "Accrued interest on overdue principal", debitAccount: "Member Maintenance Receivable", creditAccount: "Interest on Delayed Payments", amount: 4820, status: "Draft" },
];

export const INITIAL_INCOME_EXPENSES: IncomeExpenseItem[] = [
  { id: "ie-1", date: "2026-12-05", type: "Income", category: "Clubhouse Booking Fee", party: "Flat C-202", mode: "UPI", amount: 3500, status: "Cleared" },
  { id: "ie-2", date: "2026-12-10", type: "Expense", category: "Security Agency", party: "ShieldGuard Security Services", mode: "NEFT", amount: 78000, status: "Cleared" },
  { id: "ie-3", date: "2026-12-15", type: "Expense", category: "Housekeeping", party: "CleanSweep Facility Solutions", mode: "NEFT", amount: 52000, status: "Cleared" },
  { id: "ie-4", date: "2026-12-18", type: "Expense", category: "Lift AMC", party: "Kone Elevator India Pvt. Ltd.", mode: "Cheque", amount: 28500, status: "Pending" },
  { id: "ie-5", date: "2026-12-22", type: "Income", category: "FD Quarterly Interest", party: "State Bank of India", mode: "Bank Credit", amount: 44250, status: "Cleared" },
];

export const INITIAL_BANK_RECON: BankReconciliationItem[] = [
  { id: "br-1", date: "2026-12-08", bankParticulars: "UPI/63428910421/SHARMA", bookRef: "RCPT-2026-0412", amount: 4040, type: "Credit", status: "Matched" },
  { id: "br-2", date: "2026-12-10", bankParticulars: "NEFT/SHIELDGUARD SEC", bookRef: "PV-2026-112", amount: 78000, type: "Debit", status: "Matched" },
  { id: "br-3", date: "2026-12-14", bankParticulars: "CLG/CHQ-884120/IYER", bookRef: "RCPT-2026-0414", amount: 5560, type: "Credit", status: "Unmatched" },
  { id: "br-4", date: "2026-12-22", bankParticulars: "SBI FD INT Q3", bookRef: "—", amount: 44250, type: "Credit", status: "Unmatched" },
];

export const INITIAL_BUDGETS: BudgetItem[] = [
  { id: "bg-1", head: "Security & Gatekeeping", annualBudget: 960000, actualYtd: 702000, variance: 258000 },
  { id: "bg-2", head: "Housekeeping & Waste Mgmt", annualBudget: 650000, actualYtd: 468000, variance: 182000 },
  { id: "bg-3", head: "Lift & DG Maintenance", annualBudget: 420000, actualYtd: 342000, variance: 78000 },
  { id: "bg-4", head: "Common Electricity & Water", annualBudget: 540000, actualYtd: 412000, variance: 128000 },
];

export const MONTHLY_COLLECTION_CHART = [
  { label: "Jul", primary: 412000, secondary: 280000 },
  { label: "Aug", primary: 425000, secondary: 295000 },
  { label: "Sep", primary: 398000, secondary: 310000 },
  { label: "Oct", primary: 438000, secondary: 274000 },
  { label: "Nov", primary: 441000, secondary: 289000 },
  { label: "Dec", primary: 419500, secondary: 265000 },
];
