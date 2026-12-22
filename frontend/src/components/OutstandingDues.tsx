import { useCallback, useEffect, useState } from "react";
import axios from "axios";
import { Search, RefreshCw, AlertTriangle } from "lucide-react";
import { api } from "../api/client";
import { formatINR, formatPaise, parsePaise } from "../lib/format";
import type {
  BillItem,
  DashboardSummary,
  InterestLedgerEntry,
  PendingReconciliationBill,
  PendingReconciliationPayment,
} from "../types/api";

type SubTab = "dues" | "ledger" | "reconciliation";

function extractError(err: unknown, fallback: string): string {
  if (axios.isAxiosError(err)) {
    const detail = err.response?.data?.detail;
    if (typeof detail === "string") return detail;
  }
  return fallback;
}

export function OutstandingDues() {
  const [subTab, setSubTab] = useState<SubTab>("dues");
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [bills, setBills] = useState<BillItem[]>([]);
  const [ledger, setLedger] = useState<InterestLedgerEntry[]>([]);
  const [pendingRecon, setPendingRecon] = useState<PendingReconciliationBill[]>([]);
  const [allocTarget, setAllocTarget] = useState<{ bill: PendingReconciliationBill; pay: PendingReconciliationPayment } | null>(null);
  const [dupTarget, setDupTarget] = useState<PendingReconciliationPayment | null>(null);
  const [success, setSuccess] = useState("");
  const [search, setSearch] = useState("");
  const [monthFilter, setMonthFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadData = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const params: Record<string, string | number> = {};
      if (search.trim()) params.search = search.trim();
      if (statusFilter) params.status = statusFilter;
      if (monthFilter) {
        const [y, m] = monthFilter.split("-");
        if (y && m) {
          params.period_year = Number(y);
          params.period_month = Number(m);
        }
      }
      const [sumRes, billsRes, ledgerRes, reconRes] = await Promise.all([
        api.get<DashboardSummary>("/summaries/overview"),
        api.get<BillItem[]>("/billing/bills", { params }),
        api.get<InterestLedgerEntry[]>("/billing/interest/ledger"),
        api.get<PendingReconciliationBill[]>("/reconciliation/pending"),
      ]);
      setSummary(sumRes.data);
      setBills(billsRes.data);
      setLedger(ledgerRes.data);
      setPendingRecon(reconRes.data);
    } catch (err) {
      setError(extractError(err, "Failed to load outstanding dues and interest ledger."));
    } finally {
      setLoading(false);
    }
  }, [search, monthFilter, statusFilter]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const q = search.trim().toLowerCase();
  const filteredLedger = q
    ? ledger.filter(
        (e) =>
          e.flat_number.toLowerCase().includes(q) ||
          e.bill_number.toLowerCase().includes(q) ||
          e.entry_type.toLowerCase().includes(q)
      )
    : ledger;

  return (
    <div className="space-y-5">
      {/* Sub-navigation & Filters */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
        <div className="inline-flex rounded-lg border border-slate-200 bg-white p-1">
          <button
            type="button"
            onClick={() => setSubTab("dues")}
            className={`px-3.5 py-1.5 text-sm font-medium rounded-md ${
              subTab === "dues" ? "bg-slate-900 text-white" : "text-slate-600 hover:text-slate-900"
            }`}
          >
            Outstanding Dues ({bills.length})
          </button>
          <button
            type="button"
            onClick={() => setSubTab("ledger")}
            className={`px-3.5 py-1.5 text-sm font-medium rounded-md ${
              subTab === "ledger" ? "bg-slate-900 text-white" : "text-slate-600 hover:text-slate-900"
            }`}
          >
            Interest Ledger ({filteredLedger.length})
          </button>
          <button
            type="button"
            onClick={() => setSubTab("reconciliation")}
            className={`px-3.5 py-1.5 text-sm font-medium rounded-md ${
              subTab === "reconciliation" ? "bg-slate-900 text-white" : "text-slate-600 hover:text-slate-900"
            }`}
          >
            Historical Reconciliation ({pendingRecon.length})
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative w-56">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
            <input
              type="text"
              placeholder="Search flat, resident, bill..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-full pl-9 pr-3 py-1.5 text-sm bg-white border border-slate-300 rounded-lg"
            />
          </div>
          {subTab === "dues" && (
            <>
              <input
                type="month"
                aria-label="Filter by billing period"
                value={monthFilter}
                onChange={(e) => setMonthFilter(e.target.value)}
                className="px-3 py-1.5 text-sm bg-white border border-slate-300 rounded-lg"
              />
              <select
                aria-label="Filter by outstanding status"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="px-3 py-1.5 text-sm bg-white border border-slate-300 rounded-lg"
              >
                <option value="">All Statuses</option>
                <option value="overdue">Overdue</option>
                <option value="partial">Partially Paid</option>
                <option value="within_deadline">Within Deadline</option>
                <option value="undistributed">Undistributed</option>
                <option value="paid">Fully Paid</option>
                <option value="unreconciled_historical">Unreconciled Historical</option>
              </select>
            </>
          )}
          <button
            type="button"
            onClick={loadData}
            aria-label="Refresh dues"
            className="p-2 border border-slate-300 bg-white rounded-lg text-slate-600 hover:bg-slate-50"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>
      </div>

      {success && (
        <div className="text-sm text-emerald-800 bg-emerald-50 border border-emerald-200 rounded-lg px-4 py-2.5">
          {success}
        </div>
      )}
      {error && (
        <div className="text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg px-4 py-2.5">
          {error}
        </div>
      )}

      {subTab === "dues" ? (
        <>
          {summary && (
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <SummaryTile
                label="Reconciled Outstanding Principal"
                value={formatINR(summary.outstanding_principal)}
              />
              <SummaryTile
                label="Reconciled Accumulated Interest"
                value={formatINR(summary.accumulated_interest)}
              />
              <SummaryTile
                label="Reconciled Total Balance Due"
                value={formatINR(summary.total_amount_due)}
              />
            </div>
          )}

          {summary && summary.unreconciled_bills > 0 && (
            <div className="bg-amber-50 border border-amber-200 rounded-xl p-4 flex items-start gap-3 text-sm">
              <AlertTriangle className="w-5 h-5 text-amber-700 shrink-0 mt-0.5" />
              <div className="text-amber-900">
                <strong>{summary.unreconciled_bills} unreconciled historical bill(s)</strong> (original total{" "}
                <strong>{formatINR(summary.unreconciled_original_total)}</strong>) are excluded from the reconciled
                totals above. Their <code>balance_due</code> remains unknown (<code>None</code>), not zero.
              </div>
            </div>
          )}

          <div className="bg-white rounded-xl border border-slate-200 overflow-x-auto">
            {loading ? (
              <div className="p-6 text-sm text-slate-500">Loading outstanding dues...</div>
            ) : bills.length === 0 ? (
              <div className="p-8 text-center text-sm text-slate-500">No matching bills found.</div>
            ) : (
              <table className="w-full text-xs sm:text-sm text-left">
                <thead className="bg-slate-50 border-b border-slate-200 text-xs uppercase text-slate-500">
                  <tr>
                    <th className="px-3 py-3">Flat / Resident</th>
                    <th className="px-3 py-3">Bill / Period</th>
                    <th className="px-3 py-3 text-right">Orig. Total</th>
                    <th className="px-3 py-3 text-right">Paid</th>
                    <th className="px-3 py-3 text-right">Principal</th>
                    <th className="px-3 py-3 text-right">Interest</th>
                    <th className="px-3 py-3 text-right">Unpaid Current</th>
                    <th className="px-3 py-3 text-right">Balance Due</th>
                    <th className="px-3 py-3">Dist / Deadline</th>
                    <th className="px-3 py-3">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200">
                  {bills.map((b) => (
                    <tr key={b.id} className="hover:bg-slate-50">
                      <td className="px-3 py-3">
                        <div className="font-medium text-slate-900">{b.flat_number || "—"}</div>
                        <div className="text-xs text-slate-500">{b.resident_name || "—"}</div>
                      </td>
                      <td className="px-3 py-3">
                        <div className="font-medium text-slate-800">#{b.bill_number}</div>
                        <div className="text-xs text-slate-500">{b.bill_month_label}</div>
                      </td>
                      <td className="px-3 py-3 text-right">{formatINR(b.total_payable)}</td>
                      <td className="px-3 py-3 text-right text-slate-600">{formatINR(b.paid_amount)}</td>
                      <td className="px-3 py-3 text-right">{formatINR(b.previous_outstanding_principal)}</td>
                      <td className="px-3 py-3 text-right">{formatINR(b.accumulated_interest)}</td>
                      <td className="px-3 py-3 text-right">
                        {formatINR(b.unpaid_current_charges ?? b.current_charges)}
                      </td>
                      <td className="px-3 py-3 text-right font-semibold text-slate-900">
                        {b.balance_reconciled && b.balance_due !== null ? (
                          formatINR(b.balance_due)
                        ) : (
                          <span className="text-amber-700 font-medium">Unreconciled</span>
                        )}
                      </td>
                      <td className="px-3 py-3 text-xs text-slate-600">
                        {b.distribution_date ? (
                          <div>
                            <div>Dist: {b.distribution_date}</div>
                            <div>Due: {b.due_date}</div>
                            {b.days_overdue !== null && b.days_overdue !== undefined && b.days_overdue > 0 && (
                              <div className="text-red-700 font-medium">{b.days_overdue} day(s) overdue</div>
                            )}
                          </div>
                        ) : (
                          <span className="text-slate-400">Undistributed</span>
                        )}
                      </td>
                      <td className="px-3 py-3 text-xs">
                        <span className="inline-flex px-2 py-0.5 rounded-full bg-slate-100 text-slate-700">
                          {b.balance_reconciled ? b.status.replace(/_/g, " ") : "unreconciled historical"}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </>
      ) : subTab === "ledger" ? (
        <div className="space-y-3">
          <p className="text-xs text-slate-500">
            Immutable daily simple-interest ledger (12% p.a., 360-day basis, principal only). Entries cannot be edited or deleted.
          </p>
          <div className="bg-white rounded-xl border border-slate-200 overflow-x-auto">
            {loading ? (
              <div className="p-6 text-sm text-slate-500">Loading interest ledger...</div>
            ) : filteredLedger.length === 0 ? (
              <div className="p-8 text-center text-sm text-slate-500">No interest ledger entries found.</div>
            ) : (
              <table className="w-full text-xs sm:text-sm text-left">
                <thead className="bg-slate-50 border-b border-slate-200 text-xs uppercase text-slate-500">
                  <tr>
                    <th className="px-3 py-3">Flat / Bill</th>
                    <th className="px-3 py-3">Accrual Period</th>
                    <th className="px-3 py-3">Entry Type</th>
                    <th className="px-3 py-3 text-right">Principal Base</th>
                    <th className="px-3 py-3 text-right">Rate</th>
                    <th className="px-3 py-3 text-right">Daily Interest</th>
                    <th className="px-3 py-3 text-right">Posted Interest</th>
                    <th className="px-3 py-3">Reason / Ref</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200">
                  {filteredLedger.map((e) => (
                    <tr key={e.id} className="hover:bg-slate-50">
                      <td className="px-3 py-3">
                        <div className="font-medium text-slate-900">{e.flat_number || "—"}</div>
                        <div className="text-xs text-slate-500">Bill #{e.bill_number || "—"}</div>
                      </td>
                      <td className="px-3 py-3 text-xs text-slate-600">
                        <div>
                          {e.period_start_date} to {e.period_end_date}
                        </div>
                        <div className="text-slate-500">{e.eligible_overdue_days} day(s)</div>
                      </td>
                      <td className="px-3 py-3">
                        <span className="inline-flex px-2 py-0.5 text-xs rounded-full bg-slate-100 text-slate-700">
                          {e.entry_type.replace(/_/g, " ")}
                        </span>
                      </td>
                      <td className="px-3 py-3 text-right">{formatINR(e.outstanding_principal_snapshot)}</td>
                      <td className="px-3 py-3 text-right">12%</td>
                      <td className="px-3 py-3 text-right">{formatINR(e.daily_interest_amount)}</td>
                      <td className="px-3 py-3 text-right font-semibold text-slate-900">
                        {formatINR(e.calculated_interest)}
                      </td>
                      <td className="px-3 py-3 text-xs text-slate-600">
                        <div>{e.trigger_type || "—"}</div>
                        {e.trigger_reference_id && (
                          <div className="text-slate-400 font-mono">{e.trigger_reference_id}</div>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </div>
      ) : (
        <div className="space-y-4">
          {pendingRecon.length === 0 ? (
            <div className="bg-white rounded-xl border border-slate-200 p-8 text-center text-sm text-slate-500">
              No unreconciled historical bills pending review.
            </div>
          ) : (
            pendingRecon.map((b) => (
              <div key={b.bill_id} className="bg-white rounded-xl border border-slate-200 p-5 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b pb-3">
                  <div>
                    <div className="font-semibold text-slate-900">
                      {b.flat_number} — Bill #{b.bill_number} ({b.bill_month_label})
                    </div>
                    <div className="text-xs text-slate-500">
                      Original Total: {formatINR(b.total_payable)} | Remaining Principal:{" "}
                      {formatINR(b.remaining_principal)} | Remaining Hist. Interest: {formatINR(b.remaining_interest)}{" "}
                      | Remaining Current: {formatINR(b.remaining_current_charges)}
                    </div>
                  </div>
                  <span className="px-2.5 py-0.5 text-xs font-medium rounded-full bg-amber-50 text-amber-800 border border-amber-200">
                    Unreconciled Historical
                  </span>
                </div>

                <div className="space-y-2">
                  {b.payments.map((p) => (
                    <div
                      key={p.id}
                      className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs"
                    >
                      <div>
                        <span className="font-semibold text-slate-900">{p.receipt_number}</span> •{" "}
                        {p.effective_payment_date} • <strong>{formatINR(p.amount)}</strong> ({p.payment_mode})
                        {p.possible_duplicate && p.duplicate_review_status === "pending_review" && (
                          <span className="ml-2 px-2 py-0.5 rounded-full bg-red-50 text-red-700 font-medium">
                            Suspected Duplicate
                          </span>
                        )}
                        <span className="ml-2 text-slate-500">Status: {p.allocation_status}</span>
                      </div>
                      <div className="flex gap-2">
                        {p.possible_duplicate && p.duplicate_review_status === "pending_review" && (
                          <button
                            type="button"
                            onClick={() => setDupTarget(p)}
                            className="px-2.5 py-1 rounded border border-amber-300 bg-amber-50 text-amber-900 font-medium hover:bg-amber-100"
                          >
                            Resolve Duplicate
                          </button>
                        )}
                        {p.allocation_status === "unallocated" &&
                          !(p.possible_duplicate && p.duplicate_review_status === "pending_review") && (
                            <button
                              type="button"
                              onClick={() => setAllocTarget({ bill: b, pay: p })}
                              className="px-2.5 py-1 rounded bg-slate-900 text-white font-medium hover:bg-slate-800"
                            >
                              Allocate Manually
                            </button>
                          )}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            ))
          )}
        </div>
      )}

      {allocTarget && (
        <HistoricalAllocateModal
          bill={allocTarget.bill}
          payment={allocTarget.pay}
          onClose={() => setAllocTarget(null)}
          onDone={(msg) => {
            setAllocTarget(null);
            setSuccess(msg);
            loadData();
          }}
        />
      )}

      {dupTarget && (
        <DuplicateResolveModal
          payment={dupTarget}
          onClose={() => setDupTarget(null)}
          onDone={(msg) => {
            setDupTarget(null);
            setSuccess(msg);
            loadData();
          }}
        />
      )}
    </div>
  );
}

function HistoricalAllocateModal({
  bill,
  payment,
  onClose,
  onDone,
}: {
  bill: PendingReconciliationBill;
  payment: PendingReconciliationPayment;
  onClose: () => void;
  onDone: (msg: string) => void;
}) {
  const [pVal, setPVal] = useState("0.00");
  const [iVal, setIVal] = useState("0.00");
  const [cVal, setCVal] = useState("0.00");
  const [reason, setReason] = useState("");
  const [err, setErr] = useState("");
  const [saving, setSaving] = useState(false);

  const payP = parsePaise(payment.amount) ?? 0;
  const pP = parsePaise(pVal);
  const iP = parsePaise(iVal);
  const cP = parsePaise(cVal);
  const maxPP = parsePaise(bill.remaining_principal) ?? 0;
  const maxIP = parsePaise(bill.remaining_interest) ?? 0;
  const maxCP = parsePaise(bill.remaining_current_charges) ?? 0;
  const remP = pP !== null && iP !== null && cP !== null ? payP - (pP + iP + cP) : null;
  const valid =
    remP === 0 &&
    pP !== null &&
    iP !== null &&
    cP !== null &&
    pP <= maxPP &&
    iP <= maxIP &&
    cP <= maxCP &&
    reason.trim().length >= 3;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!valid || pP === null || iP === null || cP === null) return;
    if (!window.confirm(`Allocate historical payment ${payment.receipt_number} (${formatINR(payment.amount)})?`)) return;
    setSaving(true);
    setErr("");
    try {
      const res = await api.post<{ balance_reconciled: boolean; balance_due: string | null }>(
        `/reconciliation/payments/${payment.id}/allocate`,
        {
          idempotency_key: crypto.randomUUID(),
          reason: reason.trim(),
          manual_allocation: {
            principal_amount: formatPaise(pP),
            interest_amount: formatPaise(iP),
            current_charges_amount: formatPaise(cP),
          },
        }
      );
      onDone(
        res.data.balance_reconciled
          ? `Bill #${bill.bill_number} fully reconciled (Balance Due: ${formatINR(res.data.balance_due)}).`
          : `Payment ${payment.receipt_number} allocated. Bill remains unreconciled until all payments are resolved.`
      );
    } catch (error) {
      setErr(extractError(error, "Failed to allocate historical payment."));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-slate-900/40 p-4">
      <div className="bg-white rounded-xl border border-slate-200 shadow-lg max-w-lg w-full p-5 space-y-4 text-sm">
        <div className="flex justify-between border-b pb-2">
          <h3 className="font-semibold">Allocate Historical Payment {payment.receipt_number}</h3>
          <button type="button" onClick={onClose} className="text-slate-500">Close</button>
        </div>
        <form onSubmit={handleSubmit} className="space-y-3">
          {err && <div className="p-2 bg-red-50 border border-red-200 text-red-700 rounded">{err}</div>}
          <div className="text-xs text-slate-600">
            Payment Amount: <strong>{formatINR(payment.amount)}</strong> | Remaining Unallocated:{" "}
            <strong>{remP !== null ? `Rs. ${formatPaise(remP)}` : "Invalid"}</strong>
          </div>
          <div className="grid grid-cols-3 gap-2">
            <div>
              <label className="block text-xs mb-1">Principal (Max {bill.remaining_principal})</label>
              <input value={pVal} onChange={(e) => setPVal(e.target.value)} className="w-full border rounded px-2 py-1" />
            </div>
            <div>
              <label className="block text-xs mb-1">Hist. Interest (Max {bill.remaining_interest})</label>
              <input value={iVal} onChange={(e) => setIVal(e.target.value)} className="w-full border rounded px-2 py-1" />
            </div>
            <div>
              <label className="block text-xs mb-1">Current (Max {bill.remaining_current_charges})</label>
              <input value={cVal} onChange={(e) => setCVal(e.target.value)} className="w-full border rounded px-2 py-1" />
            </div>
          </div>
          <div>
            <label className="block text-xs mb-1">Reconciliation Reason *</label>
            <input
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              required
              placeholder="e.g. Verified against society cashbook"
              className="w-full border rounded px-2.5 py-1.5"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={onClose} className="px-3 py-1.5 border rounded-lg">Cancel</button>
            <button type="submit" disabled={!valid || saving} className="px-4 py-1.5 bg-slate-900 text-white rounded-lg disabled:opacity-40">
              {saving ? "Saving..." : "Confirm Allocation"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

function DuplicateResolveModal({
  payment,
  onClose,
  onDone,
}: {
  payment: PendingReconciliationPayment;
  onClose: () => void;
  onDone: (msg: string) => void;
}) {
  const [decision, setDecision] = useState<"confirm_valid" | "void_duplicate">("void_duplicate");
  const [reason, setReason] = useState("");
  const [err, setErr] = useState("");
  const [saving, setSaving] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (reason.trim().length < 3) {
      setErr("Reason is required.");
      return;
    }
    if (!window.confirm(`Mark ${payment.receipt_number} as ${decision.replace("_", " ")}?`)) return;
    setSaving(true);
    setErr("");
    try {
      await api.post(`/reconciliation/payments/${payment.id}/resolve-duplicate`, {
        idempotency_key: crypto.randomUUID(),
        decision,
        reason: reason.trim(),
      });
      onDone(`Duplicate status resolved for ${payment.receipt_number}.`);
    } catch (error) {
      setErr(extractError(error, "Failed to resolve duplicate."));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-slate-900/40 p-4">
      <div className="bg-white rounded-xl border border-slate-200 shadow-lg max-w-md w-full p-5 space-y-4 text-sm">
        <div className="flex justify-between border-b pb-2">
          <h3 className="font-semibold">Resolve Suspected Duplicate ({payment.receipt_number})</h3>
          <button type="button" onClick={onClose} className="text-slate-500">Close</button>
        </div>
        <form onSubmit={handleSubmit} className="space-y-3">
          {err && <div className="p-2 bg-red-50 border border-red-200 text-red-700 rounded">{err}</div>}
          <div>
            <label className="block text-xs font-medium mb-1">Decision *</label>
            <select
              value={decision}
              onChange={(e) => setDecision(e.target.value as "confirm_valid" | "void_duplicate")}
              className="w-full border rounded px-2.5 py-1.5"
            >
              <option value="void_duplicate">Void as Duplicate (Exclude from totals)</option>
              <option value="confirm_valid">Confirm Valid Payment (Requires allocation)</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Reason *</label>
            <input
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              required
              placeholder="e.g. Verified duplicate row in imported sheet"
              className="w-full border rounded px-2.5 py-1.5"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={onClose} className="px-3 py-1.5 border rounded-lg">Cancel</button>
            <button type="submit" disabled={saving} className="px-4 py-1.5 bg-slate-900 text-white rounded-lg disabled:opacity-40">
              {saving ? "Saving..." : "Confirm"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

function SummaryTile({ label, value }: { label: string; value: string }) {
  return (
    <div className="bg-white rounded-xl border border-slate-200 p-4">
      <div className="text-xs text-slate-500">{label}</div>
      <div className="text-xl font-semibold text-slate-900 mt-1">{value}</div>
    </div>
  );
}
