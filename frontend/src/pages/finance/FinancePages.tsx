import { useMemo, useState } from "react";
import { AlertTriangle, BookOpen, Calculator, CheckCircle2, Percent, ShieldAlert, Wallet } from "lucide-react";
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
import type { AdvanceCreditRecord, BillRecord, LedgerEntry } from "../../data/mock/financeData";
import { formatDateIN, formatINR } from "../../utils/format";

export function OutstandingDuesPage() {
  const { bills } = useAppState();
  const { showToast } = useToast();
  const [wingFilter, setWingFilter] = useState("All");

  const overdueBills = useMemo(
    () =>
      bills.filter(
        (b) =>
          b.balanceDue > 0 &&
          (wingFilter === "All" || b.flatNumber.startsWith(`${wingFilter}-`))
      ),
    [bills, wingFilter]
  );

  const totalDue = overdueBills.reduce((s, b) => s + b.balanceDue, 0);
  const totalInterest = overdueBills.reduce((s, b) => s + b.interest, 0);
  const totalPrincipal = overdueBills.reduce((s, b) => s + b.previousPrincipal, 0);

  const columns: TableColumn<BillRecord>[] = [
    {
      key: "flat",
      header: "Flat & Member",
      sortValue: (r) => r.flatNumber,
      render: (r) => (
        <div>
          <div className="font-semibold text-on-surface">{r.flatNumber}</div>
          <div className="text-xs text-on-surface-variant">{r.memberName}</div>
        </div>
      ),
    },
    {
      key: "billNumber",
      header: "Bill No",
      render: (r) => <span className="font-mono text-xs text-primary">{r.billNumber}</span>,
    },
    {
      key: "principal",
      header: "Prev Principal",
      align: "right",
      sortValue: (r) => r.previousPrincipal,
      render: (r) => <span className="tabular-nums">{formatINR(r.previousPrincipal)}</span>,
    },
    {
      key: "interest",
      header: "Interest",
      align: "right",
      sortValue: (r) => r.interest,
      render: (r) => <span className="tabular-nums">{formatINR(r.interest)}</span>,
    },
    {
      key: "current",
      header: "Current Charges",
      align: "right",
      sortValue: (r) => r.currentCharges,
      render: (r) => <span className="tabular-nums">{formatINR(r.currentCharges)}</span>,
    },
    {
      key: "due",
      header: "Balance Due",
      align: "right",
      sortValue: (r) => r.balanceDue,
      render: (r) => <span className="tabular-nums font-bold text-danger">{formatINR(r.balanceDue)}</span>,
    },
    {
      key: "status",
      header: "Status",
      render: (r) => (
        <StatusBadge
          label={r.status}
          tone={r.status === "Overdue" ? "danger" : "warning"}
          dot
        />
      ),
    },
    {
      key: "action",
      header: "Reminder",
      align: "right",
      render: (r) => (
        <button
          type="button"
          onClick={() => showToast(`Demand reminder queued for ${r.flatNumber} (Demo).`, "info")}
          className="px-2.5 py-1 text-xs rounded border border-outline bg-surface-card hover:bg-surface-subtle"
        >
          Send Notice
        </button>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Outstanding Dues"
        subtitle="Member-wise arrears breakdown across Previous Principal, Simple Interest, and Current Charges."
      />

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <StatCard
          label="Total Outstanding"
          value={formatINR(totalDue)}
          subtext={`${overdueBills.length} units with balance due`}
          icon={<AlertTriangle className="w-5 h-5" />}
          tone="danger"
        />
        <StatCard
          label="Previous Principal Arrears"
          value={formatINR(totalPrincipal)}
          subtext="Eligible for simple interest"
          icon={<Wallet className="w-5 h-5" />}
          tone="warning"
        />
        <StatCard
          label="Accrued Interest Due"
          value={formatINR(totalInterest)}
          subtext="21% p.a. simple interest (non-compounding)"
          icon={<Percent className="w-5 h-5" />}
          tone="primary"
        />
      </div>

      <DataTable
        data={overdueBills}
        columns={columns}
        rowKey={(r) => r.id}
        searchPlaceholder="Search flat or member..."
        searchFilter={(r, q) =>
          r.flatNumber.toLowerCase().includes(q) || r.memberName.toLowerCase().includes(q)
        }
        filterSlot={
          <select
            value={wingFilter}
            onChange={(e) => setWingFilter(e.target.value)}
            className="px-3 py-1.5 text-sm rounded border border-outline bg-surface-card"
            aria-label="Filter by wing"
          >
            <option value="All">All Wings</option>
            <option value="A">Wing A</option>
            <option value="B">Wing B</option>
            <option value="C">Wing C</option>
            <option value="D">Wing D</option>
          </select>
        }
      />
    </div>
  );
}

export function InterestManagementPage() {
  const { bills } = useAppState();
  const { showToast } = useToast();
  const [annualRate, setAnnualRate] = useState(21);
  const [graceDays, setGraceDays] = useState(15);
  const [previewRun, setPreviewRun] = useState(false);

  const interestRows = useMemo(
    () =>
      bills
        .filter((b) => b.previousPrincipal > 0)
        .map((b) => ({
          id: b.id,
          flatNumber: b.flatNumber,
          memberName: b.memberName,
          principal: b.previousPrincipal,
          existingInterest: b.interest,
          simulatedMonthly: Math.round((b.previousPrincipal * (annualRate / 100)) / 12),
        })),
    [bills, annualRate]
  );

  return (
    <div className="space-y-6">
      <PageHeader
        title="Interest Management"
        subtitle="Simple interest policy (21% p.a. max per Maharashtra Co-op Bye-Laws) on unpaid principal only."
        actions={
          <button
            type="button"
            onClick={() => {
              setPreviewRun(true);
              showToast("Demo simple interest calculation preview updated.", "info");
            }}
            className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium rounded bg-primary text-white hover:bg-on-primary-container"
          >
            <Calculator className="w-4 h-4" />
            Simulate Monthly Run
          </button>
        }
      />

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <Card title="Interest Policy Settings" className="md:col-span-1">
          <div className="space-y-4 text-sm">
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">
                Annual Simple Interest Rate (%)
              </label>
              <input
                type="number"
                min={0}
                max={21}
                value={annualRate}
                onChange={(e) => setAnnualRate(Math.min(21, Math.max(0, Number(e.target.value) || 0)))}
                className="w-full px-3 py-2 rounded border border-outline bg-surface-card tabular-nums"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">
                Grace Period After Due Date (Days)
              </label>
              <input
                type="number"
                min={0}
                max={45}
                value={graceDays}
                onChange={(e) => setGraceDays(Number(e.target.value) || 0)}
                className="w-full px-3 py-2 rounded border border-outline bg-surface-card tabular-nums"
              />
            </div>
            <div className="p-3 rounded bg-surface-subtle text-xs text-on-surface-variant">
              Rule: Interest is never compounded on past interest, and never charged on advance credit balances.
            </div>
          </div>
        </Card>

        <Card
          title="Principal-Bearing Accounts"
          subtitle={previewRun ? "Showing simulated monthly interest" : "Current bill cycle interest"}
          className="md:col-span-2"
        >
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-outline text-xs uppercase text-text-secondary bg-surface-subtle/60">
                  <th className="px-3 py-2 text-left">Flat</th>
                  <th className="px-3 py-2 text-left">Member</th>
                  <th className="px-3 py-2 text-right">Eligible Principal</th>
                  <th className="px-3 py-2 text-right">Recorded Interest</th>
                  <th className="px-3 py-2 text-right">Simulated ({annualRate}% p.a.)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-outline">
                {interestRows.map((row) => (
                  <tr key={row.id} className="hover:bg-surface-subtle/40">
                    <td className="px-3 py-2.5 font-semibold">{row.flatNumber}</td>
                    <td className="px-3 py-2.5 text-on-surface-variant">{row.memberName}</td>
                    <td className="px-3 py-2.5 text-right tabular-nums">{formatINR(row.principal)}</td>
                    <td className="px-3 py-2.5 text-right tabular-nums">{formatINR(row.existingInterest)}</td>
                    <td className="px-3 py-2.5 text-right tabular-nums font-medium text-primary">
                      {formatINR(row.simulatedMonthly)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>
    </div>
  );
}

export function AdvancePaymentsPage() {
  const { advanceCredits, setAdvanceCredits, setBills, setLedgerEntries, addAuditLog } = useAppState();
  const { showToast } = useToast();
  const [selected, setSelected] = useState<AdvanceCreditRecord | null>(null);
  const [applyAmount, setApplyAmount] = useState("");
  const [reason, setReason] = useState("Admin approved credit adjustment");

  const totalRemaining = advanceCredits.reduce((s, c) => s + c.remainingCredit, 0);
  const totalApplied = advanceCredits.reduce((s, c) => s + c.approvedApplied, 0);
  const flaggedCount = advanceCredits.filter((c) => c.sourceNegativeInterestFlag).length;

  const openApplyModal = (rec: AdvanceCreditRecord) => {
    setSelected(rec);
    const maxAllowed = Math.min(rec.remainingCredit, rec.eligibleCharges);
    setApplyAmount(String(maxAllowed));
  };

  const handleApply = (e: React.FormEvent) => {
    e.preventDefault();
    if (!selected) return;
    const amt = Number(applyAmount) || 0;
    const maxAllowed = Math.min(selected.remainingCredit, selected.eligibleCharges);
    if (amt <= 0 || amt > maxAllowed) {
      showToast(`Amount must be between ₹1 and ${formatINR(maxAllowed)}.`, "error");
      return;
    }
    setAdvanceCredits((prev) =>
      prev.map((c) =>
        c.id === selected.id
          ? {
              ...c,
              approvedApplied: c.approvedApplied + amt,
              remainingCredit: c.remainingCredit - amt,
              eligibleCharges: Math.max(0, c.eligibleCharges - amt),
            }
          : c
      )
    );
    setBills((prev) =>
      prev.map((b) => {
        if (b.billNumber !== selected.billNumber && b.flatNumber !== selected.flatNumber) return b;
        const creditApplied = b.creditApplied + amt;
        const balanceDue = Math.max(0, b.balanceDue - amt);
        return {
          ...b,
          creditApplied,
          balanceDue,
          status: balanceDue === 0 ? "Paid" : b.status,
        };
      })
    );
    setLedgerEntries((prev) => [
      {
        id: `ldg-crd-${Date.now()}`,
        date: "2026-12-27",
        flatNumber: selected.flatNumber,
        particulars: `Advance Credit Applied (${reason})`,
        refNo: selected.billNumber,
        debit: 0,
        credit: amt,
        balance: Math.max(0, selected.eligibleCharges - amt),
      },
      ...prev,
    ]);
    addAuditLog(
      "Applied Advance Credit",
      "Advance Credits",
      `Demo applied ${formatINR(amt)} for ${selected.flatNumber} (${reason})`
    );
    showToast(`Applied ${formatINR(amt)} credit to ${selected.flatNumber} (Demo).`, "success");
    setSelected(null);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Advance Payments & Credits"
        subtitle="Admin-controlled application of verified opening credit balances. Credits are never auto-applied."
      />

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <StatCard
          label="Remaining Unapplied Credit"
          value={formatINR(totalRemaining)}
          subtext={`${advanceCredits.length} credit-bearing units`}
          icon={<Wallet className="w-5 h-5" />}
          tone="secondary"
        />
        <StatCard
          label="Approved Credit Applied"
          value={formatINR(totalApplied)}
          subtext="Explicitly approved by admin"
          icon={<CheckCircle2 className="w-5 h-5" />}
          tone="success"
        />
        <StatCard
          label="Negative AC Flags"
          value={String(flaggedCount)}
          subtext="Preserved for manual review"
          icon={<ShieldAlert className="w-5 h-5" />}
          tone="warning"
        />
      </div>

      <DataTable
        data={advanceCredits}
        rowKey={(r) => r.id}
        searchPlaceholder="Search flat or member..."
        searchFilter={(r, q) =>
          r.flatNumber.toLowerCase().includes(q) || r.memberName.toLowerCase().includes(q)
        }
        columns={[
          {
            key: "flat",
            header: "Flat & Member",
            sortValue: (r) => r.flatNumber,
            render: (r) => (
              <div>
                <div className="font-semibold">{r.flatNumber}</div>
                <div className="text-xs text-on-surface-variant">{r.memberName}</div>
              </div>
            ),
          },
          {
            key: "opening",
            header: "Opening Credit",
            align: "right",
            sortValue: (r) => r.openingCredit,
            render: (r) => <span className="tabular-nums">{formatINR(r.openingCredit)}</span>,
          },
          {
            key: "applied",
            header: "Approved Applied",
            align: "right",
            sortValue: (r) => r.approvedApplied,
            render: (r) => <span className="tabular-nums text-success">{formatINR(r.approvedApplied)}</span>,
          },
          {
            key: "remaining",
            header: "Remaining Credit",
            align: "right",
            sortValue: (r) => r.remainingCredit,
            render: (r) => <span className="tabular-nums font-semibold text-secondary-dark">{formatINR(r.remainingCredit)}</span>,
          },
          {
            key: "eligible",
            header: "Eligible Charges",
            align: "right",
            render: (r) => <span className="tabular-nums">{formatINR(r.eligibleCharges)}</span>,
          },
          {
            key: "flag",
            header: "Review Flag",
            render: (r) =>
              r.sourceNegativeInterestFlag ? (
                <StatusBadge label={`Neg AC (${r.sourceInterestValue})`} tone="warning" dot />
              ) : (
                <StatusBadge label="Clean" tone="success" />
              ),
          },
          {
            key: "action",
            header: "Action",
            align: "right",
            render: (r) => (
              <button
                type="button"
                disabled={r.remainingCredit <= 0 || r.eligibleCharges <= 0}
                onClick={() => openApplyModal(r)}
                className="px-3 py-1 text-xs font-medium rounded bg-primary text-white disabled:opacity-40 hover:bg-on-primary-container"
              >
                Apply Credit
              </button>
            ),
          },
        ]}
      />

      <Modal
        open={Boolean(selected)}
        onClose={() => setSelected(null)}
        title={selected ? `Apply Advance Credit — ${selected.flatNumber}` : ""}
        subtitle="Admin-approved credit application (Demo)"
        maxWidth="max-w-md"
      >
        {selected && (
          <form onSubmit={handleApply} className="space-y-4 text-sm">
            <div className="p-3 rounded bg-surface-subtle border border-outline space-y-1 text-xs">
              <div className="flex justify-between">
                <span>Available Credit:</span>
                <strong className="tabular-nums">{formatINR(selected.remainingCredit)}</strong>
              </div>
              <div className="flex justify-between">
                <span>Eligible Current Charges:</span>
                <strong className="tabular-nums">{formatINR(selected.eligibleCharges)}</strong>
              </div>
            </div>
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Amount to Apply (₹)</label>
              <input
                type="number"
                min={1}
                max={Math.min(selected.remainingCredit, selected.eligibleCharges)}
                value={applyAmount}
                onChange={(e) => setApplyAmount(e.target.value)}
                className="w-full px-3 py-2 rounded border border-outline bg-surface-card tabular-nums"
                required
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Approval Reason</label>
              <input
                type="text"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                className="w-full px-3 py-2 rounded border border-outline bg-surface-card"
                required
              />
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setSelected(null)}
                className="px-3.5 py-2 text-xs rounded border border-outline-strong bg-surface-card"
              >
                Cancel
              </button>
              <button type="submit" className="px-4 py-2 text-xs font-medium rounded bg-primary text-white">
                Approve & Apply
              </button>
            </div>
          </form>
        )}
      </Modal>
    </div>
  );
}

export function MemberLedgerPage() {
  const { ledgerEntries, units } = useAppState();
  const [selectedFlat, setSelectedFlat] = useState("All");

  const filtered = useMemo(
    () =>
      selectedFlat === "All"
        ? ledgerEntries
        : ledgerEntries.filter((l) => l.flatNumber === selectedFlat),
    [ledgerEntries, selectedFlat]
  );

  const columns: TableColumn<LedgerEntry>[] = [
    {
      key: "date",
      header: "Date",
      sortValue: (r) => r.date,
      render: (r) => <span className="text-xs">{formatDateIN(r.date)}</span>,
    },
    {
      key: "flat",
      header: "Flat",
      sortValue: (r) => r.flatNumber,
      render: (r) => <span className="font-semibold">{r.flatNumber}</span>,
    },
    {
      key: "particulars",
      header: "Particulars",
      render: (r) => <span>{r.particulars}</span>,
    },
    {
      key: "refNo",
      header: "Reference",
      render: (r) => <span className="font-mono text-xs text-primary">{r.refNo}</span>,
    },
    {
      key: "debit",
      header: "Debit (₹)",
      align: "right",
      render: (r) => <span className="tabular-nums">{r.debit > 0 ? formatINR(r.debit) : "—"}</span>,
    },
    {
      key: "credit",
      header: "Credit (₹)",
      align: "right",
      render: (r) => <span className="tabular-nums text-success">{r.credit > 0 ? formatINR(r.credit) : "—"}</span>,
    },
    {
      key: "balance",
      header: "Running Balance",
      align: "right",
      render: (r) => <span className="tabular-nums font-semibold">{formatINR(r.balance)}</span>,
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Member Ledger"
        subtitle="Chronological debit/credit statement per unit with running payable balance."
        actions={
          <div className="inline-flex items-center gap-2 text-xs text-on-surface-variant">
            <BookOpen className="w-4 h-4 text-primary" />
            <span>FY 2026–27</span>
          </div>
        }
      />

      <DataTable
        data={filtered}
        columns={columns}
        rowKey={(r) => r.id}
        searchPlaceholder="Search particulars or ref no..."
        searchFilter={(r, q) =>
          r.particulars.toLowerCase().includes(q) ||
          r.refNo.toLowerCase().includes(q) ||
          r.flatNumber.toLowerCase().includes(q)
        }
        filterSlot={
          <select
            value={selectedFlat}
            onChange={(e) => setSelectedFlat(e.target.value)}
            className="px-3 py-1.5 text-sm rounded border border-outline bg-surface-card"
            aria-label="Filter by flat"
          >
            <option value="All">All Flats</option>
            {units.map((u) => (
              <option key={u.id} value={u.flatNumber}>
                {u.flatNumber} — {u.ownerName}
              </option>
            ))}
          </select>
        }
      />
    </div>
  );
}
