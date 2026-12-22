import { useCallback, useEffect, useState } from "react";
import axios from "axios";
import { Plus, CalendarCheck, Download, Eye, Search, RefreshCw } from "lucide-react";
import { api } from "../api/client";
import { formatINR } from "../lib/format";
import type { BillItem, BulkBillGenerateResult, FlatItem } from "../types/api";

const CHARGE_HEAD_DEFS = [
  { code: "maintenance_charges", label: "Maintenance Charges" },
  { code: "sinking_fund", label: "Sinking Fund" },
  { code: "general_fund", label: "General Fund" },
  { code: "parking_charges", label: "Parking Charges" },
  { code: "non_occupancy_charges", label: "Non-Occupancy Charges" },
  { code: "late_payment_charges", label: "Late Payment Charges" },
  { code: "repair_fund", label: "Repair Fund" },
  { code: "other_charges", label: "Other Charges" },
] as const;

function extractError(err: unknown, fallback: string): string {
  if (axios.isAxiosError(err)) {
    const detail = err.response?.data?.detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail) && detail[0]?.msg) return String(detail[0].msg);
  }
  return fallback;
}

export function BillsManagement() {
  const [bills, setBills] = useState<BillItem[]>([]);
  const [flats, setFlats] = useState<FlatItem[]>([]);
  const [search, setSearch] = useState("");
  const [monthFilter, setMonthFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const [selectedBillIds, setSelectedBillIds] = useState<string[]>([]);
  const [generateOpen, setGenerateOpen] = useState(false);
  const [distributeOpen, setDistributeOpen] = useState(false);
  const [previewBill, setPreviewBill] = useState<BillItem | null>(null);
  const [downloading, setDownloading] = useState<string | null>(null);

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
      const [billsRes, flatsRes] = await Promise.all([
        api.get<BillItem[]>("/billing/bills", { params }),
        api.get<FlatItem[]>("/flats"),
      ]);
      setBills(billsRes.data);
      setFlats(flatsRes.data);
    } catch (err) {
      setError(extractError(err, "Failed to load bills."));
    } finally {
      setLoading(false);
    }
  }, [search, monthFilter, statusFilter]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleDownload = async (bill: BillItem, format: "docx" | "pdf") => {
    setError("");
    setDownloading(`${bill.id}-${format}`);
    try {
      const res = await api.get<Blob>(`/billing/bills/${bill.id}/download`, {
        params: { format },
        responseType: "blob",
      });
      const url = window.URL.createObjectURL(res.data);
      const a = document.createElement("a");
      a.href = url;
      a.download = `Bill_${bill.bill_number}.${format}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
    } catch (err) {
      if (axios.isAxiosError(err) && err.response?.status === 503) {
        setError("PDF conversion is unavailable on this server (LibreOffice not installed). Use DOCX download instead.");
      } else {
        setError(extractError(err, `Failed to download ${format.toUpperCase()} bill.`));
      }
    } finally {
      setDownloading(null);
    }
  };

  const toggleSelect = (id: string) => {
    setSelectedBillIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const undistributedSelected = bills.filter(
    (b) => selectedBillIds.includes(b.id) && b.distribution_status === "undistributed"
  );

  return (
    <div className="space-y-5">
      {/* Controls Bar */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative w-56">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
            <input
              type="text"
              placeholder="Search flat, bill no, resident..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-full pl-9 pr-3 py-1.5 text-sm bg-white border border-slate-300 rounded-lg"
            />
          </div>
          <input
            type="month"
            aria-label="Filter by billing month"
            value={monthFilter}
            onChange={(e) => setMonthFilter(e.target.value)}
            className="px-3 py-1.5 text-sm bg-white border border-slate-300 rounded-lg"
          />
          <select
            aria-label="Filter by status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="px-3 py-1.5 text-sm bg-white border border-slate-300 rounded-lg"
          >
            <option value="">All Statuses</option>
            <option value="undistributed">Draft / Undistributed</option>
            <option value="within_deadline">Distributed (Within Deadline)</option>
            <option value="overdue">Overdue</option>
            <option value="partial">Partially Paid</option>
            <option value="paid">Paid</option>
            <option value="unreconciled_historical">Unreconciled Historical</option>
          </select>
          <button
            type="button"
            onClick={loadData}
            aria-label="Refresh bills"
            className="p-2 border border-slate-300 bg-white rounded-lg text-slate-600 hover:bg-slate-50"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={undistributedSelected.length === 0}
            onClick={() => {
              setSuccess("");
              setDistributeOpen(true);
            }}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-sm font-medium rounded-lg border border-slate-300 bg-white text-slate-800 hover:bg-slate-50 disabled:opacity-40"
          >
            <CalendarCheck className="w-4 h-4" />
            <span>Record Distribution ({undistributedSelected.length})</span>
          </button>
          <button
            type="button"
            onClick={() => {
              setSuccess("");
              setGenerateOpen(true);
            }}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-sm font-medium rounded-lg bg-slate-900 text-white hover:bg-slate-800"
          >
            <Plus className="w-4 h-4" />
            <span>Generate Bills</span>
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

      {/* Bills Table */}
      <div className="bg-white rounded-xl border border-slate-200 overflow-x-auto">
        {loading ? (
          <div className="p-6 text-sm text-slate-500">Loading bills...</div>
        ) : bills.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">No bills found.</div>
        ) : (
          <table className="w-full text-sm text-left">
            <thead className="bg-slate-50 border-b border-slate-200 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-3 py-3 w-8"></th>
                <th className="px-3 py-3">Bill No.</th>
                <th className="px-3 py-3">Flat No.</th>
                <th className="px-3 py-3">Resident</th>
                <th className="px-3 py-3">Month</th>
                <th className="px-3 py-3">Bill Date</th>
                <th className="px-3 py-3">Distribution / Due</th>
                <th className="px-3 py-3 text-right">Original Total</th>
                <th className="px-3 py-3 text-right">Paid</th>
                <th className="px-3 py-3">Balance / Status</th>
                <th className="px-3 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200">
              {bills.map((b) => (
                <tr key={b.id} className="hover:bg-slate-50">
                  <td className="px-3 py-3">
                    {b.distribution_status === "undistributed" && (
                      <input
                        type="checkbox"
                        aria-label={`Select bill ${b.bill_number}`}
                        checked={selectedBillIds.includes(b.id)}
                        onChange={() => toggleSelect(b.id)}
                      />
                    )}
                  </td>
                  <td className="px-3 py-3 font-medium text-slate-900">{b.bill_number}</td>
                  <td className="px-3 py-3 text-slate-800">{b.flat_number || "—"}</td>
                  <td className="px-3 py-3 text-slate-600">{b.resident_name || "—"}</td>
                  <td className="px-3 py-3 text-slate-600">{b.bill_month_label}</td>
                  <td className="px-3 py-3 text-slate-600">{b.bill_date}</td>
                  <td className="px-3 py-3 text-xs text-slate-600">
                    {b.distribution_date ? (
                      <div>
                        <div>Dist: {b.distribution_date}</div>
                        <div className="text-slate-500">Due: {b.due_date}</div>
                      </div>
                    ) : (
                      <span className="text-amber-700">Not distributed</span>
                    )}
                  </td>
                  <td className="px-3 py-3 text-right font-medium text-slate-900">
                    {formatINR(b.total_payable)}
                  </td>
                  <td className="px-3 py-3 text-right text-slate-600">{formatINR(b.paid_amount)}</td>
                  <td className="px-3 py-3">
                    {!b.balance_reconciled || b.balance_due === null ? (
                      <span className="inline-flex px-2 py-0.5 text-xs font-medium rounded-full bg-amber-50 text-amber-800 border border-amber-200">
                        Unreconciled Historical
                      </span>
                    ) : (
                      <div>
                        <div className="font-medium text-slate-900">{formatINR(b.balance_due)}</div>
                        <BillStatusBadge status={b.status} />
                      </div>
                    )}
                  </td>
                  <td className="px-3 py-3 text-right space-x-2 whitespace-nowrap">
                    <button
                      type="button"
                      onClick={() => setPreviewBill(b)}
                      className="inline-flex items-center gap-1 text-xs text-slate-600 hover:text-slate-900"
                    >
                      <Eye className="w-3.5 h-3.5" /> Preview
                    </button>
                    <button
                      type="button"
                      disabled={downloading === `${b.id}-docx`}
                      onClick={() => handleDownload(b, "docx")}
                      className="inline-flex items-center gap-1 text-xs text-slate-700 hover:text-slate-900"
                    >
                      <Download className="w-3.5 h-3.5" /> DOCX
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* Generate Bills Modal */}
      {generateOpen && (
        <GenerateBillsModal
          flats={flats}
          onClose={() => setGenerateOpen(false)}
          onGenerated={(msg) => {
            setGenerateOpen(false);
            setSuccess(msg);
            loadData();
          }}
        />
      )}

      {/* Record Distribution Modal */}
      {distributeOpen && (
        <DistributeBillsModal
          bills={undistributedSelected}
          onClose={() => setDistributeOpen(false)}
          onDistributed={(msg) => {
            setDistributeOpen(false);
            setSelectedBillIds([]);
            setSuccess(msg);
            loadData();
          }}
        />
      )}

      {/* Bill Preview Modal */}
      {previewBill && (
        <BillPreviewModal
          bill={previewBill}
          downloading={downloading}
          onDownload={handleDownload}
          onClose={() => setPreviewBill(null)}
        />
      )}
    </div>
  );
}

function GenerateBillsModal({
  flats,
  onClose,
  onGenerated,
}: {
  flats: FlatItem[];
  onClose: () => void;
  onGenerated: (msg: string) => void;
}) {
  const [billMonth, setBillMonth] = useState("2027-01");
  const [billDate, setBillDate] = useState("2027-01-01");
  const [allFlats, setAllFlats] = useState(true);
  const [selectedFlats, setSelectedFlats] = useState<string[]>([]);
  const [charges, setCharges] = useState<Record<string, string>>({
    maintenance_charges: "750.00",
    sinking_fund: "130.00",
    general_fund: "0.00",
    parking_charges: "0.00",
    non_occupancy_charges: "0.00",
    late_payment_charges: "0.00",
    repair_fund: "0.00",
    other_charges: "0.00",
  });
  const [err, setErr] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr("");
    if (!billMonth || !billDate) {
      setErr("Billing month and bill date are required.");
      return;
    }
    if (!allFlats && selectedFlats.length === 0) {
      setErr("Select at least one flat or choose All Occupied Flats.");
      return;
    }

    const lineItems = CHARGE_HEAD_DEFS.map((c) => ({
      code: c.code,
      description: c.label,
      amount: charges[c.code]?.trim() || "0.00",
    })).filter((li) => Number(li.amount) > 0);

    if (lineItems.length === 0) {
      setErr("Enter at least one positive charge head.");
      return;
    }
    if (!window.confirm("Generate bills for the selected flats? Existing bills for this month will be skipped.")) {
      return;
    }

    const [y, m] = billMonth.split("-");
    setSubmitting(true);
    try {
      const res = await api.post<BulkBillGenerateResult>("/billing/bills/bulk-generate", {
        period_year: Number(y),
        period_month: Number(m),
        bill_date: billDate,
        flat_ids: allFlats ? null : selectedFlats,
        line_items: lineItems,
      });
      onGenerated(
        `Generated ${res.data.generated_count} bill(s); skipped ${res.data.skipped_count} existing bill(s).`
      );
    } catch (error) {
      setErr(extractError(error, "Failed to generate bills."));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-slate-900/40 p-4">
      <div className="bg-white rounded-xl border border-slate-200 shadow-lg max-w-xl w-full max-h-[90vh] overflow-y-auto p-5 space-y-4">
        <div className="flex items-center justify-between border-b pb-3">
          <h3 className="text-base font-semibold text-slate-900">Generate Maintenance Bills</h3>
          <button type="button" onClick={onClose} className="text-sm text-slate-500">Close</button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4 text-sm">
          {err && <div className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-red-700">{err}</div>}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-medium text-slate-700 mb-1">Billing Month *</label>
              <input
                type="month"
                value={billMonth}
                onChange={(e) => setBillMonth(e.target.value)}
                required
                className="w-full border border-slate-300 rounded-lg px-3 py-2"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700 mb-1">Bill Date *</label>
              <input
                type="date"
                value={billDate}
                onChange={(e) => setBillDate(e.target.value)}
                required
                className="w-full border border-slate-300 rounded-lg px-3 py-2"
              />
            </div>
          </div>

          <div className="space-y-2">
            <label className="inline-flex items-center gap-2 font-medium text-slate-700">
              <input type="checkbox" checked={allFlats} onChange={(e) => setAllFlats(e.target.checked)} />
              <span>All Occupied Flats</span>
            </label>
            {!allFlats && (
              <div className="max-h-32 overflow-y-auto border rounded-lg p-2 grid grid-cols-3 gap-1.5">
                {flats.map((f) => (
                  <label key={f.id} className="inline-flex items-center gap-1.5 text-xs">
                    <input
                      type="checkbox"
                      checked={selectedFlats.includes(f.id)}
                      onChange={() =>
                        setSelectedFlats((prev) =>
                          prev.includes(f.id) ? prev.filter((x) => x !== f.id) : [...prev, f.id]
                        )
                      }
                    />
                    <span>{f.flat_number}</span>
                  </label>
                ))}
              </div>
            )}
          </div>

          <div className="grid grid-cols-2 gap-3">
            {CHARGE_HEAD_DEFS.map((c) => (
              <div key={c.code}>
                <label className="block text-xs font-medium text-slate-600 mb-1">{c.label} (Rs.)</label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  value={charges[c.code]}
                  onChange={(e) => setCharges((prev) => ({ ...prev, [c.code]: e.target.value }))}
                  className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5 text-sm"
                />
              </div>
            ))}
          </div>

          <p className="text-xs text-slate-500">
            Generated bills start as <strong>Undistributed</strong>. Interest eligibility begins 31 days after the physical distribution date you record separately.
          </p>

          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={onClose} className="px-3 py-1.5 border rounded-lg">Cancel</button>
            <button
              type="submit"
              disabled={submitting}
              className="px-4 py-1.5 bg-slate-900 text-white rounded-lg hover:bg-slate-800 disabled:opacity-50"
            >
              {submitting ? "Generating..." : "Generate Bills"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

function DistributeBillsModal({
  bills,
  onClose,
  onDistributed,
}: {
  bills: BillItem[];
  onClose: () => void;
  onDistributed: (msg: string) => void;
}) {
  const [distributionDate, setDistributionDate] = useState("");
  const [err, setErr] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr("");
    if (!distributionDate) {
      setErr("Actual distribution date is required.");
      return;
    }
    if (
      !window.confirm(
        `Record physical distribution date ${distributionDate} for ${bills.length} bill(s)? The 30-day payment deadline will be calculated from this date.`
      )
    ) {
      return;
    }
    setSubmitting(true);
    try {
      const res = await api.post<{ distributed_count: number; distribution_date: string }>(
        "/billing/distributions",
        { bill_ids: bills.map((b) => b.id), distribution_date: distributionDate }
      );
      onDistributed(
        `Recorded distribution date ${res.data.distribution_date} for ${res.data.distributed_count} bill(s).`
      );
    } catch (error) {
      setErr(extractError(error, "Failed to record distribution date."));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-slate-900/40 p-4">
      <div className="bg-white rounded-xl border border-slate-200 shadow-lg max-w-md w-full p-5 space-y-4">
        <div className="flex items-center justify-between border-b pb-3">
          <h3 className="text-base font-semibold text-slate-900">Record Bill Distribution Date</h3>
          <button type="button" onClick={onClose} className="text-sm text-slate-500">Close</button>
        </div>
        <form onSubmit={handleSubmit} className="space-y-4 text-sm">
          {err && <div className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-red-700">{err}</div>}
          <p className="text-slate-600">
            Selected bills ({bills.length}): {bills.map((b) => `${b.flat_number} (#${b.bill_number})`).join(", ")}
          </p>
          <div>
            <label className="block font-medium text-slate-700 mb-1">Actual Physical Distribution Date *</label>
            <input
              type="date"
              value={distributionDate}
              onChange={(e) => setDistributionDate(e.target.value)}
              required
              className="w-full border border-slate-300 rounded-lg px-3 py-2"
            />
            <p className="text-xs text-slate-500 mt-1">
              Payment deadline = distribution date + 30 calendar days. Daily simple interest starts the day after the deadline.
            </p>
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={onClose} className="px-3 py-1.5 border rounded-lg">Cancel</button>
            <button
              type="submit"
              disabled={submitting}
              className="px-4 py-1.5 bg-slate-900 text-white rounded-lg hover:bg-slate-800 disabled:opacity-50"
            >
              {submitting ? "Saving..." : "Confirm Distribution"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

function BillPreviewModal({
  bill,
  downloading,
  onDownload,
  onClose,
}: {
  bill: BillItem;
  downloading: string | null;
  onDownload: (bill: BillItem, format: "docx" | "pdf") => void;
  onClose: () => void;
}) {
  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-slate-900/40 p-4">
      <div className="bg-white rounded-xl border border-slate-200 shadow-lg max-w-lg w-full max-h-[90vh] overflow-y-auto p-5 space-y-4 text-sm">
        <div className="flex items-center justify-between border-b pb-3">
          <h3 className="text-base font-semibold text-slate-900">
            Bill #{bill.bill_number} — {bill.flat_number}
          </h3>
          <button type="button" onClick={onClose} className="text-sm text-slate-500">Close</button>
        </div>

        <div className="space-y-1.5">
          <Row label="Resident" value={bill.resident_name || "—"} />
          <Row label="Billing Month" value={bill.bill_month_label} />
          <Row label="Bill Date" value={bill.bill_date} />
          <Row label="Distribution Date" value={bill.distribution_date || "Not distributed"} />
          <Row label="Payment Deadline" value={bill.due_date || "—"} />
          <Row label="Interest Start Date" value={bill.interest_accrual_start_date || "—"} />
        </div>

        <div className="border-t pt-3 space-y-1">
          <div className="text-xs font-semibold uppercase text-slate-500 mb-1">Current Charges</div>
          {bill.line_items.map((li) => (
            <Row key={li.code} label={li.description} value={formatINR(li.amount)} />
          ))}
          <Row label="Previous Principal Dues" value={formatINR(bill.previous_outstanding_principal)} />
          <Row label="Accumulated Interest" value={formatINR(bill.accumulated_interest)} />
          <Row label="Grand Total (Original Bill)" value={formatINR(bill.total_payable)} bold />
          <Row label="Amount Paid" value={formatINR(bill.paid_amount)} />
          <Row
            label="Balance Due"
            value={
              bill.balance_reconciled && bill.balance_due !== null
                ? formatINR(bill.balance_due)
                : "Unreconciled Historical"
            }
            bold
          />
          <div className="text-xs text-slate-500 pt-1">
            Amount in Words (Grand Total): <strong>{bill.original_amount_in_words}</strong>
          </div>
        </div>

        <div className="flex justify-end gap-2 border-t pt-3">
          <button
            type="button"
            disabled={downloading === `${bill.id}-docx`}
            onClick={() => onDownload(bill, "docx")}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 border border-slate-300 rounded-lg hover:bg-slate-50"
          >
            <Download className="w-4 h-4" /> Download DOCX
          </button>
          <button
            type="button"
            disabled={downloading === `${bill.id}-pdf`}
            onClick={() => onDownload(bill, "pdf")}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-slate-900 text-white rounded-lg hover:bg-slate-800"
          >
            <Download className="w-4 h-4" /> Download PDF
          </button>
        </div>
      </div>
    </div>
  );
}

function Row({ label, value, bold = false }: { label: string; value: string; bold?: boolean }) {
  return (
    <div className="flex justify-between py-0.5">
      <span className="text-slate-500">{label}</span>
      <span className={bold ? "font-semibold text-slate-900" : "text-slate-800"}>{value}</span>
    </div>
  );
}

function BillStatusBadge({ status }: { status: string }) {
  const styles: Record<string, string> = {
    undistributed: "bg-slate-100 text-slate-700",
    within_deadline: "bg-blue-50 text-blue-700",
    overdue: "bg-red-50 text-red-700",
    partial: "bg-amber-50 text-amber-700",
    paid: "bg-emerald-50 text-emerald-700",
  };
  return (
    <span className={`inline-flex px-2 py-0.5 text-xs font-medium rounded-full ${styles[status] || "bg-slate-100 text-slate-700"}`}>
      {status.replace(/_/g, " ")}
    </span>
  );
}
