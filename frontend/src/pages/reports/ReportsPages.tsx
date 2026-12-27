import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Download, FileSpreadsheet, FileText, Filter, Printer } from "lucide-react";
import { Card, PageHeader, StatCard, StatusBadge } from "../../components/common/UiPrimitives";
import { useToast } from "../../components/common/ToastContext";
import { useAppState } from "../../context/AppStateContext";
import { formatDateIN, formatINR } from "../../utils/format";

function ReportToolbar({ title }: { title: string }) {
  const { showToast } = useToast();
  const [period, setPeriod] = useState("FY 2026-27 (YTD)");

  return (
    <div className="flex flex-wrap items-center justify-between gap-3 p-3 rounded-md bg-surface-subtle/60 border border-outline">
      <div className="flex items-center gap-2 text-xs">
        <Filter className="w-4 h-4 text-primary" />
        <span className="font-medium">Reporting Period:</span>
        <select
          value={period}
          onChange={(e) => setPeriod(e.target.value)}
          className="px-2.5 py-1 rounded border border-outline bg-surface-card text-xs"
          aria-label="Reporting period"
        >
          <option>FY 2026-27 (YTD)</option>
          <option>Q3 FY 2026-27</option>
          <option>December 2026</option>
        </select>
      </div>
      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={() => showToast(`Exported ${title} to Excel (Demo).`, "info")}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded border border-outline-strong bg-surface-card hover:bg-surface-subtle"
        >
          <FileSpreadsheet className="w-3.5 h-3.5 text-secondary-dark" />
          Export XLSX
        </button>
        <button
          type="button"
          onClick={() => showToast(`Prepared ${title} print view (Demo).`, "info")}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded bg-primary text-white hover:bg-on-primary-container"
        >
          <Printer className="w-3.5 h-3.5" />
          Print / Save
        </button>
      </div>
    </div>
  );
}

export function ReportsDashboardPage() {
  const navigate = useNavigate();
  const reportCards = [
    { title: "Trial Balance", desc: "Debit & Credit balances across all ledger heads.", path: "/reports/trial-balance" },
    { title: "Balance Sheet", desc: "Society Funds, Liabilities, Assets & Fixed Deposits.", path: "/reports/balance-sheet" },
    { title: "Income & Expenditure", desc: "Surplus / Deficit statement for AGM filing.", path: "/reports/income-expenditure" },
    { title: "Receipts & Payments", desc: "Cash-basis inflow and outflow summary.", path: "/reports/receipts-payments" },
    { title: "Cash Book", desc: "Chronological petty cash transactions.", path: "/reports/cash-book" },
    { title: "Bank Book", desc: "SBI & HDFC society bank ledger.", path: "/reports/bank-book" },
    { title: "Collection Reports", desc: "Monthly maintenance collection efficiency.", path: "/reports/collection" },
    { title: "Expense Reports", desc: "Vendor and utility spend breakdown.", path: "/reports/expense" },
    { title: "Outstanding Reports", desc: "Ageing analysis of unpaid dues.", path: "/reports/outstanding" },
    { title: "Member Ledger Reports", desc: "Unit-wise statement for statutory audit.", path: "/reports/member-ledger" },
    { title: "Audit Reports", desc: "Co-operative Registrar statutory schedules.", path: "/reports/audit" },
    { title: "Custom Reports", desc: "Build filtered financial extracts.", path: "/reports/custom" },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Financial Reports Center"
        subtitle="Statutory co-operative housing society statements and management reports (Demo Data)."
      />
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {reportCards.map((rc) => (
          <button
            key={rc.path}
            type="button"
            onClick={() => navigate(rc.path)}
            className="text-left p-4 rounded-md bg-surface-card border border-outline hover:border-primary hover:bg-surface-subtle/40 transition-colors flex items-start gap-3"
          >
            <div className="w-9 h-9 rounded-md bg-primary-container text-primary flex items-center justify-center shrink-0">
              <FileText className="w-4 h-4" />
            </div>
            <div>
              <div className="font-semibold text-sm text-on-surface">{rc.title}</div>
              <div className="text-xs text-on-surface-variant mt-0.5">{rc.desc}</div>
            </div>
          </button>
        ))}
      </div>
    </div>
  );
}

export function TrialBalancePage() {
  const { accounts } = useAppState();
  const rows = accounts.map((a) => ({
    ...a,
    debit: a.group === "Asset" || a.group === "Expense" ? a.balance : 0,
    credit: a.group === "Liability" || a.group === "Income" ? a.balance : 0,
  }));
  const totalDr = rows.reduce((s, r) => s + r.debit, 0);
  const totalCr = rows.reduce((s, r) => s + r.credit, 0);

  return (
    <div className="space-y-5">
      <PageHeader title="Trial Balance" subtitle="As of 27 Dec 2026 (Demo Statement)" />
      <ReportToolbar title="Trial Balance" />
      <Card>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-outline text-xs uppercase text-text-secondary bg-surface-subtle/60">
                <th className="px-3 py-2 text-left">Code</th>
                <th className="px-3 py-2 text-left">Account Head</th>
                <th className="px-3 py-2 text-left">Group</th>
                <th className="px-3 py-2 text-right">Debit (₹)</th>
                <th className="px-3 py-2 text-right">Credit (₹)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-outline">
              {rows.map((r) => (
                <tr key={r.id}>
                  <td className="px-3 py-2 font-mono text-xs text-primary">{r.code}</td>
                  <td className="px-3 py-2 font-medium">{r.name}</td>
                  <td className="px-3 py-2 text-xs text-on-surface-variant">{r.group}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{r.debit > 0 ? formatINR(r.debit) : "—"}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{r.credit > 0 ? formatINR(r.credit) : "—"}</td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr className="border-t-2 border-outline-strong font-bold bg-surface-subtle/60">
                <td colSpan={3} className="px-3 py-2.5">Total</td>
                <td className="px-3 py-2.5 text-right tabular-nums">{formatINR(totalDr)}</td>
                <td className="px-3 py-2.5 text-right tabular-nums">{formatINR(totalCr)}</td>
              </tr>
            </tfoot>
          </table>
        </div>
      </Card>
    </div>
  );
}

export function BalanceSheetPage() {
  const { accounts } = useAppState();
  const liabilities = accounts.filter((a) => a.group === "Liability");
  const assets = accounts.filter((a) => a.group === "Asset");
  const totalL = liabilities.reduce((s, a) => s + a.balance, 0);
  const totalA = assets.reduce((s, a) => s + a.balance, 0);

  return (
    <div className="space-y-5">
      <PageHeader title="Balance Sheet" subtitle="Greenfield Residency CHS Ltd. · Statutory Format (Demo)" />
      <ReportToolbar title="Balance Sheet" />
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card title="Funds & Liabilities">
          <div className="divide-y divide-outline text-sm">
            {liabilities.map((l) => (
              <div key={l.id} className="py-2.5 flex justify-between">
                <span>{l.name}</span>
                <span className="tabular-nums font-semibold">{formatINR(l.balance)}</span>
              </div>
            ))}
            <div className="pt-3 flex justify-between font-bold text-primary">
              <span>Total Liabilities</span>
              <span className="tabular-nums">{formatINR(totalL)}</span>
            </div>
          </div>
        </Card>
        <Card title="Assets & Receivables">
          <div className="divide-y divide-outline text-sm">
            {assets.map((a) => (
              <div key={a.id} className="py-2.5 flex justify-between">
                <span>{a.name}</span>
                <span className="tabular-nums font-semibold">{formatINR(a.balance)}</span>
              </div>
            ))}
            <div className="pt-3 flex justify-between font-bold text-primary">
              <span>Total Assets</span>
              <span className="tabular-nums">{formatINR(totalA)}</span>
            </div>
          </div>
        </Card>
      </div>
    </div>
  );
}

export function IncomeExpenditurePage() {
  const { accounts } = useAppState();
  const incomes = accounts.filter((a) => a.group === "Income");
  const expenses = accounts.filter((a) => a.group === "Expense");
  const incTotal = incomes.reduce((s, a) => s + a.balance, 0);
  const expTotal = expenses.reduce((s, a) => s + a.balance, 0);

  return (
    <div className="space-y-5">
      <PageHeader title="Income & Expenditure Account" subtitle="For FY 2026–27 (Demo Data)" />
      <ReportToolbar title="Income & Expenditure" />
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card title="Expenditure">
          <div className="divide-y divide-outline text-sm">
            {expenses.map((e) => (
              <div key={e.id} className="py-2.5 flex justify-between">
                <span>{e.name}</span>
                <span className="tabular-nums font-semibold">{formatINR(e.balance)}</span>
              </div>
            ))}
            <div className="pt-3 flex justify-between font-bold">
              <span>Total Expenditure</span>
              <span className="tabular-nums">{formatINR(expTotal)}</span>
            </div>
          </div>
        </Card>
        <Card title="Income">
          <div className="divide-y divide-outline text-sm">
            {incomes.map((i) => (
              <div key={i.id} className="py-2.5 flex justify-between">
                <span>{i.name}</span>
                <span className="tabular-nums font-semibold">{formatINR(i.balance)}</span>
              </div>
            ))}
            <div className="pt-3 flex justify-between font-bold text-success">
              <span>Total Income (Surplus: {formatINR(incTotal - expTotal)})</span>
              <span className="tabular-nums">{formatINR(incTotal)}</span>
            </div>
          </div>
        </Card>
      </div>
    </div>
  );
}

export function ReceiptsPaymentsPage() {
  const { payments, incomeExpenses } = useAppState();
  const totalRec = payments.filter((p) => p.status !== "Reversed").reduce((s, p) => s + p.amount, 0);
  const totalPay = incomeExpenses.filter((i) => i.type === "Expense").reduce((s, i) => s + i.amount, 0);

  return (
    <div className="space-y-5">
      <PageHeader title="Receipts & Payments Summary" subtitle="Cash & bank inflow vs vendor/utility outflow." />
      <ReportToolbar title="Receipts & Payments" />
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <StatCard label="Member Receipts" value={formatINR(totalRec)} tone="success" />
        <StatCard label="Operating Payments" value={formatINR(totalPay)} tone="warning" />
        <StatCard label="Net Cash Movement" value={formatINR(totalRec - totalPay)} tone="primary" />
      </div>
    </div>
  );
}

export function CashBookPage() {
  const { incomeExpenses } = useAppState();
  const cashRows = incomeExpenses.filter((i) => i.mode === "Cash");

  return (
    <div className="space-y-5">
      <PageHeader title="Cash Book" subtitle="Petty cash inflows and vouchers." />
      <ReportToolbar title="Cash Book" />
      <Card>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-outline text-xs uppercase text-text-secondary bg-surface-subtle/60">
                <th className="px-3 py-2 text-left">Date</th>
                <th className="px-3 py-2 text-left">Particulars</th>
                <th className="px-3 py-2 text-left">Party</th>
                <th className="px-3 py-2 text-right">Amount</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-outline">
              {cashRows.length === 0 ? (
                <tr>
                  <td colSpan={4} className="px-3 py-6 text-center text-on-surface-variant">No cash transactions in selected period.</td>
                </tr>
              ) : (
                cashRows.map((c) => (
                  <tr key={c.id}>
                    <td className="px-3 py-2 text-xs">{formatDateIN(c.date)}</td>
                    <td className="px-3 py-2 font-medium">{c.category}</td>
                    <td className="px-3 py-2 text-on-surface-variant">{c.party}</td>
                    <td className="px-3 py-2 text-right tabular-nums font-semibold">{formatINR(c.amount)}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

export function BankBookPage() {
  const { bankRecon } = useAppState();
  return (
    <div className="space-y-5">
      <PageHeader title="Bank Book" subtitle="Society primary bank ledger entries." />
      <ReportToolbar title="Bank Book" />
      <Card>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-outline text-xs uppercase text-text-secondary bg-surface-subtle/60">
                <th className="px-3 py-2 text-left">Date</th>
                <th className="px-3 py-2 text-left">Particulars</th>
                <th className="px-3 py-2 text-left">Ref</th>
                <th className="px-3 py-2 text-left">Type</th>
                <th className="px-3 py-2 text-right">Amount</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-outline">
              {bankRecon.map((b) => (
                <tr key={b.id}>
                  <td className="px-3 py-2 text-xs">{formatDateIN(b.date)}</td>
                  <td className="px-3 py-2 font-medium">{b.bankParticulars}</td>
                  <td className="px-3 py-2 font-mono text-xs text-primary">{b.bookRef}</td>
                  <td className="px-3 py-2"><StatusBadge label={b.type} tone={b.type === "Credit" ? "success" : "warning"} /></td>
                  <td className="px-3 py-2 text-right tabular-nums font-semibold">{formatINR(b.amount)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

export function CollectionReportsPage() {
  const { bills } = useAppState();
  const billed = bills.reduce((s, b) => s + b.totalPayable, 0);
  const collected = bills.reduce((s, b) => s + b.paidAmount, 0);
  const efficiency = billed > 0 ? Math.round((collected / billed) * 100) : 0;

  return (
    <div className="space-y-5">
      <PageHeader title="Collection Reports" subtitle="Billing vs collection efficiency report." />
      <ReportToolbar title="Collection Report" />
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <StatCard label="Total Billed" value={formatINR(billed)} tone="primary" />
        <StatCard label="Total Collected" value={formatINR(collected)} tone="success" />
        <StatCard label="Collection Efficiency" value={`${efficiency}%`} tone="secondary" />
      </div>
    </div>
  );
}

export function ExpenseReportsPage() {
  const { incomeExpenses } = useAppState();
  const expenses = incomeExpenses.filter((i) => i.type === "Expense");
  return (
    <div className="space-y-5">
      <PageHeader title="Expense Reports" subtitle="Category-wise society expenditure summary." />
      <ReportToolbar title="Expense Report" />
      <Card>
        <div className="divide-y divide-outline text-sm">
          {expenses.map((e) => (
            <div key={e.id} className="py-2.5 flex justify-between">
              <div>
                <div className="font-medium">{e.category}</div>
                <div className="text-xs text-text-secondary">{e.party} · {formatDateIN(e.date)}</div>
              </div>
              <span className="tabular-nums font-semibold">{formatINR(e.amount)}</span>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}

export function OutstandingReportsPage() {
  const { bills } = useAppState();
  const unpaid = bills.filter((b) => b.balanceDue > 0);
  return (
    <div className="space-y-5">
      <PageHeader title="Outstanding Dues Report" subtitle="Defaulter and partial-payment schedule." />
      <ReportToolbar title="Outstanding Report" />
      <Card>
        <div className="divide-y divide-outline text-sm">
          {unpaid.map((b) => (
            <div key={b.id} className="py-2.5 flex justify-between items-center">
              <div>
                <div className="font-semibold">{b.flatNumber} · {b.memberName}</div>
                <div className="text-xs text-text-secondary">{b.billNumber} · Due {formatDateIN(b.dueDate)}</div>
              </div>
              <div className="text-right">
                <div className="tabular-nums font-bold text-danger">{formatINR(b.balanceDue)}</div>
                <StatusBadge label={b.status} tone={b.status === "Overdue" ? "danger" : "warning"} />
              </div>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}

export function MemberLedgerReportsPage() {
  const { ledgerEntries } = useAppState();
  return (
    <div className="space-y-5">
      <PageHeader title="Member Ledger Report" subtitle="Auditable member-wise debit/credit extract." />
      <ReportToolbar title="Member Ledger Report" />
      <Card>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-outline text-xs uppercase text-text-secondary bg-surface-subtle/60">
                <th className="px-3 py-2 text-left">Date</th>
                <th className="px-3 py-2 text-left">Flat</th>
                <th className="px-3 py-2 text-left">Particulars</th>
                <th className="px-3 py-2 text-right">Debit</th>
                <th className="px-3 py-2 text-right">Credit</th>
                <th className="px-3 py-2 text-right">Balance</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-outline">
              {ledgerEntries.map((l) => (
                <tr key={l.id}>
                  <td className="px-3 py-2 text-xs">{formatDateIN(l.date)}</td>
                  <td className="px-3 py-2 font-semibold">{l.flatNumber}</td>
                  <td className="px-3 py-2">{l.particulars}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{l.debit ? formatINR(l.debit) : "—"}</td>
                  <td className="px-3 py-2 text-right tabular-nums text-success">{l.credit ? formatINR(l.credit) : "—"}</td>
                  <td className="px-3 py-2 text-right tabular-nums font-semibold">{formatINR(l.balance)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

export function AuditReportsPage() {
  const { showToast } = useToast();
  const schedules = [
    { id: "sch-1", name: "Form N-1: Statutory Audit Checklist", status: "Ready" },
    { id: "sch-2", name: "Sinking Fund & Major Repair Reserve Schedule", status: "Ready" },
    { id: "sch-3", name: "Member Arrears & Interest Reconciliation Schedule", status: "Ready" },
    { id: "sch-4", name: "Advance Credit & Unallocated Historical Payment Schedule", status: "Review" },
  ];

  return (
    <div className="space-y-5">
      <PageHeader title="Statutory Audit Reports" subtitle="Maharashtra Co-operative Societies Act audit schedules." />
      <Card>
        <div className="divide-y divide-outline text-sm">
          {schedules.map((s) => (
            <div key={s.id} className="py-3 flex items-center justify-between gap-3">
              <div>
                <div className="font-medium">{s.name}</div>
                <StatusBadge label={s.status} tone={s.status === "Ready" ? "success" : "warning"} dot />
              </div>
              <button
                type="button"
                onClick={() => showToast(`Downloaded ${s.name} (Demo).`, "info")}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded border border-outline bg-surface-card hover:bg-surface-subtle"
              >
                <Download className="w-3.5 h-3.5" />
                Export
              </button>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}

export function CustomReportsPage() {
  const { showToast } = useToast();
  const [module, setModule] = useState("Billing & Arrears");
  const [format, setFormat] = useState("XLSX");
  const [wing, setWing] = useState("All Wings");

  return (
    <div className="space-y-5 max-w-2xl">
      <PageHeader title="Custom Report Builder" subtitle="Generate filtered data extracts for managing committee meetings." />
      <Card>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            showToast(`Generated custom ${module} report (${wing}) in ${format} (Demo).`, "success");
          }}
          className="space-y-4 text-sm"
        >
          <div>
            <label className="block text-xs font-medium text-on-surface-variant mb-1">Data Module</label>
            <select value={module} onChange={(e) => setModule(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card">
              <option>Billing & Arrears</option>
              <option>Payment Receipts</option>
              <option>Advance Credits</option>
              <option>Vendor Expenses</option>
            </select>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Wing Scope</label>
              <select value={wing} onChange={(e) => setWing(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card">
                <option>All Wings</option>
                <option>Wing A</option>
                <option>Wing B</option>
                <option>Wing C</option>
                <option>Wing D</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Export Format</label>
              <select value={format} onChange={(e) => setFormat(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card">
                <option>XLSX</option>
                <option>CSV</option>
              </select>
            </div>
          </div>
          <button type="submit" className="px-4 py-2 text-sm font-medium rounded bg-primary text-white hover:bg-on-primary-container">
            Generate Extract
          </button>
        </form>
      </Card>
    </div>
  );
}
