import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  ArrowDownLeft,
  ArrowUpRight,
  BookOpen,
  CheckCircle2,
  Landmark,
  Plus,
  Scale,
  Wallet,
} from "lucide-react";
import {
  Card,
  DataTable,
  Modal,
  PageHeader,
  StatCard,
  StatusBadge,
  type TableColumn,
} from "../../components/common/UiPrimitives";
import { useToast } from "../../components/common/ToastContext";
import { useAppState } from "../../context/AppStateContext";
import type {
  AccountItem,
  BankReconciliationItem,
  BudgetItem,
  IncomeExpenseItem,
  JournalEntryItem,
} from "../../data/mock/financeData";
import { formatDateIN, formatINR } from "../../utils/format";

export function AccountingDashboardPage() {
  const { accounts, journalEntries, incomeExpenses, bankRecon } = useAppState();
  const navigate = useNavigate();

  const bankAsset = accounts
    .filter((a) => a.subGroup === "Bank & Cash")
    .reduce((s, a) => s + a.balance, 0);
  const totalIncome = incomeExpenses
    .filter((i) => i.type === "Income")
    .reduce((s, i) => s + i.amount, 0);
  const totalExpense = incomeExpenses
    .filter((i) => i.type === "Expense")
    .reduce((s, i) => s + i.amount, 0);
  const unmatchedBank = bankRecon.filter((b) => b.status === "Unmatched").length;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Accounting Dashboard"
        subtitle="Double-entry general ledger, cash & bank balances, and society fund overview (Demo Data)."
        actions={
          <>
            <button
              type="button"
              onClick={() => navigate("/accounting/journal")}
              className="px-3.5 py-2 text-sm font-medium rounded border border-outline-strong bg-surface-card hover:bg-surface-subtle"
            >
              Journal Entries
            </button>
            <button
              type="button"
              onClick={() => navigate("/accounting/bank-reconciliation")}
              className="px-4 py-2 text-sm font-medium rounded bg-primary text-white hover:bg-on-primary-container"
            >
              Bank Reconciliation
            </button>
          </>
        }
      />

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          label="Cash & Bank Balance"
          value={formatINR(bankAsset)}
          subtext="SBI + HDFC + Petty Cash"
          icon={<Landmark className="w-5 h-5" />}
          tone="primary"
          onClick={() => navigate("/accounting/cash-bank")}
        />
        <StatCard
          label="Recorded Income (Period)"
          value={formatINR(totalIncome)}
          subtext="Non-maintenance & interest"
          icon={<ArrowDownLeft className="w-5 h-5" />}
          tone="success"
          onClick={() => navigate("/accounting/income")}
        />
        <StatCard
          label="Recorded Expenses (Period)"
          value={formatINR(totalExpense)}
          subtext="Vendor & utility payouts"
          icon={<ArrowUpRight className="w-5 h-5" />}
          tone="warning"
          onClick={() => navigate("/accounting/expenses")}
        />
        <StatCard
          label="Unmatched Bank Items"
          value={String(unmatchedBank)}
          subtext={`${journalEntries.length} posted vouchers`}
          icon={<Scale className="w-5 h-5" />}
          tone={unmatchedBank > 0 ? "danger" : "success"}
          onClick={() => navigate("/accounting/bank-reconciliation")}
        />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card
          title="Recent Journal Vouchers"
          headerAction={
            <button
              type="button"
              onClick={() => navigate("/accounting/journal")}
              className="text-xs font-medium text-primary hover:underline"
            >
              Open Journal →
            </button>
          }
        >
          <div className="divide-y divide-outline text-sm">
            {journalEntries.slice(0, 5).map((j) => (
              <div key={j.id} className="py-2.5 flex items-center justify-between gap-3">
                <div>
                  <div className="font-medium text-on-surface">{j.narration}</div>
                  <div className="text-xs text-text-secondary">
                    <span className="font-mono">{j.voucherNo}</span> · {formatDateIN(j.date)} · {j.debitAccount} → {j.creditAccount}
                  </div>
                </div>
                <div className="text-right">
                  <div className="tabular-nums font-semibold">{formatINR(j.amount)}</div>
                  <StatusBadge label={j.status} tone={j.status === "Posted" ? "success" : "warning"} />
                </div>
              </div>
            ))}
          </div>
        </Card>

        <Card
          title="Key Ledger Heads"
          headerAction={
            <button
              type="button"
              onClick={() => navigate("/accounting/coa")}
              className="text-xs font-medium text-primary hover:underline"
            >
              Chart of Accounts →
            </button>
          }
        >
          <div className="divide-y divide-outline text-sm">
            {accounts.slice(0, 6).map((a) => (
              <div key={a.id} className="py-2.5 flex items-center justify-between gap-3">
                <div>
                  <div className="font-medium">{a.name}</div>
                  <div className="text-xs text-text-secondary">
                    <span className="font-mono">{a.code}</span> · {a.group} · {a.subGroup}
                  </div>
                </div>
                <div className="tabular-nums font-semibold">{formatINR(a.balance)}</div>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </div>
  );
}

export function ChartOfAccountsPage() {
  const { accounts, setAccounts, addAuditLog } = useAppState();
  const { showToast } = useToast();
  const [groupFilter, setGroupFilter] = useState("All");
  const [openAdd, setOpenAdd] = useState(false);
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [group, setGroup] = useState<AccountItem["group"]>("Expense");
  const [subGroup, setSubGroup] = useState("Operating Expenses");

  const filtered = useMemo(
    () => (groupFilter === "All" ? accounts : accounts.filter((a) => a.group === groupFilter)),
    [accounts, groupFilter]
  );

  const handleAdd = (e: React.FormEvent) => {
    e.preventDefault();
    if (!code.trim() || !name.trim()) return;
    setAccounts((prev) => [
      ...prev,
      { id: `acc-${Date.now()}`, code: code.trim(), name: name.trim(), group, subGroup, balance: 0 },
    ]);
    addAuditLog("Created Account", "Chart of Accounts", `Added ${code.trim()} - ${name.trim()}`);
    showToast(`Ledger account ${name.trim()} created.`, "success");
    setCode("");
    setName("");
    setOpenAdd(false);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Chart of Accounts"
        subtitle="Structured Indian Co-operative Housing Society ledger hierarchy."
        actions={
          <button
            type="button"
            onClick={() => setOpenAdd(true)}
            className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium rounded bg-primary text-white hover:bg-on-primary-container"
          >
            <Plus className="w-4 h-4" />
            Add Account Head
          </button>
        }
      />

      <DataTable
        data={filtered}
        rowKey={(r) => r.id}
        searchPlaceholder="Search code, account name or sub-group..."
        searchFilter={(r, q) =>
          r.code.toLowerCase().includes(q) ||
          r.name.toLowerCase().includes(q) ||
          r.subGroup.toLowerCase().includes(q)
        }
        filterSlot={
          <select
            value={groupFilter}
            onChange={(e) => setGroupFilter(e.target.value)}
            className="px-3 py-1.5 text-sm rounded border border-outline bg-surface-card"
            aria-label="Filter by account group"
          >
            <option value="All">All Groups</option>
            <option value="Asset">Asset</option>
            <option value="Liability">Liability</option>
            <option value="Income">Income</option>
            <option value="Expense">Expense</option>
          </select>
        }
        columns={[
          { key: "code", header: "Code", sortValue: (r) => r.code, render: (r) => <span className="font-mono text-xs font-semibold text-primary">{r.code}</span> },
          { key: "name", header: "Account Name", sortValue: (r) => r.name, render: (r) => <span className="font-medium">{r.name}</span> },
          { key: "group", header: "Group", sortValue: (r) => r.group, render: (r) => <StatusBadge label={r.group} tone="neutral" /> },
          { key: "subGroup", header: "Sub-Group", render: (r) => <span className="text-xs text-on-surface-variant">{r.subGroup}</span> },
          { key: "balance", header: "Balance", align: "right", sortValue: (r) => r.balance, render: (r) => <span className="tabular-nums font-semibold">{formatINR(r.balance)}</span> },
        ]}
      />

      <Modal open={openAdd} onClose={() => setOpenAdd(false)} title="Add Ledger Account" maxWidth="max-w-md">
        <form onSubmit={handleAdd} className="space-y-4 text-sm">
          <div>
            <label className="block text-xs font-medium text-on-surface-variant mb-1">Account Code</label>
            <input type="text" value={code} onChange={(e) => setCode(e.target.value)} placeholder="e.g. 5040" className="w-full px-3 py-2 rounded border border-outline bg-surface-card" required />
          </div>
          <div>
            <label className="block text-xs font-medium text-on-surface-variant mb-1">Account Name</label>
            <input type="text" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Garden Maintenance" className="w-full px-3 py-2 rounded border border-outline bg-surface-card" required />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Group</label>
              <select value={group} onChange={(e) => setGroup(e.target.value as AccountItem["group"])} className="w-full px-3 py-2 rounded border border-outline bg-surface-card">
                <option value="Asset">Asset</option>
                <option value="Liability">Liability</option>
                <option value="Income">Income</option>
                <option value="Expense">Expense</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Sub-Group</label>
              <input type="text" value={subGroup} onChange={(e) => setSubGroup(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card" required />
            </div>
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setOpenAdd(false)} className="px-3.5 py-2 text-xs rounded border border-outline-strong bg-surface-card">Cancel</button>
            <button type="submit" className="px-4 py-2 text-xs font-medium rounded bg-primary text-white">Save Account</button>
          </div>
        </form>
      </Modal>
    </div>
  );
}

export function JournalEntriesPage() {
  const { journalEntries, setJournalEntries, accounts, addAuditLog } = useAppState();
  const { showToast } = useToast();
  const [openModal, setOpenModal] = useState(false);
  const [date, setDate] = useState("2026-12-27");
  const [debitAccount, setDebitAccount] = useState(accounts[0]?.name ?? "");
  const [creditAccount, setCreditAccount] = useState(accounts[1]?.name ?? "");
  const [amount, setAmount] = useState("");
  const [narration, setNarration] = useState("");

  const handleCreate = (e: React.FormEvent) => {
    e.preventDefault();
    const amt = Number(amount) || 0;
    if (amt <= 0 || !narration.trim() || debitAccount === creditAccount) {
      showToast("Enter valid amount, narration, and distinct Debit/Credit accounts.", "error");
      return;
    }
    const voucherNo = `JV-2026-${String(journalEntries.length + 401)}`;
    const next: JournalEntryItem = {
      id: `jv-${Date.now()}`,
      voucherNo,
      date,
      narration: narration.trim(),
      debitAccount,
      creditAccount,
      amount: amt,
      status: "Posted",
    };
    setJournalEntries((prev) => [next, ...prev]);
    addAuditLog("Posted Journal Entry", "Accounting", `Posted ${voucherNo} for ${formatINR(amt)}`);
    showToast(`Journal voucher ${voucherNo} posted (Demo).`, "success");
    setAmount("");
    setNarration("");
    setOpenModal(false);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Journal Entries"
        subtitle="Double-entry adjustment, accrual, and transfer vouchers."
        actions={
          <button
            type="button"
            onClick={() => setOpenModal(true)}
            className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium rounded bg-primary text-white hover:bg-on-primary-container"
          >
            <Plus className="w-4 h-4" />
            New Journal Voucher
          </button>
        }
      />

      <DataTable
        data={journalEntries}
        rowKey={(r) => r.id}
        searchPlaceholder="Search voucher no, narration or account..."
        searchFilter={(r, q) =>
          r.voucherNo.toLowerCase().includes(q) ||
          r.narration.toLowerCase().includes(q) ||
          r.debitAccount.toLowerCase().includes(q) ||
          r.creditAccount.toLowerCase().includes(q)
        }
        columns={[
          { key: "voucherNo", header: "Voucher No", sortValue: (r) => r.voucherNo, render: (r) => <span className="font-mono text-xs font-semibold text-primary">{r.voucherNo}</span> },
          { key: "date", header: "Date", sortValue: (r) => r.date, render: (r) => <span className="text-xs">{formatDateIN(r.date)}</span> },
          { key: "narration", header: "Narration", render: (r) => <span className="font-medium">{r.narration}</span> },
          { key: "debit", header: "Debit A/c", render: (r) => <span className="text-xs">{r.debitAccount}</span> },
          { key: "credit", header: "Credit A/c", render: (r) => <span className="text-xs">{r.creditAccount}</span> },
          { key: "amount", header: "Amount", align: "right", sortValue: (r) => r.amount, render: (r) => <span className="tabular-nums font-semibold">{formatINR(r.amount)}</span> },
          { key: "status", header: "Status", render: (r) => <StatusBadge label={r.status} tone={r.status === "Posted" ? "success" : "warning"} dot /> },
        ]}
      />

      <Modal open={openModal} onClose={() => setOpenModal(false)} title="Create Journal Voucher" maxWidth="max-w-lg">
        <form onSubmit={handleCreate} className="space-y-4 text-sm">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Voucher Date</label>
              <input type="date" value={date} onChange={(e) => setDate(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card" required />
            </div>
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Amount (₹)</label>
              <input type="number" min={1} value={amount} onChange={(e) => setAmount(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card tabular-nums" required />
            </div>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Debit Account</label>
              <select value={debitAccount} onChange={(e) => setDebitAccount(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card">
                {accounts.map((a) => <option key={a.id} value={a.name}>{a.code} — {a.name}</option>)}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Credit Account</label>
              <select value={creditAccount} onChange={(e) => setCreditAccount(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card">
                {accounts.map((a) => <option key={a.id} value={a.name}>{a.code} — {a.name}</option>)}
              </select>
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium text-on-surface-variant mb-1">Narration</label>
            <input type="text" value={narration} onChange={(e) => setNarration(e.target.value)} placeholder="Being..." className="w-full px-3 py-2 rounded border border-outline bg-surface-card" required />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setOpenModal(false)} className="px-3.5 py-2 text-xs rounded border border-outline-strong bg-surface-card">Cancel</button>
            <button type="submit" className="px-4 py-2 text-xs font-medium rounded bg-primary text-white">Post Voucher</button>
          </div>
        </form>
      </Modal>
    </div>
  );
}

function IncomeExpenseView({ entryType }: { entryType: "Income" | "Expense" }) {
  const { incomeExpenses, setIncomeExpenses, addAuditLog } = useAppState();
  const { showToast } = useToast();
  const [openAdd, setOpenAdd] = useState(false);
  const [category, setCategory] = useState(entryType === "Income" ? "Clubhouse Booking" : "Electricity & Common Area");
  const [party, setParty] = useState("");
  const [mode, setMode] = useState("NEFT");
  const [amount, setAmount] = useState("");

  const rows = useMemo(() => incomeExpenses.filter((r) => r.type === entryType), [incomeExpenses, entryType]);
  const total = rows.reduce((s, r) => s + r.amount, 0);

  const handleAdd = (e: React.FormEvent) => {
    e.preventDefault();
    const amt = Number(amount) || 0;
    if (amt <= 0 || !party.trim()) return;
    const item: IncomeExpenseItem = {
      id: `ie-${Date.now()}`,
      date: "2026-12-27",
      type: entryType,
      category,
      party: party.trim(),
      mode,
      amount: amt,
      status: "Cleared",
    };
    setIncomeExpenses((prev) => [item, ...prev]);
    addAuditLog(`Recorded ${entryType}`, "Accounting", `${category} (${party.trim()}): ${formatINR(amt)}`);
    showToast(`${entryType} entry recorded (${formatINR(amt)}).`, "success");
    setParty("");
    setAmount("");
    setOpenAdd(false);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title={`${entryType} Management`}
        subtitle={
          entryType === "Income"
            ? "Non-maintenance society income: clubhouse rentals, NOC fees, FD interest."
            : "Society operating expenses: vendor bills, utilities, security, AMC payouts."
        }
        actions={
          <button
            type="button"
            onClick={() => setOpenAdd(true)}
            className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium rounded bg-primary text-white hover:bg-on-primary-container"
          >
            <Plus className="w-4 h-4" />
            Record {entryType}
          </button>
        }
      />

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <StatCard
          label={`Total ${entryType} (Shown)`}
          value={formatINR(total)}
          subtext={`${rows.length} entries`}
          icon={<Wallet className="w-5 h-5" />}
          tone={entryType === "Income" ? "success" : "warning"}
        />
        <StatCard
          label="Pending Clearance"
          value={String(rows.filter((r) => r.status === "Pending").length)}
          subtext="Awaiting bank confirmation"
          icon={<CheckCircle2 className="w-5 h-5" />}
          tone="primary"
        />
      </div>

      <DataTable
        data={rows}
        rowKey={(r) => r.id}
        searchPlaceholder={`Search ${entryType.toLowerCase()} category or party...`}
        searchFilter={(r, q) =>
          r.category.toLowerCase().includes(q) || r.party.toLowerCase().includes(q)
        }
        columns={[
          { key: "date", header: "Date", sortValue: (r) => r.date, render: (r) => <span className="text-xs">{formatDateIN(r.date)}</span> },
          { key: "category", header: "Category", render: (r) => <span className="font-medium">{r.category}</span> },
          { key: "party", header: entryType === "Income" ? "Received From" : "Paid To", render: (r) => r.party },
          { key: "mode", header: "Mode", render: (r) => <span className="text-xs">{r.mode}</span> },
          { key: "amount", header: "Amount", align: "right", sortValue: (r) => r.amount, render: (r) => <span className="tabular-nums font-semibold">{formatINR(r.amount)}</span> },
          { key: "status", header: "Status", render: (r) => <StatusBadge label={r.status} tone={r.status === "Cleared" ? "success" : "warning"} dot /> },
        ]}
      />

      <Modal open={openAdd} onClose={() => setOpenAdd(false)} title={`Record ${entryType}`} maxWidth="max-w-md">
        <form onSubmit={handleAdd} className="space-y-4 text-sm">
          <div>
            <label className="block text-xs font-medium text-on-surface-variant mb-1">Category</label>
            <input type="text" value={category} onChange={(e) => setCategory(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card" required />
          </div>
          <div>
            <label className="block text-xs font-medium text-on-surface-variant mb-1">{entryType === "Income" ? "Payer" : "Vendor / Payee"}</label>
            <input type="text" value={party} onChange={(e) => setParty(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card" required />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Mode</label>
              <select value={mode} onChange={(e) => setMode(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card">
                <option value="NEFT">NEFT</option>
                <option value="UPI">UPI</option>
                <option value="Cheque">Cheque</option>
                <option value="Cash">Cash</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Amount (₹)</label>
              <input type="number" min={1} value={amount} onChange={(e) => setAmount(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card tabular-nums" required />
            </div>
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setOpenAdd(false)} className="px-3.5 py-2 text-xs rounded border border-outline-strong bg-surface-card">Cancel</button>
            <button type="submit" className="px-4 py-2 text-xs font-medium rounded bg-primary text-white">Save Entry</button>
          </div>
        </form>
      </Modal>
    </div>
  );
}

export function IncomeManagementPage() {
  return <IncomeExpenseView entryType="Income" />;
}

export function ExpenseManagementPage() {
  return <IncomeExpenseView entryType="Expense" />;
}

export function GeneralLedgerPage() {
  const { accounts, journalEntries } = useAppState();
  const [selectedAcc, setSelectedAcc] = useState("All");

  const entries = useMemo(
    () =>
      selectedAcc === "All"
        ? journalEntries
        : journalEntries.filter((j) => j.debitAccount === selectedAcc || j.creditAccount === selectedAcc),
    [journalEntries, selectedAcc]
  );

  return (
    <div className="space-y-6">
      <PageHeader
        title="General Ledger"
        subtitle="Account-wise double-entry postings across society ledger heads."
      />
      <DataTable
        data={entries}
        rowKey={(r) => r.id}
        searchPlaceholder="Search narration or voucher..."
        searchFilter={(r, q) =>
          r.narration.toLowerCase().includes(q) || r.voucherNo.toLowerCase().includes(q)
        }
        filterSlot={
          <select
            value={selectedAcc}
            onChange={(e) => setSelectedAcc(e.target.value)}
            className="px-3 py-1.5 text-sm rounded border border-outline bg-surface-card"
            aria-label="Filter by ledger account"
          >
            <option value="All">All Ledger Heads</option>
            {accounts.map((a) => (
              <option key={a.id} value={a.name}>
                {a.code} — {a.name}
              </option>
            ))}
          </select>
        }
        columns={[
          { key: "date", header: "Date", render: (r) => <span className="text-xs">{formatDateIN(r.date)}</span> },
          { key: "voucher", header: "Voucher", render: (r) => <span className="font-mono text-xs text-primary">{r.voucherNo}</span> },
          { key: "narration", header: "Narration", render: (r) => r.narration },
          { key: "dr", header: "Dr Account", render: (r) => <span className="text-xs">{r.debitAccount}</span> },
          { key: "cr", header: "Cr Account", render: (r) => <span className="text-xs">{r.creditAccount}</span> },
          { key: "amt", header: "Amount", align: "right", render: (r) => <span className="tabular-nums font-semibold">{formatINR(r.amount)}</span> },
        ]}
      />
    </div>
  );
}

export function CashBankPage() {
  const { accounts } = useAppState();
  const bankCash = accounts.filter((a) => a.subGroup === "Bank & Cash");
  const total = bankCash.reduce((s, a) => s + a.balance, 0);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Cash & Bank Accounts"
        subtitle="Real-time society bank accounts, fixed deposits, and petty cash balances."
      />
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {bankCash.map((acc) => (
          <StatCard
            key={acc.id}
            label={`${acc.code} · ${acc.name}`}
            value={formatINR(acc.balance)}
            subtext="Active society account"
            icon={<Landmark className="w-5 h-5" />}
            tone="primary"
          />
        ))}
      </div>
      <Card title="Liquidity Summary">
        <div className="flex items-center justify-between text-sm">
          <span className="text-on-surface-variant">Combined Cash & Bank Liquidity</span>
          <span className="text-xl font-bold tabular-nums text-primary">{formatINR(total)}</span>
        </div>
      </Card>
    </div>
  );
}

export function BankReconciliationPage() {
  const { bankRecon, setBankRecon, addAuditLog } = useAppState();
  const { showToast } = useToast();

  const toggleMatch = (item: BankReconciliationItem) => {
    const nextStatus = item.status === "Matched" ? "Unmatched" : "Matched";
    setBankRecon((prev) => prev.map((b) => (b.id === item.id ? { ...b, status: nextStatus } : b)));
    addAuditLog("Bank Reconciliation", "Accounting", `Marked ${item.bankParticulars} as ${nextStatus}`);
    showToast(`Statement item marked ${nextStatus}.`, "success");
  };

  const columns: TableColumn<BankReconciliationItem>[] = [
    { key: "date", header: "Date", sortValue: (r) => r.date, render: (r) => <span className="text-xs">{formatDateIN(r.date)}</span> },
    { key: "bank", header: "Bank Statement Particulars", render: (r) => <span className="font-medium">{r.bankParticulars}</span> },
    { key: "bookRef", header: "Book Reference", render: (r) => <span className="font-mono text-xs text-primary">{r.bookRef}</span> },
    { key: "type", header: "Type", render: (r) => <StatusBadge label={r.type} tone={r.type === "Credit" ? "success" : "warning"} /> },
    { key: "amount", header: "Amount", align: "right", sortValue: (r) => r.amount, render: (r) => <span className="tabular-nums font-semibold">{formatINR(r.amount)}</span> },
    { key: "status", header: "Status", render: (r) => <StatusBadge label={r.status} tone={r.status === "Matched" ? "success" : "danger"} dot /> },
    {
      key: "action",
      header: "Action",
      align: "right",
      render: (r) => (
        <button
          type="button"
          onClick={() => toggleMatch(r)}
          className="px-3 py-1 text-xs rounded border border-outline bg-surface-card hover:bg-surface-subtle"
        >
          {r.status === "Matched" ? "Unmatch" : "Match Entry"}
        </button>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Bank Reconciliation (BRS)"
        subtitle="Match bank statement credits and debits against recorded society receipts and vouchers."
      />
      <DataTable
        data={bankRecon}
        columns={columns}
        rowKey={(r) => r.id}
        searchPlaceholder="Search particulars or book ref..."
        searchFilter={(r, q) =>
          r.bankParticulars.toLowerCase().includes(q) || r.bookRef.toLowerCase().includes(q)
        }
      />
    </div>
  );
}

export function BudgetsPage() {
  const { budgets } = useAppState();
  const totalBudget = budgets.reduce((s, b) => s + b.annualBudget, 0);
  const totalActual = budgets.reduce((s, b) => s + b.actualYtd, 0);

  const columns: TableColumn<BudgetItem>[] = [
    { key: "head", header: "Budget Head", render: (r) => <span className="font-medium">{r.head}</span> },
    { key: "annual", header: "Annual Budget", align: "right", render: (r) => <span className="tabular-nums">{formatINR(r.annualBudget)}</span> },
    { key: "actual", header: "Actual YTD", align: "right", render: (r) => <span className="tabular-nums">{formatINR(r.actualYtd)}</span> },
    {
      key: "variance",
      header: "Remaining",
      align: "right",
      render: (r) => (
        <span className="tabular-nums font-semibold text-success">{formatINR(r.variance)}</span>
      ),
    },
    {
      key: "util",
      header: "Utilization",
      render: (r) => {
        const pct = Math.min(100, Math.round((r.actualYtd / Math.max(1, r.annualBudget)) * 100));
        return (
          <div className="flex items-center gap-2 min-w-[120px]">
            <div className="flex-1 h-2 rounded-full bg-surface-subtle overflow-hidden">
              <div className="h-full bg-primary rounded-full" style={{ width: `${pct}%` }} />
            </div>
            <span className="text-xs tabular-nums">{pct}%</span>
          </div>
        );
      },
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Annual Budgets (FY 2026–27)"
        subtitle="Approved AGM budget vs Year-To-Date actual expenditure."
      />
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <StatCard label="Total Annual Budget" value={formatINR(totalBudget)} icon={<BookOpen className="w-5 h-5" />} tone="primary" />
        <StatCard label="Spent YTD" value={formatINR(totalActual)} icon={<Wallet className="w-5 h-5" />} tone="secondary" />
        <StatCard label="Remaining Allocation" value={formatINR(totalBudget - totalActual)} icon={<Scale className="w-5 h-5" />} tone="success" />
      </div>
      <DataTable data={budgets} columns={columns} rowKey={(r) => r.id} />
    </div>
  );
}
