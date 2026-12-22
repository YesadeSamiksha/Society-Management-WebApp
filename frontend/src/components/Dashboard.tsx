import { useCallback, useEffect, useState } from "react";
import { RefreshCw, AlertTriangle } from "lucide-react";
import { api } from "../api/client";
import { formatINR } from "../lib/format";
import type { DashboardSummary } from "../types/api";

export function Dashboard() {
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadSummary = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await api.get<DashboardSummary>("/summaries/overview");
      setSummary(res.data);
    } catch {
      setError("Failed to load dashboard summary. Please verify backend connectivity.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadSummary();
  }, [loadSummary]);

  if (loading) {
    return (
      <div className="space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {Array.from({ length: 6 }).map((_, i) => (
            <div key={i} className="bg-white rounded-xl border border-slate-200 p-5 h-24 animate-pulse" />
          ))}
        </div>
      </div>
    );
  }

  if (error || !summary) {
    return (
      <div className="bg-white rounded-xl border border-red-200 p-6 space-y-3">
        <p className="text-sm text-red-700">{error || "Summary data unavailable."}</p>
        <button
          type="button"
          onClick={loadSummary}
          className="inline-flex items-center gap-2 px-3 py-1.5 text-sm font-medium rounded-lg bg-slate-900 text-white hover:bg-slate-800"
        >
          <RefreshCw className="w-4 h-4" />
          Retry
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <p className="text-sm text-slate-500">
          Overview of society billing, collections, and reconciled balances.
        </p>
        <button
          type="button"
          onClick={loadSummary}
          className="inline-flex items-center gap-1.5 text-sm text-slate-700 border border-slate-300 bg-white px-3 py-1.5 rounded-lg hover:bg-slate-50"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          Refresh
        </button>
      </div>

      {/* Primary KPI Grid */}
      <section aria-label="Primary billing metrics" className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        <MetricCard label="Total Flats" value={String(summary.total_flats)} />
        <MetricCard
          label="Total Residents (Active)"
          value={summary.total_residents !== undefined ? String(summary.total_residents) : "Unavailable"}
        />
        <MetricCard label="Bills Generated" value={String(summary.total_bills)} />
        <MetricCard
          label="Payments Received"
          value={formatINR(summary.total_collected)}
          subtext={
            summary.total_payments !== undefined
              ? `${summary.total_payments} payment record(s)`
              : undefined
          }
        />
        <MetricCard
          label="Outstanding Principal (Reconciled)"
          value={formatINR(summary.outstanding_principal)}
          subtext="Excludes unreconciled historical bills"
        />
        <MetricCard
          label="Accumulated Interest (Reconciled)"
          value={formatINR(summary.accumulated_interest)}
          subtext="Excludes unreconciled historical bills"
        />
      </section>

      {/* Reconciled Bill Status Breakdown */}
      <section aria-label="Reconciled bill status" className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold text-slate-900">
            Reconciled Bill Status Breakdown
          </h3>
          <span className="text-sm text-slate-600">
            Reconciled Total Due: <strong className="text-slate-900">{formatINR(summary.total_amount_due)}</strong>
          </span>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <MiniStat label="Undistributed" value={summary.undistributed_bills} />
          <MiniStat label="Within Deadline" value={summary.within_deadline_bills} />
          <MiniStat label="Approaching Deadline" value={summary.approaching_deadline_bills} />
          <MiniStat label="Overdue" value={summary.overdue_bills} highlight={summary.overdue_bills > 0} />
        </div>
      </section>

      {/* Explicit Unreconciled Historical Records Notice */}
      {summary.unreconciled_bills > 0 && (
        <section
          aria-label="Unreconciled historical records"
          className="bg-amber-50 border border-amber-200 rounded-xl p-5 flex items-start gap-3"
        >
          <AlertTriangle className="w-5 h-5 text-amber-700 shrink-0 mt-0.5" />
          <div className="space-y-1 text-sm">
            <h3 className="font-semibold text-amber-900">
              Unreconciled Historical Bills Present ({summary.unreconciled_bills})
            </h3>
            <p className="text-amber-800">
              These imported bills have unallocated historical payments (<code>balance_due = None</code>) and are{" "}
              <strong>excluded</strong> from reconciled Outstanding Principal, Accumulated Interest, and Total Amount Due
              until reviewed. Original billed total across unreconciled records:{" "}
              <strong>{formatINR(summary.unreconciled_original_total)}</strong>.
            </p>
          </div>
        </section>
      )}
    </div>
  );
}

function MetricCard({
  label,
  value,
  subtext,
}: {
  label: string;
  value: string;
  subtext?: string;
}) {
  return (
    <div className="bg-white rounded-xl border border-slate-200 p-5">
      <div className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</div>
      <div className="text-2xl font-semibold text-slate-900 mt-1.5">{value}</div>
      {subtext && <div className="text-xs text-slate-500 mt-1">{subtext}</div>}
    </div>
  );
}

function MiniStat({
  label,
  value,
  highlight = false,
}: {
  label: string;
  value: number;
  highlight?: boolean;
}) {
  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-2.5">
      <div className="text-xs text-slate-500">{label}</div>
      <div className={`text-lg font-semibold mt-0.5 ${highlight ? "text-red-700" : "text-slate-900"}`}>
        {value}
      </div>
    </div>
  );
}
