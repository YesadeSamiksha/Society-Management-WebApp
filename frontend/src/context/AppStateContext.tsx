import { createContext, useContext, useState } from "react";
import {
  INITIAL_COMMITTEE,
  INITIAL_MEMBERS,
  INITIAL_SOCIETY_PROFILE,
  INITIAL_STAFF,
  INITIAL_UNITS,
  INITIAL_VENDORS,
  INITIAL_WINGS,
  type CommitteeMemberItem,
  type MemberItem,
  type SocietyProfile,
  type StaffItem,
  type UnitItem,
  type VendorItem,
  type WingItem,
} from "../data/mock/societyData";
import {
  INITIAL_ACCOUNTS,
  INITIAL_ADVANCE_CREDITS,
  INITIAL_BANK_RECON,
  INITIAL_BILLS,
  INITIAL_BUDGETS,
  INITIAL_CHARGE_HEADS,
  INITIAL_INCOME_EXPENSES,
  INITIAL_JOURNAL_ENTRIES,
  INITIAL_LEDGER_ENTRIES,
  INITIAL_PAYMENTS,
  type AccountItem,
  type AdvanceCreditRecord,
  type BankReconciliationItem,
  type BillRecord,
  type BudgetItem,
  type ChargeHeadItem,
  type IncomeExpenseItem,
  type JournalEntryItem,
  type LedgerEntry,
  type PaymentRecord,
} from "../data/mock/financeData";
import {
  INITIAL_ASSETS,
  INITIAL_ATTENDANCE,
  INITIAL_AUDIT_LOGS,
  INITIAL_COMPLAINTS,
  INITIAL_DOCUMENTS,
  INITIAL_FACILITIES,
  INITIAL_INVENTORY,
  INITIAL_MEETINGS,
  INITIAL_NOTICES,
  INITIAL_PARKING,
  INITIAL_USERS,
  INITIAL_VISITORS,
  type AssetItem,
  type AttendanceItem,
  type AuditLogItem,
  type ComplaintItem,
  type DocumentItem,
  type FacilityBookingItem,
  type InventoryItem,
  type MeetingItem,
  type NoticeItem,
  type ParkingSlotItem,
  type UserRoleItem,
  type VisitorItem,
} from "../data/mock/operationsData";

interface AppStateContextValue {
  financialYear: string;
  setFinancialYear: (fy: string) => void;
  societyProfile: SocietyProfile;
  setSocietyProfile: React.Dispatch<React.SetStateAction<SocietyProfile>>;
  wings: WingItem[];
  setWings: React.Dispatch<React.SetStateAction<WingItem[]>>;
  units: UnitItem[];
  setUnits: React.Dispatch<React.SetStateAction<UnitItem[]>>;
  members: MemberItem[];
  setMembers: React.Dispatch<React.SetStateAction<MemberItem[]>>;
  committee: CommitteeMemberItem[];
  setCommittee: React.Dispatch<React.SetStateAction<CommitteeMemberItem[]>>;
  staff: StaffItem[];
  setStaff: React.Dispatch<React.SetStateAction<StaffItem[]>>;
  vendors: VendorItem[];
  setVendors: React.Dispatch<React.SetStateAction<VendorItem[]>>;
  chargeHeads: ChargeHeadItem[];
  setChargeHeads: React.Dispatch<React.SetStateAction<ChargeHeadItem[]>>;
  bills: BillRecord[];
  setBills: React.Dispatch<React.SetStateAction<BillRecord[]>>;
  payments: PaymentRecord[];
  setPayments: React.Dispatch<React.SetStateAction<PaymentRecord[]>>;
  advanceCredits: AdvanceCreditRecord[];
  setAdvanceCredits: React.Dispatch<React.SetStateAction<AdvanceCreditRecord[]>>;
  ledgerEntries: LedgerEntry[];
  setLedgerEntries: React.Dispatch<React.SetStateAction<LedgerEntry[]>>;
  accounts: AccountItem[];
  setAccounts: React.Dispatch<React.SetStateAction<AccountItem[]>>;
  journalEntries: JournalEntryItem[];
  setJournalEntries: React.Dispatch<React.SetStateAction<JournalEntryItem[]>>;
  incomeExpenses: IncomeExpenseItem[];
  setIncomeExpenses: React.Dispatch<React.SetStateAction<IncomeExpenseItem[]>>;
  bankRecon: BankReconciliationItem[];
  setBankRecon: React.Dispatch<React.SetStateAction<BankReconciliationItem[]>>;
  budgets: BudgetItem[];
  setBudgets: React.Dispatch<React.SetStateAction<BudgetItem[]>>;
  complaints: ComplaintItem[];
  setComplaints: React.Dispatch<React.SetStateAction<ComplaintItem[]>>;
  visitors: VisitorItem[];
  setVisitors: React.Dispatch<React.SetStateAction<VisitorItem[]>>;
  parking: ParkingSlotItem[];
  setParking: React.Dispatch<React.SetStateAction<ParkingSlotItem[]>>;
  facilities: FacilityBookingItem[];
  setFacilities: React.Dispatch<React.SetStateAction<FacilityBookingItem[]>>;
  assets: AssetItem[];
  setAssets: React.Dispatch<React.SetStateAction<AssetItem[]>>;
  inventory: InventoryItem[];
  setInventory: React.Dispatch<React.SetStateAction<InventoryItem[]>>;
  attendance: AttendanceItem[];
  setAttendance: React.Dispatch<React.SetStateAction<AttendanceItem[]>>;
  notices: NoticeItem[];
  setNotices: React.Dispatch<React.SetStateAction<NoticeItem[]>>;
  meetings: MeetingItem[];
  setMeetings: React.Dispatch<React.SetStateAction<MeetingItem[]>>;
  documents: DocumentItem[];
  setDocuments: React.Dispatch<React.SetStateAction<DocumentItem[]>>;
  users: UserRoleItem[];
  setUsers: React.Dispatch<React.SetStateAction<UserRoleItem[]>>;
  auditLogs: AuditLogItem[];
  addAuditLog: (action: string, module: string, details: string) => void;
}

const AppStateContext = createContext<AppStateContextValue | null>(null);

export function AppStateProvider({ children }: { children: React.ReactNode }) {
  const [financialYear, setFinancialYear] = useState("2026-27");
  const [societyProfile, setSocietyProfile] = useState<SocietyProfile>(INITIAL_SOCIETY_PROFILE);
  const [wings, setWings] = useState<WingItem[]>(INITIAL_WINGS);
  const [units, setUnits] = useState<UnitItem[]>(INITIAL_UNITS);
  const [members, setMembers] = useState<MemberItem[]>(INITIAL_MEMBERS);
  const [committee, setCommittee] = useState<CommitteeMemberItem[]>(INITIAL_COMMITTEE);
  const [staff, setStaff] = useState<StaffItem[]>(INITIAL_STAFF);
  const [vendors, setVendors] = useState<VendorItem[]>(INITIAL_VENDORS);
  const [chargeHeads, setChargeHeads] = useState<ChargeHeadItem[]>(INITIAL_CHARGE_HEADS);
  const [bills, setBills] = useState<BillRecord[]>(INITIAL_BILLS);
  const [payments, setPayments] = useState<PaymentRecord[]>(INITIAL_PAYMENTS);
  const [advanceCredits, setAdvanceCredits] = useState<AdvanceCreditRecord[]>(INITIAL_ADVANCE_CREDITS);
  const [ledgerEntries, setLedgerEntries] = useState<LedgerEntry[]>(INITIAL_LEDGER_ENTRIES);
  const [accounts, setAccounts] = useState<AccountItem[]>(INITIAL_ACCOUNTS);
  const [journalEntries, setJournalEntries] = useState<JournalEntryItem[]>(INITIAL_JOURNAL_ENTRIES);
  const [incomeExpenses, setIncomeExpenses] = useState<IncomeExpenseItem[]>(INITIAL_INCOME_EXPENSES);
  const [bankRecon, setBankRecon] = useState<BankReconciliationItem[]>(INITIAL_BANK_RECON);
  const [budgets, setBudgets] = useState<BudgetItem[]>(INITIAL_BUDGETS);
  const [complaints, setComplaints] = useState<ComplaintItem[]>(INITIAL_COMPLAINTS);
  const [visitors, setVisitors] = useState<VisitorItem[]>(INITIAL_VISITORS);
  const [parking, setParking] = useState<ParkingSlotItem[]>(INITIAL_PARKING);
  const [facilities, setFacilities] = useState<FacilityBookingItem[]>(INITIAL_FACILITIES);
  const [assets, setAssets] = useState<AssetItem[]>(INITIAL_ASSETS);
  const [inventory, setInventory] = useState<InventoryItem[]>(INITIAL_INVENTORY);
  const [attendance, setAttendance] = useState<AttendanceItem[]>(INITIAL_ATTENDANCE);
  const [notices, setNotices] = useState<NoticeItem[]>(INITIAL_NOTICES);
  const [meetings, setMeetings] = useState<MeetingItem[]>(INITIAL_MEETINGS);
  const [documents, setDocuments] = useState<DocumentItem[]>(INITIAL_DOCUMENTS);
  const [users, setUsers] = useState<UserRoleItem[]>(INITIAL_USERS);
  const [auditLogs, setAuditLogs] = useState<AuditLogItem[]>(INITIAL_AUDIT_LOGS);

  const addAuditLog = (action: string, module: string, details: string) => {
    const entry: AuditLogItem = {
      id: `al-${Date.now()}`,
      timestamp: new Date().toISOString().slice(0, 16).replace("T", " "),
      actor: "Arvind Kulkarni",
      action,
      module,
      details,
    };
    setAuditLogs((prev) => [entry, ...prev]);
  };

  return (
    <AppStateContext.Provider
      value={{
        financialYear,
        setFinancialYear,
        societyProfile,
        setSocietyProfile,
        wings,
        setWings,
        units,
        setUnits,
        members,
        setMembers,
        committee,
        setCommittee,
        staff,
        setStaff,
        vendors,
        setVendors,
        chargeHeads,
        setChargeHeads,
        bills,
        setBills,
        payments,
        setPayments,
        advanceCredits,
        setAdvanceCredits,
        ledgerEntries,
        setLedgerEntries,
        accounts,
        setAccounts,
        journalEntries,
        setJournalEntries,
        incomeExpenses,
        setIncomeExpenses,
        bankRecon,
        setBankRecon,
        budgets,
        setBudgets,
        complaints,
        setComplaints,
        visitors,
        setVisitors,
        parking,
        setParking,
        facilities,
        setFacilities,
        assets,
        setAssets,
        inventory,
        setInventory,
        attendance,
        setAttendance,
        notices,
        setNotices,
        meetings,
        setMeetings,
        documents,
        setDocuments,
        users,
        setUsers,
        auditLogs,
        addAuditLog,
      }}
    >
      {children}
    </AppStateContext.Provider>
  );
}

export function useAppState(): AppStateContextValue {
  const ctx = useContext(AppStateContext);
  if (!ctx) throw new Error("useAppState must be used within AppStateProvider");
  return ctx;
}
