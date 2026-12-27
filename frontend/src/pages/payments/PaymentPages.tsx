import { useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  ArrowLeft,
  CheckCircle2,
  CreditCard,
  Download,
  Eye,
  Plus,
  Printer,
  Receipt,
  RotateCcw,
  Wallet,
} from "lucide-react";
import {
  Card,
  ConfirmDialog,
  DataTable,
  Modal,
  PageHeader,
  StatCard,
  StatusBadge,
  SvgBarChart,
  type TableColumn,
} from "../../components/common/UiPrimitives";
import { useToast } from "../../components/common/ToastContext";
import { useAppState } from "../../context/AppStateContext";
import { MONTHLY_COLLECTION_CHART, type PaymentRecord } from "../../data/mock/financeData";
import { formatDateIN, formatINR } from "../../utils/format";

function paymentStatusTone(status: PaymentRecord["status"]) {
  if (status === "Verified") return "success" as const;
  if (status === "Pending Review") return "warning" as const;
  return "danger" as const;
}

export function PaymentDashboardPage() {
  const { payments, bills } = useAppState();
  const navigate = useNavigate();

  const totalCollected = payments
    .filter((p) => p.status !== "Reversed")
    .reduce((acc, p) => acc + p.amount, 0);
  const pendingReview = payments.filter((p) => p.status === "Pending Review");
  const verifiedCount = payments.filter((p) => p.status === "Verified").length;
  const totalOutstanding = bills.reduce((acc, b) => acc + b.balanceDue, 0);

  const byMode = useMemo(() => {
    const map: Record<string, number> = { UPI: 0, NEFT: 0, Cheque: 0, Cash: 0, GPAY: 0 };
    payments
      .filter((p) => p.status !== "Reversed")
      .forEach((p) => {
        map[p.mode] = (map[p.mode] ?? 0) + p.amount;
      });
    return Object.entries(map);
  }, [payments]);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Payment Collection Dashboard"
        subtitle="Real-time collection summary, mode breakdown, and receipt verification queue (Demo Data)."
        actions={
          <>
            <button
              type="button"
              onClick={() => navigate("/payments")}
              className="px-3.5 py-2 text-sm font-medium rounded border border-outline-strong bg-surface-card text-on-surface hover:bg-surface-subtle"
            >
              All Payments
            </button>
            <button
              type="button"
              onClick={() => navigate("/payments/record")}
              className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium rounded bg-primary text-white hover:bg-on-primary-container"
            >
              <Plus className="w-4 h-4" />
              Record Payment
            </button>
          </>
        }
      />

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          label="Total Collected (Dec)"
          value={formatINR(totalCollected)}
          subtext={`${verifiedCount} verified receipts`}
          icon={<Wallet className="w-5 h-5" />}
          tone="success"
        />
        <StatCard
          label="Pending Review"
          value={String(pendingReview.length)}
          subtext={formatINR(pendingReview.reduce((s, p) => s + p.amount, 0))}
          icon={<CreditCard className="w-5 h-5" />}
          tone="warning"
          onClick={() => navigate("/payments")}
        />
        <StatCard
          label="Total Receipts Issued"
          value={String(payments.length)}
          subtext="Includes reversed entries"
          icon={<Receipt className="w-5 h-5" />}
          tone="primary"
          onClick={() => navigate("/payments/receipts")}
        />
        <StatCard
          label="Remaining Dues"
          value={formatINR(totalOutstanding)}
          subtext="Across active bills"
          icon={<CheckCircle2 className="w-5 h-5" />}
          tone="secondary"
          onClick={() => navigate("/finance/dues")}
        />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <Card
          title="Monthly Collection Trend"
          subtitle="Billed vs Collected (in ₹)"
          className="lg:col-span-2"
        >
          <SvgBarChart
            data={MONTHLY_COLLECTION_CHART}
          />
          <div className="flex items-center gap-5 mt-3 text-xs text-on-surface-variant">
            <span className="inline-flex items-center gap-1.5">
              <span className="w-3 h-3 rounded-sm bg-primary inline-block" /> Billed
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-3 h-3 rounded-sm bg-secondary inline-block" /> Collected
            </span>
          </div>
        </Card>

        <Card title="Collection by Payment Mode" subtitle="Active non-reversed receipts">
          <div className="space-y-3">
            {byMode.map(([mode, amt]) => {
              const pct = totalCollected > 0 ? Math.round((amt / totalCollected) * 100) : 0;
              return (
                <div key={mode} className="space-y-1">
                  <div className="flex justify-between text-xs">
                    <span className="font-medium text-on-surface">{mode}</span>
                    <span className="tabular-nums text-on-surface-variant">
                      {formatINR(amt)} ({pct}%)
                    </span>
                  </div>
                  <div className="h-2 rounded-full bg-surface-subtle overflow-hidden">
                    <div className="h-full bg-secondary rounded-full" style={{ width: `${pct}%` }} />
                  </div>
                </div>
              );
            })}
          </div>
        </Card>
      </div>

      <Card
        title="Recent Payments"
        subtitle="Click any receipt to inspect component allocations"
        headerAction={
          <button
            type="button"
            onClick={() => navigate("/payments")}
            className="text-xs font-medium text-primary hover:underline"
          >
            View All →
          </button>
        }
      >
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-outline text-xs uppercase text-text-secondary bg-surface-subtle/60">
                <th className="px-3 py-2 text-left">Receipt No</th>
                <th className="px-3 py-2 text-left">Flat</th>
                <th className="px-3 py-2 text-left">Member</th>
                <th className="px-3 py-2 text-left">Mode</th>
                <th className="px-3 py-2 text-right">Amount</th>
                <th className="px-3 py-2 text-left">Status</th>
                <th className="px-3 py-2 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-outline">
              {payments.slice(0, 5).map((p) => (
                <tr key={p.id} className="hover:bg-surface-subtle/40">
                  <td className="px-3 py-2.5 font-mono text-xs font-medium text-primary">{p.receiptNumber}</td>
                  <td className="px-3 py-2.5 font-medium">{p.flatNumber}</td>
                  <td className="px-3 py-2.5 text-on-surface-variant">{p.memberName}</td>
                  <td className="px-3 py-2.5">{p.mode}</td>
                  <td className="px-3 py-2.5 text-right tabular-nums font-medium">{formatINR(p.amount)}</td>
                  <td className="px-3 py-2.5">
                    <StatusBadge label={p.status} tone={paymentStatusTone(p.status)} dot />
                  </td>
                  <td className="px-3 py-2.5 text-right">
                    <button
                      type="button"
                      onClick={() => navigate(`/payments/${p.id}`)}
                      className="text-xs font-medium text-primary hover:underline"
                    >
                      Inspect
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

export function PaymentsListingPage() {
  const { payments, setPayments, setBills, setLedgerEntries, addAuditLog } = useAppState();
  const { showToast } = useToast();
  const navigate = useNavigate();
  const [statusFilter, setStatusFilter] = useState<string>("All");
  const [modeFilter, setModeFilter] = useState<string>("All");
  const [reverseTarget, setReverseTarget] = useState<PaymentRecord | null>(null);

  const filtered = useMemo(
    () =>
      payments.filter(
        (p) =>
          (statusFilter === "All" || p.status === statusFilter) &&
          (modeFilter === "All" || p.mode === modeFilter)
      ),
    [payments, statusFilter, modeFilter]
  );

  const columns: TableColumn<PaymentRecord>[] = [
    {
      key: "receiptNumber",
      header: "Receipt No",
      sortValue: (r) => r.receiptNumber,
      render: (r) => <span className="font-mono text-xs font-semibold text-primary">{r.receiptNumber}</span>,
    },
    {
      key: "date",
      header: "Date",
      sortValue: (r) => r.date,
      render: (r) => <span className="text-xs text-on-surface-variant">{formatDateIN(r.date)}</span>,
    },
    {
      key: "flat",
      header: "Flat & Member",
      sortValue: (r) => r.flatNumber,
      render: (r) => (
        <div>
          <div className="font-medium text-on-surface">{r.flatNumber}</div>
          <div className="text-xs text-on-surface-variant">{r.memberName}</div>
        </div>
      ),
    },
    {
      key: "mode",
      header: "Mode / Ref",
      sortValue: (r) => r.mode,
      render: (r) => (
        <div>
          <div className="text-xs font-medium">{r.mode}</div>
          <div className="text-[11px] font-mono text-text-secondary">{r.referenceNo}</div>
        </div>
      ),
    },
    {
      key: "amount",
      header: "Amount",
      align: "right",
      sortValue: (r) => r.amount,
      render: (r) => <span className="tabular-nums font-semibold">{formatINR(r.amount)}</span>,
    },
    {
      key: "status",
      header: "Status",
      sortValue: (r) => r.status,
      render: (r) => <StatusBadge label={r.status} tone={paymentStatusTone(r.status)} dot />,
    },
    {
      key: "actions",
      header: "Actions",
      align: "right",
      render: (r) => (
        <div className="inline-flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => navigate(`/payments/${r.id}`)}
            className="inline-flex items-center gap-1 px-2.5 py-1 text-xs rounded border border-outline bg-surface-card hover:bg-surface-subtle"
          >
            <Eye className="w-3.5 h-3.5" />
            Details
          </button>
          {r.status === "Pending Review" && (
            <button
              type="button"
              onClick={() => {
                setPayments((prev) =>
                  prev.map((item) => (item.id === r.id ? { ...item, status: "Verified" } : item))
                );
                addAuditLog("Verified Payment", "Payments", `Verified receipt ${r.receiptNumber} (${r.flatNumber})`);
                showToast(`Receipt ${r.receiptNumber} marked Verified.`, "success");
              }}
              className="px-2.5 py-1 text-xs rounded bg-secondary text-white hover:bg-secondary-dark"
            >
              Verify
            </button>
          )}
          {r.status !== "Reversed" && (
            <button
              type="button"
              onClick={() => setReverseTarget(r)}
              className="p-1.5 rounded text-danger hover:bg-danger-container"
              title="Reverse Payment"
              aria-label={`Reverse ${r.receiptNumber}`}
            >
              <RotateCcw className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Payments Listing"
        subtitle="Search, filter, verify, or reverse society maintenance receipts."
        actions={
          <button
            type="button"
            onClick={() => navigate("/payments/record")}
            className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium rounded bg-primary text-white hover:bg-on-primary-container"
          >
            <Plus className="w-4 h-4" />
            Record Payment
          </button>
        }
      />

      <DataTable
        data={filtered}
        columns={columns}
        rowKey={(r) => r.id}
        searchPlaceholder="Search by receipt no, flat, member or reference..."
        searchFilter={(r, q) =>
          r.receiptNumber.toLowerCase().includes(q) ||
          r.flatNumber.toLowerCase().includes(q) ||
          r.memberName.toLowerCase().includes(q) ||
          r.referenceNo.toLowerCase().includes(q)
        }
        filterSlot={
          <div className="flex flex-wrap gap-2">
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="px-3 py-1.5 text-sm rounded border border-outline bg-surface-card"
              aria-label="Filter by status"
            >
              <option value="All">All Statuses</option>
              <option value="Verified">Verified</option>
              <option value="Pending Review">Pending Review</option>
              <option value="Reversed">Reversed</option>
            </select>
            <select
              value={modeFilter}
              onChange={(e) => setModeFilter(e.target.value)}
              className="px-3 py-1.5 text-sm rounded border border-outline bg-surface-card"
              aria-label="Filter by mode"
            >
              <option value="All">All Modes</option>
              <option value="UPI">UPI</option>
              <option value="NEFT">NEFT</option>
              <option value="Cheque">Cheque</option>
              <option value="Cash">Cash</option>
              <option value="GPAY">GPAY</option>
            </select>
          </div>
        }
      />

      <ConfirmDialog
        open={Boolean(reverseTarget)}
        onClose={() => setReverseTarget(null)}
        onConfirm={() => {
          if (!reverseTarget) return;
          setPayments((prev) =>
            prev.map((p) => (p.id === reverseTarget.id ? { ...p, status: "Reversed" } : p))
          );
          setBills((prev) =>
            prev.map((b) => {
              if (b.billNumber !== reverseTarget.billNumber) return b;
              const paidAmount = Math.max(0, b.paidAmount - reverseTarget.amount);
              const balanceDue = Math.max(0, b.totalPayable - paidAmount - b.creditApplied);
              return {
                ...b,
                paidAmount,
                balanceDue,
                status: balanceDue === 0 ? "Paid" : paidAmount > 0 ? "Partial" : "Pending",
              };
            })
          );
          setLedgerEntries((prev) => [
            {
              id: `ldg-rev-${Date.now()}`,
              date: "2026-12-27",
              flatNumber: reverseTarget.flatNumber,
              particulars: `Payment Reversal (${reverseTarget.receiptNumber})`,
              refNo: `${reverseTarget.receiptNumber}-REV`,
              debit: reverseTarget.amount,
              credit: 0,
              balance: reverseTarget.amount,
            },
            ...prev,
          ]);
          addAuditLog(
            "Reversed Payment",
            "Payments",
            `Demo reversal created for ${reverseTarget.receiptNumber} (${formatINR(reverseTarget.amount)})`
          );
          showToast(`Demo reversal recorded for ${reverseTarget.receiptNumber}.`, "info");
        }}
        title="Reverse Payment (Demo)"
        message={
          reverseTarget
            ? `Mark receipt ${reverseTarget.receiptNumber} (${formatINR(reverseTarget.amount)} for ${reverseTarget.flatNumber}) as Reversed?`
            : ""
        }
        confirmLabel="Reverse Receipt"
        danger
      />
    </div>
  );
}

export function RecordPaymentPage() {
  const { bills, setBills, payments, setPayments, setLedgerEntries, addAuditLog } = useAppState();
  const { showToast } = useToast();
  const navigate = useNavigate();

  const payableBills = bills.filter((b) => b.balanceDue > 0);
  const [selectedBillId, setSelectedBillId] = useState(payableBills[0]?.id ?? bills[0]?.id ?? "");
  const selectedBill = bills.find((b) => b.id === selectedBillId) ?? bills[0];

  const [date, setDate] = useState("2026-12-27");
  const [mode, setMode] = useState<PaymentRecord["mode"]>("UPI");
  const [referenceNo, setReferenceNo] = useState("");
  const [allocPrincipal, setAllocPrincipal] = useState(String(selectedBill?.previousPrincipal ?? 0));
  const [allocInterest, setAllocInterest] = useState(String(selectedBill?.interest ?? 0));
  const [allocCurrent, setAllocCurrent] = useState(String(selectedBill?.currentCharges ?? 0));
  const [error, setError] = useState("");

  const pAmt = Math.max(0, Number(allocPrincipal) || 0);
  const iAmt = Math.max(0, Number(allocInterest) || 0);
  const cAmt = Math.max(0, Number(allocCurrent) || 0);
  const totalAmount = pAmt + iAmt + cAmt;

  const handleBillChange = (id: string) => {
    setSelectedBillId(id);
    const b = bills.find((item) => item.id === id);
    if (b) {
      setAllocPrincipal(String(b.previousPrincipal));
      setAllocInterest(String(b.interest));
      setAllocCurrent(String(b.currentCharges));
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedBill) {
      setError("Select a valid bill.");
      return;
    }
    if (totalAmount <= 0) {
      setError("Total allocated payment amount must be greater than ₹0.");
      return;
    }
    if (!referenceNo.trim()) {
      setError("Transaction / Cheque reference number is required.");
      return;
    }
    setError("");
    const receiptNo = `RCP-2026-${String(payments.length + 1091)}`;
    const newPayment: PaymentRecord = {
      id: `pay-${Date.now()}`,
      receiptNumber: receiptNo,
      date,
      flatNumber: selectedBill.flatNumber,
      memberName: selectedBill.memberName,
      billNumber: selectedBill.billNumber,
      amount: totalAmount,
      mode,
      referenceNo: referenceNo.trim(),
      allocatedPrincipal: pAmt,
      allocatedInterest: iAmt,
      allocatedCurrent: cAmt,
      status: "Verified",
    };

    setPayments((prev) => [newPayment, ...prev]);
    const updatedBalance = Math.max(0, selectedBill.balanceDue - totalAmount);
    setBills((prev) =>
      prev.map((b) => {
        if (b.id !== selectedBill.id) return b;
        const paidAmount = b.paidAmount + totalAmount;
        const balanceDue = Math.max(0, b.totalPayable - paidAmount - b.creditApplied);
        return {
          ...b,
          paidAmount,
          balanceDue,
          status: balanceDue === 0 ? "Paid" : "Partial",
        };
      })
    );
    setLedgerEntries((prev) => [
      {
        id: `ldg-pay-${Date.now()}`,
        date,
        flatNumber: selectedBill.flatNumber,
        particulars: `Payment Received (${mode} · ${referenceNo.trim()})`,
        refNo: receiptNo,
        debit: 0,
        credit: totalAmount,
        balance: updatedBalance,
      },
      ...prev,
    ]);
    addAuditLog("Recorded Payment", "Payments", `Demo receipt ${receiptNo} for ${selectedBill.flatNumber}: ${formatINR(totalAmount)}`);
    showToast(`Demo receipt ${receiptNo} recorded (${formatINR(totalAmount)}).`, "success");
    navigate(`/payments/${newPayment.id}`);
  };

  return (
    <div className="space-y-6 max-w-3xl">
      <PageHeader
        title="Record Payment (Manual Allocation)"
        subtitle="Demo workflow: explicitly allocate payment across Principal, Interest, and Current Charges."
        actions={
          <button
            type="button"
            onClick={() => navigate("/payments")}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 text-sm rounded border border-outline-strong bg-surface-card hover:bg-surface-subtle"
          >
            <ArrowLeft className="w-4 h-4" />
            Back to Payments
          </button>
        }
      />

      <Card>
        <form onSubmit={handleSubmit} className="space-y-5">
          {error && (
            <div className="p-3 rounded border border-danger/30 bg-danger-container text-on-danger-container text-xs font-medium">
              {error}
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div className="sm:col-span-2">
              <label className="block text-xs font-medium text-on-surface-variant mb-1">
                Select Bill / Flat
              </label>
              <select
                value={selectedBillId}
                onChange={(e) => handleBillChange(e.target.value)}
                className="w-full px-3 py-2 text-sm rounded border border-outline bg-surface-card"
              >
                {bills.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.flatNumber} — {b.memberName} ({b.billNumber} · Due {formatINR(b.balanceDue)})
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Payment Date</label>
              <input
                type="date"
                value={date}
                onChange={(e) => setDate(e.target.value)}
                className="w-full px-3 py-2 text-sm rounded border border-outline bg-surface-card"
                required
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Payment Mode</label>
              <select
                value={mode}
                onChange={(e) => setMode(e.target.value as PaymentRecord["mode"])}
                className="w-full px-3 py-2 text-sm rounded border border-outline bg-surface-card"
              >
                <option value="UPI">UPI</option>
                <option value="NEFT">NEFT</option>
                <option value="Cheque">Cheque</option>
                <option value="Cash">Cash</option>
                <option value="GPAY">GPAY</option>
              </select>
            </div>

            <div className="sm:col-span-2">
              <label className="block text-xs font-medium text-on-surface-variant mb-1">
                UTR / Cheque / Reference Number
              </label>
              <input
                type="text"
                value={referenceNo}
                onChange={(e) => setReferenceNo(e.target.value)}
                placeholder="e.g. UTR-6359981201"
                className="w-full px-3 py-2 text-sm rounded border border-outline bg-surface-card"
                required
              />
            </div>
          </div>

          <div className="p-4 rounded-md bg-surface-subtle/60 border border-outline space-y-3">
            <div className="flex items-center justify-between">
              <h4 className="text-xs font-semibold uppercase tracking-wider text-on-surface-variant">
                Component Allocation (Explicit)
              </h4>
              <span className="text-xs text-text-secondary">
                Bill Due: <strong className="tabular-nums">{formatINR(selectedBill?.balanceDue ?? 0)}</strong>
              </span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <label className="block text-xs text-on-surface-variant mb-1">Principal (₹)</label>
                <input
                  type="number"
                  min={0}
                  value={allocPrincipal}
                  onChange={(e) => setAllocPrincipal(e.target.value)}
                  className="w-full px-3 py-2 text-sm rounded border border-outline bg-surface-card tabular-nums"
                />
              </div>
              <div>
                <label className="block text-xs text-on-surface-variant mb-1">Interest (₹)</label>
                <input
                  type="number"
                  min={0}
                  value={allocInterest}
                  onChange={(e) => setAllocInterest(e.target.value)}
                  className="w-full px-3 py-2 text-sm rounded border border-outline bg-surface-card tabular-nums"
                />
              </div>
              <div>
                <label className="block text-xs text-on-surface-variant mb-1">Current Charges (₹)</label>
                <input
                  type="number"
                  min={0}
                  value={allocCurrent}
                  onChange={(e) => setAllocCurrent(e.target.value)}
                  className="w-full px-3 py-2 text-sm rounded border border-outline bg-surface-card tabular-nums"
                />
              </div>
            </div>
            <div className="flex items-center justify-between pt-2 border-t border-outline text-sm font-semibold">
              <span>Total Payment Amount</span>
              <span className="tabular-nums text-primary text-base">{formatINR(totalAmount)}</span>
            </div>
          </div>

          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => navigate("/payments")}
              className="px-4 py-2 text-sm rounded border border-outline-strong bg-surface-card hover:bg-surface-subtle"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="px-5 py-2 text-sm font-medium rounded bg-primary text-white hover:bg-on-primary-container"
            >
              Save Demo Receipt
            </button>
          </div>
        </form>
      </Card>
    </div>
  );
}

export function PaymentDetailsPage() {
  const { paymentId } = useParams();
  const { payments } = useAppState();
  const { showToast } = useToast();
  const navigate = useNavigate();

  const payment = payments.find((p) => p.id === paymentId) ?? payments[0];

  if (!payment) {
    return (
      <Card>
        <p className="text-sm text-on-surface-variant">Payment record not found.</p>
      </Card>
    );
  }

  return (
    <div className="space-y-6 max-w-3xl">
      <PageHeader
        title={`Receipt ${payment.receiptNumber}`}
        subtitle={`Flat ${payment.flatNumber} · ${payment.memberName}`}
        actions={
          <>
            <button
              type="button"
              onClick={() => navigate("/payments")}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 text-sm rounded border border-outline-strong bg-surface-card hover:bg-surface-subtle"
            >
              <ArrowLeft className="w-4 h-4" />
              Back
            </button>
            <button
              type="button"
              onClick={() => showToast(`DOCX receipt export triggered for ${payment.receiptNumber} (Demo).`, "info")}
              className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium rounded bg-primary text-white hover:bg-on-primary-container"
            >
              <Download className="w-4 h-4" />
              Download DOCX Receipt
            </button>
          </>
        }
      />

      <Card>
        <div className="flex flex-wrap items-center justify-between gap-4 pb-4 border-b border-outline">
          <div>
            <div className="text-xs uppercase tracking-wider text-text-secondary">Amount Received</div>
            <div className="text-2xl font-bold text-on-surface tabular-nums mt-0.5">{formatINR(payment.amount)}</div>
          </div>
          <StatusBadge label={payment.status} tone={paymentStatusTone(payment.status)} dot />
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 gap-4 py-4 text-sm border-b border-outline">
          <div>
            <div className="text-xs text-text-secondary">Payment Date</div>
            <div className="font-medium mt-0.5">{formatDateIN(payment.date)}</div>
          </div>
          <div>
            <div className="text-xs text-text-secondary">Mode</div>
            <div className="font-medium mt-0.5">{payment.mode}</div>
          </div>
          <div>
            <div className="text-xs text-text-secondary">Reference No</div>
            <div className="font-mono text-xs font-medium mt-0.5">{payment.referenceNo}</div>
          </div>
          <div>
            <div className="text-xs text-text-secondary">Linked Bill</div>
            <div className="font-mono text-xs font-medium mt-0.5">{payment.billNumber}</div>
          </div>
          <div>
            <div className="text-xs text-text-secondary">Flat Unit</div>
            <div className="font-medium mt-0.5">{payment.flatNumber}</div>
          </div>
          <div>
            <div className="text-xs text-text-secondary">Member</div>
            <div className="font-medium mt-0.5">{payment.memberName}</div>
          </div>
        </div>

        <div className="pt-4 space-y-2">
          <div className="text-xs font-semibold uppercase tracking-wider text-on-surface-variant">
            Component Allocation Breakdown
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="p-3 rounded border border-outline bg-surface-subtle/50">
              <div className="text-xs text-text-secondary">Principal</div>
              <div className="text-base font-semibold tabular-nums mt-0.5">{formatINR(payment.allocatedPrincipal)}</div>
            </div>
            <div className="p-3 rounded border border-outline bg-surface-subtle/50">
              <div className="text-xs text-text-secondary">Interest</div>
              <div className="text-base font-semibold tabular-nums mt-0.5">{formatINR(payment.allocatedInterest)}</div>
            </div>
            <div className="p-3 rounded border border-outline bg-surface-subtle/50">
              <div className="text-xs text-text-secondary">Current Charges</div>
              <div className="text-base font-semibold tabular-nums mt-0.5">{formatINR(payment.allocatedCurrent)}</div>
            </div>
          </div>
          <p className="text-xs text-text-secondary pt-2">
            Download the DOCX file and export it as PDF using Microsoft Word or LibreOffice on your computer.
          </p>
        </div>
      </Card>
    </div>
  );
}

export function ReceiptsPage() {
  const { payments } = useAppState();
  const { showToast } = useToast();
  const [preview, setPreview] = useState<PaymentRecord | null>(null);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Payment Receipts"
        subtitle="Download DOCX receipts or inspect receipt previews. Local PDF export via Word or LibreOffice."
      />

      <div className="p-3 rounded-md border border-primary/20 bg-primary-container/35 text-xs text-on-primary-container">
        Download the DOCX file and export it as PDF using Microsoft Word or LibreOffice on your computer.
      </div>

      <DataTable
        data={payments}
        rowKey={(r) => r.id}
        searchPlaceholder="Search receipts..."
        searchFilter={(r, q) =>
          r.receiptNumber.toLowerCase().includes(q) ||
          r.flatNumber.toLowerCase().includes(q) ||
          r.memberName.toLowerCase().includes(q)
        }
        columns={[
          {
            key: "receipt",
            header: "Receipt No",
            sortValue: (r) => r.receiptNumber,
            render: (r) => <span className="font-mono text-xs font-semibold text-primary">{r.receiptNumber}</span>,
          },
          {
            key: "date",
            header: "Date",
            sortValue: (r) => r.date,
            render: (r) => <span className="text-xs">{formatDateIN(r.date)}</span>,
          },
          {
            key: "flat",
            header: "Flat & Member",
            render: (r) => `${r.flatNumber} · ${r.memberName}`,
          },
          {
            key: "amount",
            header: "Amount",
            align: "right",
            sortValue: (r) => r.amount,
            render: (r) => <span className="tabular-nums font-semibold">{formatINR(r.amount)}</span>,
          },
          {
            key: "status",
            header: "Status",
            render: (r) => <StatusBadge label={r.status} tone={paymentStatusTone(r.status)} dot />,
          },
          {
            key: "actions",
            header: "Actions",
            align: "right",
            render: (r) => (
              <div className="inline-flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setPreview(r)}
                  className="inline-flex items-center gap-1 px-2.5 py-1 text-xs rounded border border-outline bg-surface-card hover:bg-surface-subtle"
                >
                  <Printer className="w-3.5 h-3.5" />
                  Preview
                </button>
                <button
                  type="button"
                  onClick={() => showToast(`Downloading ${r.receiptNumber}.docx (Demo)`, "info")}
                  className="inline-flex items-center gap-1 px-2.5 py-1 text-xs rounded bg-primary text-white hover:bg-on-primary-container"
                >
                  <Download className="w-3.5 h-3.5" />
                  DOCX
                </button>
              </div>
            ),
          },
        ]}
      />

      <Modal
        open={Boolean(preview)}
        onClose={() => setPreview(null)}
        title={preview ? `Receipt Preview — ${preview.receiptNumber}` : ""}
        maxWidth="max-w-lg"
      >
        {preview && (
          <div className="space-y-4 text-sm">
            <div className="text-center border-b border-outline pb-3">
              <div className="font-bold text-base text-primary">GREENFIELD RESIDENCY CHS LTD.</div>
              <div className="text-xs text-text-secondary">Plot 14, Sector 18, Kharghar, Navi Mumbai 410210</div>
            </div>
            <div className="grid grid-cols-2 gap-2 text-xs">
              <div>Receipt No: <strong className="font-mono">{preview.receiptNumber}</strong></div>
              <div className="text-right">Date: <strong>{formatDateIN(preview.date)}</strong></div>
              <div>Received From: <strong>{preview.memberName} ({preview.flatNumber})</strong></div>
              <div className="text-right">Mode: <strong>{preview.mode}</strong></div>
            </div>
            <div className="p-3 rounded bg-surface-subtle border border-outline flex justify-between items-center font-semibold">
              <span>Amount Received ({preview.billNumber})</span>
              <span className="tabular-nums text-primary text-base">{formatINR(preview.amount)}</span>
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => {
                  showToast(`Downloading ${preview.receiptNumber}.docx (Demo)`, "info");
                  setPreview(null);
                }}
                className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-medium rounded bg-primary text-white"
              >
                <Download className="w-3.5 h-3.5" />
                Download DOCX
              </button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
