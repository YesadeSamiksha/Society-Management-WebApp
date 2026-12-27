import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, CheckCircle2, Download, Eye, FilePlus2, FileText, Plus, Receipt, SlidersHorizontal } from "lucide-react";
import { Card, DataTable, Modal, PageHeader, StatCard, StatusBadge, type TableColumn } from "../../components/common/UiPrimitives";
import { useToast } from "../../components/common/ToastContext";
import { useAppState } from "../../context/AppStateContext";
import type { BillRecord, ChargeHeadItem } from "../../data/mock/financeData";
import { formatDateIN, formatINR } from "../../utils/format";

export function BillingDashboardPage() {
  const navigate = useNavigate();
  const { bills, chargeHeads } = useAppState();
  const totalBilled = bills.reduce((s, b) => s + b.currentCharges, 0);
  const totalDue = bills.reduce((s, b) => s + b.balanceDue, 0);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Maintenance Billing Dashboard"
        subtitle="Billing cycle overview, configurable charge heads, and invoice status"
        actions={
          <>
            <button
              type="button"
              onClick={() => navigate("/billing/config")}
              className="px-4 py-2 rounded border border-outline-strong bg-surface-card text-sm font-medium hover:bg-surface-subtle"
            >
              Configure Charges
            </button>
            <button
              type="button"
              onClick={() => navigate("/billing/generate")}
              className="inline-flex items-center gap-2 px-4 py-2 rounded bg-primary text-on-primary text-sm font-medium hover:bg-on-primary-container"
            >
              <FilePlus2 className="w-4 h-4" /> Generate Monthly Bills
            </button>
          </>
        }
      />

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard label="Current Cycle Billed" value={formatINR(totalBilled)} icon={<Receipt className="w-4 h-4" />} />
        <StatCard label="Active Charge Heads" value={String(chargeHeads.filter((c) => c.active).length)} tone="secondary" icon={<SlidersHorizontal className="w-4 h-4" />} />
        <StatCard label="Paid Bills" value={String(bills.filter((b) => b.status === "Paid").length)} tone="success" icon={<CheckCircle2 className="w-4 h-4" />} />
        <StatCard label="Pending / Overdue Balance" value={formatINR(totalDue)} tone="warning" icon={<FileText className="w-4 h-4" />} />
      </div>

      <Card
        title="Recent Bills"
        headerAction={
          <button type="button" onClick={() => navigate("/billing/bills")} className="text-xs font-medium text-primary hover:underline">
            View All Bills
          </button>
        }
      >
        <div className="divide-y divide-outline">
          {bills.slice(0, 5).map((b) => (
            <div key={b.id} className="py-3 flex flex-wrap items-center justify-between gap-3 text-sm">
              <div>
                <div className="font-semibold text-on-surface">{b.flatNumber} — {b.memberName}</div>
                <div className="text-xs text-on-surface-variant font-mono">{b.billNumber} · Due {formatDateIN(b.dueDate)}</div>
              </div>
              <div className="flex items-center gap-4">
                <div className="text-right">
                  <div className="font-semibold tabular-nums">{formatINR(b.balanceDue)}</div>
                  <StatusBadge
                    label={b.status}
                    tone={b.status === "Paid" ? "success" : b.status === "Overdue" ? "danger" : b.status === "Partial" ? "warning" : "primary"}
                  />
                </div>
                <button
                  type="button"
                  onClick={() => navigate(`/billing/bills/${b.id}`)}
                  className="px-2.5 py-1.5 rounded border border-outline-strong text-xs hover:bg-surface-subtle"
                >
                  Details
                </button>
              </div>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}

export function MaintenanceConfigurationPage() {
  const { chargeHeads, setChargeHeads } = useAppState();
  const { showToast } = useToast();
  const [open, setOpen] = useState(false);
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [basis, setBasis] = useState<ChargeHeadItem["basis"]>("Fixed per Unit");
  const [rate, setRate] = useState("250");

  const columns: TableColumn<ChargeHeadItem>[] = [
    { key: "code", header: "Code", render: (r) => <span className="font-mono text-xs font-semibold">{r.code}</span> },
    { key: "name", header: "Charge Head", render: (r) => <span className="font-medium text-on-surface">{r.name}</span> },
    { key: "basis", header: "Calculation Basis", render: (r) => r.basis },
    { key: "rate", header: "Rate (INR)", align: "right", render: (r) => <span className="tabular-nums font-medium">{formatINR(r.rate)}</span> },
    { key: "gst", header: "GST", render: (r) => (r.gstApplicable ? "Applicable" : "Exempt") },
    {
      key: "active",
      header: "Status",
      render: (r) => (
        <button
          type="button"
          onClick={() => {
            setChargeHeads((prev) => prev.map((c) => (c.id === r.id ? { ...c, active: !c.active } : c)));
            showToast(`${r.name} ${r.active ? "disabled" : "enabled"}.`, "info");
          }}
        >
          <StatusBadge label={r.active ? "Active" : "Inactive"} tone={r.active ? "success" : "neutral"} />
        </button>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Maintenance Configuration"
        subtitle="Configure society billing heads, per-sq.ft. rates, and fixed monthly charges"
        actions={
          <button
            type="button"
            onClick={() => setOpen(true)}
            className="inline-flex items-center gap-2 px-4 py-2 rounded bg-primary text-on-primary text-sm font-medium"
          >
            <Plus className="w-4 h-4" /> Add Charge Head
          </button>
        }
      />
      <DataTable
        data={chargeHeads}
        columns={columns}
        rowKey={(r) => r.id}
        searchPlaceholder="Search charge head..."
        searchFilter={(r, q) => r.name.toLowerCase().includes(q) || r.code.toLowerCase().includes(q)}
      />
      <Modal open={open} onClose={() => setOpen(false)} title="Add Charge Head">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setChargeHeads((prev) => [
              ...prev,
              {
                id: `ch-${Date.now()}`,
                code: code.trim().toUpperCase(),
                name: name.trim(),
                basis,
                rate: Number(rate) || 0,
                gstApplicable: false,
                active: true,
              },
            ]);
            setOpen(false);
            setCode("");
            setName("");
            showToast("Charge head added.", "success");
          }}
          className="space-y-3 text-sm"
        >
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium mb-1">Code</label>
              <input required value={code} onChange={(e) => setCode(e.target.value)} placeholder="FEST" className="w-full px-3 py-2 rounded border border-outline-strong" />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Rate (INR)</label>
              <input type="number" required value={rate} onChange={(e) => setRate(e.target.value)} className="w-full px-3 py-2 rounded border border-outline-strong" />
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Charge Name</label>
            <input required value={name} onChange={(e) => setName(e.target.value)} placeholder="Festival Fund" className="w-full px-3 py-2 rounded border border-outline-strong" />
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Basis</label>
            <select value={basis} onChange={(e) => setBasis(e.target.value as ChargeHeadItem["basis"])} className="w-full px-3 py-2 rounded border border-outline-strong">
              <option value="Fixed per Unit">Fixed per Unit</option>
              <option value="Per Sq.Ft.">Per Sq.Ft.</option>
              <option value="Conditional">Conditional</option>
            </select>
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setOpen(false)} className="px-3 py-1.5 rounded border border-outline-strong">Cancel</button>
            <button type="submit" className="px-4 py-1.5 rounded bg-primary text-on-primary font-medium">Save Charge</button>
          </div>
        </form>
      </Modal>
    </div>
  );
}

export function BillGenerationWizardPage() {
  const { chargeHeads, units, setBills, setLedgerEntries, addAuditLog } = useAppState();
  const { showToast } = useToast();
  const navigate = useNavigate();
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [monthLabel, setMonthLabel] = useState("Jan 2027");
  const [billDate, setBillDate] = useState("2027-01-01");
  const [dueDate, setDueDate] = useState("2027-01-21");

  const activeHeads = chargeHeads.filter((c) => c.active);
  const previewRows = units.slice(0, 5).map((u) => {
    const lineItems = activeHeads
      .filter((h) => h.basis !== "Conditional")
      .map((h) => ({
        label: h.basis === "Per Sq.Ft." ? `${h.name} (${u.areaSqft} sq.ft)` : h.name,
        amount: h.basis === "Per Sq.Ft." ? Math.round(h.rate * u.areaSqft) : h.rate,
      }));
    const current = lineItems.reduce((s, li) => s + li.amount, 0);
    return { unit: u, lineItems, current };
  });

  const handleConfirmGenerate = () => {
    const newBills: BillRecord[] = previewRows.map((p, idx) => ({
      id: `bill-gen-${Date.now()}-${idx}`,
      billNumber: `GR-2701-${p.unit.flatNumber.replace("-", "")}`,
      flatNumber: p.unit.flatNumber,
      memberName: p.unit.ownerName,
      monthLabel,
      billDate,
      dueDate,
      previousPrincipal: p.unit.outstanding,
      currentCharges: p.current,
      interest: 0,
      creditApplied: 0,
      totalPayable: p.unit.outstanding + p.current,
      paidAmount: 0,
      balanceDue: p.unit.outstanding + p.current,
      status: "Pending",
      lineItems: p.lineItems,
    }));
    setBills((prev) => [...newBills, ...prev]);
    setLedgerEntries((prev) => [
      ...newBills.map((nb, idx) => ({
        id: `ldg-bill-${Date.now()}-${idx}`,
        date: nb.billDate,
        flatNumber: nb.flatNumber,
        particulars: `Maintenance Bill (${nb.monthLabel})`,
        refNo: nb.billNumber,
        debit: nb.currentCharges,
        credit: 0,
        balance: nb.balanceDue,
      })),
      ...prev,
    ]);
    addAuditLog("BULK_BILL_DEMO", "Billing", `Generated ${newBills.length} demo bills for ${monthLabel}`);
    showToast(`Generated ${newBills.length} demo bills for ${monthLabel}.`, "success");
    navigate("/billing/bills");
  };

  return (
    <div className="space-y-6">
      <PageHeader title="Bill Generation Wizard" subtitle="Multi-step monthly maintenance bill generation (Demo calculation)" />

      {/* Stepper */}
      <div className="bg-surface-card border border-outline rounded-md p-4 flex flex-wrap items-center gap-4 text-sm">
        {[
          { num: 1 as const, label: "1. Billing Period & Dates" },
          { num: 2 as const, label: "2. Review Charge Heads" },
          { num: 3 as const, label: "3. Preview & Generate" },
        ].map((s) => (
          <button
            key={s.num}
            type="button"
            onClick={() => setStep(s.num)}
            className={`px-3 py-1.5 rounded font-medium ${
              step === s.num ? "bg-primary text-on-primary" : "bg-surface-subtle text-on-surface-variant"
            }`}
          >
            {s.label}
          </button>
        ))}
      </div>

      {step === 1 && (
        <Card title="Step 1: Period & Due Dates">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-sm">
            <div>
              <label className="block text-xs font-medium mb-1">Billing Month</label>
              <input value={monthLabel} onChange={(e) => setMonthLabel(e.target.value)} className="w-full px-3 py-2 rounded border border-outline-strong" />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Bill Date</label>
              <input type="date" value={billDate} onChange={(e) => setBillDate(e.target.value)} className="w-full px-3 py-2 rounded border border-outline-strong" />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Due Date</label>
              <input type="date" value={dueDate} onChange={(e) => setDueDate(e.target.value)} className="w-full px-3 py-2 rounded border border-outline-strong" />
            </div>
          </div>
          <div className="mt-5 flex justify-end">
            <button type="button" onClick={() => setStep(2)} className="px-4 py-2 rounded bg-primary text-on-primary text-sm font-medium">
              Next: Review Charges
            </button>
          </div>
        </Card>
      )}

      {step === 2 && (
        <Card title="Step 2: Active Charge Heads">
          <div className="divide-y divide-outline text-sm">
            {activeHeads.map((h) => (
              <div key={h.id} className="py-2.5 flex items-center justify-between">
                <div>
                  <span className="font-medium text-on-surface">{h.name}</span>
                  <span className="ml-2 text-xs text-on-surface-variant">({h.basis})</span>
                </div>
                <span className="font-mono font-semibold">{formatINR(h.rate)}</span>
              </div>
            ))}
          </div>
          <div className="mt-5 flex justify-between">
            <button type="button" onClick={() => setStep(1)} className="px-4 py-2 rounded border border-outline-strong text-sm">Back</button>
            <button type="button" onClick={() => setStep(3)} className="px-4 py-2 rounded bg-primary text-on-primary text-sm font-medium">Next: Preview Bills</button>
          </div>
        </Card>
      )}

      {step === 3 && (
        <Card title={`Step 3: Preview (${monthLabel})`} subtitle="Demo preview for sample units">
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="bg-surface-subtle text-xs uppercase text-on-surface-variant">
                <tr>
                  <th className="px-3 py-2">Flat</th>
                  <th className="px-3 py-2">Member</th>
                  <th className="px-3 py-2 text-right">Previous Dues</th>
                  <th className="px-3 py-2 text-right">Current Charges</th>
                  <th className="px-3 py-2 text-right">Total Payable</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-outline">
                {previewRows.map((r) => (
                  <tr key={r.unit.id}>
                    <td className="px-3 py-2 font-mono font-semibold">{r.unit.flatNumber}</td>
                    <td className="px-3 py-2">{r.unit.ownerName}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{formatINR(r.unit.outstanding)}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{formatINR(r.current)}</td>
                    <td className="px-3 py-2 text-right tabular-nums font-semibold">{formatINR(r.unit.outstanding + r.current)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="mt-5 flex justify-between">
            <button type="button" onClick={() => setStep(2)} className="px-4 py-2 rounded border border-outline-strong text-sm">Back</button>
            <button type="button" onClick={handleConfirmGenerate} className="px-4 py-2 rounded bg-primary text-on-primary text-sm font-medium">
              Generate {previewRows.length} Demo Bills
            </button>
          </div>
        </Card>
      )}
    </div>
  );
}

export function BillsInvoicesPage() {
  const { bills } = useAppState();
  const { showToast } = useToast();
  const navigate = useNavigate();
  const [statusFilter, setStatusFilter] = useState("ALL");

  const filtered = statusFilter === "ALL" ? bills : bills.filter((b) => b.status === statusFilter);

  const columns: TableColumn<BillRecord>[] = [
    { key: "no", header: "Bill No.", sortValue: (r) => r.billNumber, render: (r) => <span className="font-mono text-xs font-semibold text-primary">{r.billNumber}</span> },
    { key: "flat", header: "Flat / Member", render: (r) => <div><div className="font-medium">{r.flatNumber}</div><div className="text-xs text-on-surface-variant">{r.memberName}</div></div> },
    { key: "month", header: "Period", render: (r) => r.monthLabel },
    { key: "curr", header: "Current", align: "right", render: (r) => <span className="tabular-nums">{formatINR(r.currentCharges)}</span> },
    { key: "due", header: "Balance Due", align: "right", sortValue: (r) => r.balanceDue, render: (r) => <span className="tabular-nums font-semibold">{formatINR(r.balanceDue)}</span> },
    {
      key: "status",
      header: "Status",
      render: (r) => (
        <StatusBadge
          label={r.status}
          tone={r.status === "Paid" ? "success" : r.status === "Overdue" ? "danger" : r.status === "Partial" ? "warning" : "primary"}
        />
      ),
    },
    {
      key: "actions",
      header: "Actions",
      align: "right",
      render: (r) => (
        <div className="inline-flex items-center gap-2">
          <button type="button" onClick={() => navigate(`/billing/bills/${r.id}`)} className="inline-flex items-center gap-1 text-xs text-primary hover:underline">
            <Eye className="w-3.5 h-3.5" /> View
          </button>
          <button type="button" onClick={() => showToast(`DOCX download ready for ${r.billNumber} (Demo)`, "info")} className="inline-flex items-center gap-1 text-xs text-on-surface-variant hover:text-on-surface">
            <Download className="w-3.5 h-3.5" /> DOCX
          </button>
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Bills & Invoices"
        subtitle="All generated maintenance bills with status filtering and invoice previews"
        actions={
          <button
            type="button"
            onClick={() => navigate("/billing/generate")}
            className="inline-flex items-center gap-2 px-4 py-2 rounded bg-primary text-on-primary text-sm font-medium"
          >
            <Plus className="w-4 h-4" /> Generate Bills
          </button>
        }
      />
      <DataTable
        data={filtered}
        columns={columns}
        rowKey={(r) => r.id}
        searchPlaceholder="Search bill no., flat, member..."
        searchFilter={(r, q) => r.billNumber.toLowerCase().includes(q) || r.flatNumber.toLowerCase().includes(q) || r.memberName.toLowerCase().includes(q)}
        filterSlot={
          <select
            aria-label="Filter by bill status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="px-3 py-1.5 text-sm rounded border border-outline-strong bg-surface-card"
          >
            <option value="ALL">All Statuses</option>
            <option value="Paid">Paid</option>
            <option value="Partial">Partial</option>
            <option value="Pending">Pending</option>
            <option value="Overdue">Overdue</option>
          </select>
        }
      />
    </div>
  );
}

export function BillDetailsPage() {
  const { billId } = useParams();
  const navigate = useNavigate();
  const { bills } = useAppState();
  const { showToast } = useToast();
  const bill = bills.find((b) => b.id === billId) ?? bills[0];

  return (
    <div className="space-y-6">
      <PageHeader
        title={`Invoice ${bill.billNumber}`}
        subtitle={`${bill.flatNumber} · ${bill.memberName} · ${bill.monthLabel}`}
        actions={
          <>
            <button type="button" onClick={() => navigate("/billing/bills")} className="inline-flex items-center gap-1.5 px-3 py-2 rounded border border-outline-strong bg-surface-card text-sm">
              <ArrowLeft className="w-4 h-4" /> Back to Bills
            </button>
            <button type="button" onClick={() => showToast(`Exported ${bill.billNumber}.docx (Demo)`, "success")} className="inline-flex items-center gap-1.5 px-4 py-2 rounded bg-primary text-on-primary text-sm font-medium">
              <Download className="w-4 h-4" /> Download DOCX
            </button>
          </>
        }
      />
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <Card title="Charge Breakdown" className="lg:col-span-2">
          <div className="divide-y divide-outline text-sm">
            {bill.lineItems.map((li) => (
              <div key={li.label} className="py-2.5 flex justify-between">
                <span className="text-on-surface-variant">{li.label}</span>
                <span className="font-mono font-medium tabular-nums">{formatINR(li.amount)}</span>
              </div>
            ))}
            <div className="py-3 flex justify-between font-semibold text-on-surface">
              <span>Current Charges Subtotal</span>
              <span className="tabular-nums">{formatINR(bill.currentCharges)}</span>
            </div>
          </div>
        </Card>
        <Card title="Payable Summary">
          <div className="space-y-2.5 text-sm">
            <div className="flex justify-between"><span className="text-on-surface-variant">Previous Principal</span><span className="tabular-nums">{formatINR(bill.previousPrincipal)}</span></div>
            <div className="flex justify-between"><span className="text-on-surface-variant">Interest</span><span className="tabular-nums">{formatINR(bill.interest)}</span></div>
            <div className="flex justify-between"><span className="text-on-surface-variant">Approved Credit Applied</span><span className="tabular-nums text-success">-{formatINR(bill.creditApplied)}</span></div>
            <div className="flex justify-between"><span className="text-on-surface-variant">Paid Amount</span><span className="tabular-nums text-success">-{formatINR(bill.paidAmount)}</span></div>
            <div className="border-t border-outline pt-2.5 flex justify-between text-base font-semibold text-primary">
              <span>Balance Due</span>
              <span className="tabular-nums">{formatINR(bill.balanceDue)}</span>
            </div>
          </div>
        </Card>
      </div>
    </div>
  );
}
