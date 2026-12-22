import { useCallback, useEffect, useState } from "react";
import axios from "axios";
import { Plus, Search, Eye, Download, RotateCcw, RefreshCw } from "lucide-react";
import { api } from "../api/client";
import { formatINR, formatPaise, parsePaise } from "../lib/format";
import type { BillItem, FlatItem, PaymentDetail, PaymentItem } from "../types/api";

function extractError(err: unknown, fallback: string): string {
  if (axios.isAxiosError(err)) {
    const detail = err.response?.data?.detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail) && detail[0]?.msg) return String(detail[0].msg);
  }
  return fallback;
}

export function PaymentsManagement() {
  const [payments, setPayments] = useState<PaymentItem[]>([]);
  const [flats, setFlats] = useState<FlatItem[]>([]);
  const [bills, setBills] = useState<BillItem[]>([]);
  const [search, setSearch] = useState("");
  const [modeFilter, setModeFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const [recordOpen, setRecordOpen] = useState(false);
  const [detail, setDetail] = useState<PaymentDetail | null>(null);
  const [downloading, setDownloading] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const params: Record<string, string> = {};
      if (search.trim()) params.search = search.trim();
      if (modeFilter) params.payment_mode = modeFilter;
      if (typeFilter) params.entry_type = typeFilter;

      const [payRes, flatRes, billRes] = await Promise.all([
        api.get<PaymentItem[]>("/payments", { params }),
        api.get<FlatItem[]>("/flats"),
        api.get<BillItem[]>("/billing/bills"),
      ]);
      setPayments(payRes.data);
      setFlats(flatRes.data);
      setBills(billRes.data);
    } catch (err) {
      setError(extractError(err, "Failed to load payments."));
    } finally {
      setLoading(false);
    }
  }, [search, modeFilter, typeFilter]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const openDetail = async (id: string) => {
    setError("");
    try {
      const res = await api.get<PaymentDetail>(`/payments/${id}`);
      setDetail(res.data);
    } catch (err) {
      setError(extractError(err, "Failed to load payment details."));
    }
  };

  const handleReceiptDownload = async (paymentId: string, receiptNo: string, format: "docx" | "pdf") => {
    setError("");
    setDownloading(`${paymentId}-${format}`);
    try {
      const res = await api.get<Blob>(`/payments/${paymentId}/receipt/download`, {
        params: { format },
        responseType: "blob",
      });
      const url = window.URL.createObjectURL(res.data);
      const a = document.createElement("a");
      a.href = url;
      a.download = `Receipt_${receiptNo}.${format}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
    } catch (err) {
      if (axios.isAxiosError(err) && err.response?.status === 503) {
        setError("PDF conversion is unavailable on this server. Use DOCX download instead.");
      } else {
        setError(extractError(err, `Failed to download ${format.toUpperCase()} receipt.`));
      }
    } finally {
      setDownloading(null);
    }
  };

  return (
    <div className="space-y-5">
      {/* Controls */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative w-60">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
            <input
              type="text"
              placeholder="Search receipt, flat, ref..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-full pl-9 pr-3 py-1.5 text-sm bg-white border border-slate-300 rounded-lg"
            />
          </div>
          <select
            aria-label="Filter by payment mode"
            value={modeFilter}
            onChange={(e) => setModeFilter(e.target.value)}
            className="px-3 py-1.5 text-sm bg-white border border-slate-300 rounded-lg"
          >
            <option value="">All Modes</option>
            <option value="CASH">Cash</option>
            <option value="CHEQUE">Cheque</option>
            <option value="NEFT">NEFT</option>
            <option value="GPAY">GPAY</option>
          </select>
          <select
            aria-label="Filter by entry type"
            value={typeFilter}
            onChange={(e) => setTypeFilter(e.target.value)}
            className="px-3 py-1.5 text-sm bg-white border border-slate-300 rounded-lg"
          >
            <option value="">All Types</option>
            <option value="payment">Normal Payments</option>
            <option value="reversal">Reversals</option>
            <option value="historical_import">Historical Imports</option>
          </select>
          <button
            type="button"
            onClick={loadData}
            aria-label="Refresh payments"
            className="p-2 border border-slate-300 bg-white rounded-lg text-slate-600 hover:bg-slate-50"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>

        <button
          type="button"
          onClick={() => {
            setSuccess("");
            setRecordOpen(true);
          }}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-sm font-medium rounded-lg bg-slate-900 text-white hover:bg-slate-800"
        >
          <Plus className="w-4 h-4" />
          <span>Record Payment</span>
        </button>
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

      {/* Payments Table */}
      <div className="bg-white rounded-xl border border-slate-200 overflow-x-auto">
        {loading ? (
          <div className="p-6 text-sm text-slate-500">Loading payments...</div>
        ) : payments.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">No payment records found.</div>
        ) : (
          <table className="w-full text-sm text-left">
            <thead className="bg-slate-50 border-b border-slate-200 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-3 py-3">Receipt No.</th>
                <th className="px-3 py-3">Payment Date</th>
                <th className="px-3 py-3">Flat / Resident</th>
                <th className="px-3 py-3 text-right">Amount</th>
                <th className="px-3 py-3">Mode / Ref</th>
                <th className="px-3 py-3">Allocation</th>
                <th className="px-3 py-3">Status</th>
                <th className="px-3 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200">
              {payments.map((p) => (
                <tr key={p.id} className="hover:bg-slate-50">
                  <td className="px-3 py-3 font-medium text-slate-900">{p.receipt_number}</td>
                  <td className="px-3 py-3 text-slate-600">{p.effective_payment_date}</td>
                  <td className="px-3 py-3">
                    <div className="font-medium text-slate-800">{p.flat_number || "—"}</div>
                    <div className="text-xs text-slate-500">{p.resident_name || "—"}</div>
                  </td>
                  <td className="px-3 py-3 text-right font-medium text-slate-900">
                    {formatINR(p.amount)}
                  </td>
                  <td className="px-3 py-3 text-xs text-slate-600">
                    <div>{p.payment_mode}</div>
                    <div className="text-slate-500">{p.reference_number || "—"}</div>
                  </td>
                  <td className="px-3 py-3">
                    <span
                      className={`inline-flex px-2 py-0.5 text-xs font-medium rounded-full ${
                        p.allocation_status === "unallocated"
                          ? "bg-amber-50 text-amber-800 border border-amber-200"
                          : "bg-slate-100 text-slate-700"
                      }`}
                    >
                      {p.allocation_mode === "UNALLOCATED_HISTORICAL" ? "Unallocated Historical" : p.allocation_mode}
                    </span>
                  </td>
                  <td className="px-3 py-3">
                    {p.entry_type === "reversal" ? (
                      <span className="inline-flex px-2 py-0.5 text-xs font-medium rounded-full bg-red-50 text-red-700">
                        Reversal Entry
                      </span>
                    ) : p.is_reversed ? (
                      <span className="inline-flex px-2 py-0.5 text-xs font-medium rounded-full bg-red-50 text-red-700">
                        Reversed
                      </span>
                    ) : (
                      <span className="inline-flex px-2 py-0.5 text-xs font-medium rounded-full bg-emerald-50 text-emerald-700">
                        Normal
                      </span>
                    )}
                  </td>
                  <td className="px-3 py-3 text-right space-x-2 whitespace-nowrap">
                    <button
                      type="button"
                      onClick={() => openDetail(p.id)}
                      className="inline-flex items-center gap-1 text-xs text-slate-600 hover:text-slate-900"
                    >
                      <Eye className="w-3.5 h-3.5" /> Details
                    </button>
                    {p.entry_type === "payment" && (
                      <button
                        type="button"
                        disabled={downloading === `${p.id}-docx`}
                        onClick={() => handleReceiptDownload(p.id, p.receipt_number, "docx")}
                        className="inline-flex items-center gap-1 text-xs text-slate-700 hover:text-slate-900"
                      >
                        <Download className="w-3.5 h-3.5" /> Receipt
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* Record Payment Modal */}
      {recordOpen && (
        <RecordPaymentModal
          flats={flats}
          bills={bills}
          onClose={() => setRecordOpen(false)}
          onRecorded={(msg) => {
            setRecordOpen(false);
            setSuccess(msg);
            loadData();
          }}
        />
      )}

      {/* Payment Detail & Reversal Modal */}
      {detail && (
        <PaymentDetailModal
          detail={detail}
          downloading={downloading}
          onDownload={handleReceiptDownload}
          onClose={() => setDetail(null)}
          onReversed={(msg) => {
            setDetail(null);
            setSuccess(msg);
            loadData();
          }}
        />
      )}
    </div>
  );
}

function RecordPaymentModal({
  flats,
  bills,
  onClose,
  onRecorded,
}: {
  flats: FlatItem[];
  bills: BillItem[];
  onClose: () => void;
  onRecorded: (msg: string) => void;
}) {
  const [flatId, setFlatId] = useState(flats[0]?.id ?? "");
  const eligibleBills = bills.filter(
    (b) =>
      b.flat_id === flatId &&
      b.balance_reconciled !== false &&
      b.status !== "paid" &&
      b.status !== "unreconciled_historical"
  );
  const [billId, setBillId] = useState(eligibleBills[0]?.id ?? "");
  const selectedBill = eligibleBills.find((b) => b.id === billId) ?? eligibleBills[0] ?? null;

  // Actual payment date MUST be entered manually by admin (never defaulted to today)
  const [effectiveDate, setEffectiveDate] = useState("");
  const [amount, setAmount] = useState("");
  const [paymentMode, setPaymentMode] = useState<"CASH" | "CHEQUE" | "NEFT" | "GPAY">("NEFT");
  const [referenceNumber, setReferenceNumber] = useState("");
  const [remarks, setRemarks] = useState("");

  // Manual 3-component allocation (zero automatic allocation)
  const [allocPrincipal, setAllocPrincipal] = useState("0.00");
  const [allocInterest, setAllocInterest] = useState("0.00");
  const [allocCurrent, setAllocCurrent] = useState("0.00");
  const [err, setErr] = useState("");
  const [submitting, setSubmitting] = useState(false);

  // Exact integer-paise validation (no JS float arithmetic)
  const amtP = parsePaise(amount);
  const pP = parsePaise(allocPrincipal);
  const iP = parsePaise(allocInterest);
  const cP = parsePaise(allocCurrent);

  const maxPP = selectedBill ? (parsePaise(selectedBill.previous_outstanding_principal) ?? 0) : 0;
  const maxIP = selectedBill ? (parsePaise(selectedBill.accumulated_interest) ?? 0) : 0;
  const maxCP = selectedBill
    ? (parsePaise(selectedBill.unpaid_current_charges ?? selectedBill.current_charges) ?? 0)
    : 0;

  const allocSumP = pP !== null && iP !== null && cP !== null ? pP + iP + cP : null;
  const remainingP = amtP !== null && allocSumP !== null ? amtP - allocSumP : null;

  const isAllocationValid =
    selectedBill !== null &&
    effectiveDate !== "" &&
    amtP !== null &&
    amtP > 0 &&
    pP !== null &&
    iP !== null &&
    cP !== null &&
    remainingP === 0 &&
    pP <= maxPP &&
    iP <= maxIP &&
    cP <= maxCP;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr("");
    if (!isAllocationValid || !selectedBill) {
      setErr("Complete all required fields and ensure manual allocations exactly equal the payment amount.");
      return;
    }
    if (
      !window.confirm(
        `Record payment of Rs. ${amount} on ${effectiveDate} for Flat ${selectedBill.flat_number}? This creates an immutable payment and receipt record.`
      )
    ) {
      return;
    }

    setSubmitting(true);
    try {
      const res = await api.post<{ receipt_number: string }>("/payments", {
        idempotency_key: crypto.randomUUID(),
        flat_id: flatId,
        bill_id: selectedBill.id,
        effective_payment_date: effectiveDate,
        amount: formatPaise(amtP!),
        payment_mode: paymentMode,
        reference_number: referenceNumber.trim() || null,
        remarks: remarks.trim() || null,
        manual_allocation: {
          principal_amount: formatPaise(pP!),
          interest_amount: formatPaise(iP!),
          current_charges_amount: formatPaise(cP!),
        },
      });
      onRecorded(`Payment recorded. Receipt issued: ${res.data.receipt_number}`);
    } catch (error) {
      setErr(extractError(error, "Failed to record payment."));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-slate-900/40 p-4">
      <div className="bg-white rounded-xl border border-slate-200 shadow-lg max-w-xl w-full max-h-[90vh] overflow-y-auto p-5 space-y-4 text-sm">
        <div className="flex items-center justify-between border-b pb-3">
          <h3 className="text-base font-semibold text-slate-900">Record Payment (Manual Allocation)</h3>
          <button type="button" onClick={onClose} className="text-slate-500">Close</button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          {err && <div className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-red-700">{err}</div>}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block font-medium text-slate-700 mb-1">Flat *</label>
              <select
                value={flatId}
                onChange={(e) => {
                  const nextFlat = e.target.value;
                  setFlatId(nextFlat);
                  const nextBill = bills.find(
                    (b) => b.flat_id === nextFlat && b.balance_reconciled !== false && b.status !== "paid"
                  );
                  setBillId(nextBill?.id ?? "");
                }}
                className="w-full border border-slate-300 rounded-lg px-3 py-2"
                required
              >
                {flats.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.flat_number} {f.associated_resident_name ? `— ${f.associated_resident_name}` : ""}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block font-medium text-slate-700 mb-1">Bill *</label>
              <select
                value={selectedBill?.id ?? ""}
                onChange={(e) => setBillId(e.target.value)}
                className="w-full border border-slate-300 rounded-lg px-3 py-2"
                required
              >
                {eligibleBills.length === 0 ? (
                  <option value="">No eligible reconciled bills</option>
                ) : (
                  eligibleBills.map((b) => (
                    <option key={b.id} value={b.id}>
                      #{b.bill_number} ({b.bill_month_label}) — Due {formatINR(b.balance_due)}
                    </option>
                  ))
                )}
              </select>
            </div>
          </div>

          {selectedBill && (
            <div className="rounded-lg bg-slate-50 border border-slate-200 p-3 grid grid-cols-3 gap-2 text-xs">
              <div>
                <div className="text-slate-500">Prev. Principal</div>
                <div className="font-semibold text-slate-900">
                  {formatINR(selectedBill.previous_outstanding_principal)}
                </div>
              </div>
              <div>
                <div className="text-slate-500">Accum. Interest</div>
                <div className="font-semibold text-slate-900">
                  {formatINR(selectedBill.accumulated_interest)}
                </div>
              </div>
              <div>
                <div className="text-slate-500">Unpaid Current</div>
                <div className="font-semibold text-slate-900">
                  {formatINR(selectedBill.unpaid_current_charges ?? selectedBill.current_charges)}
                </div>
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label className="block font-medium text-slate-700 mb-1">Actual Payment Date *</label>
              <input
                type="date"
                value={effectiveDate}
                onChange={(e) => setEffectiveDate(e.target.value)}
                required
                className="w-full border border-slate-300 rounded-lg px-3 py-2"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700 mb-1">Amount Received (Rs.) *</label>
              <input
                type="text"
                inputMode="decimal"
                placeholder="0.00"
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
                required
                className="w-full border border-slate-300 rounded-lg px-3 py-2"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700 mb-1">Mode *</label>
              <select
                value={paymentMode}
                onChange={(e) => setPaymentMode(e.target.value as "CASH" | "CHEQUE" | "NEFT" | "GPAY")}
                className="w-full border border-slate-300 rounded-lg px-3 py-2"
              >
                <option value="CASH">Cash</option>
                <option value="CHEQUE">Cheque</option>
                <option value="NEFT">NEFT</option>
                <option value="GPAY">GPAY</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block font-medium text-slate-700 mb-1">Cheque / Transaction Ref</label>
              <input
                value={referenceNumber}
                onChange={(e) => setReferenceNumber(e.target.value)}
                className="w-full border border-slate-300 rounded-lg px-3 py-2"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700 mb-1">Remarks</label>
              <input
                value={remarks}
                onChange={(e) => setRemarks(e.target.value)}
                className="w-full border border-slate-300 rounded-lg px-3 py-2"
              />
            </div>
          </div>

          {/* Manual Allocation Inputs */}
          <div className="border-t pt-3 space-y-3">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-slate-900">Manual Allocation Breakdown</span>
              <span
                className={`text-xs font-medium ${
                  remainingP === 0 ? "text-emerald-700" : "text-amber-700"
                }`}
              >
                Remaining Unallocated:{" "}
                {remainingP !== null ? `Rs. ${formatPaise(remainingP)}` : "Invalid input"}
              </span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">
                  1. Previous Principal
                </label>
                <input
                  type="text"
                  inputMode="decimal"
                  value={allocPrincipal}
                  onChange={(e) => setAllocPrincipal(e.target.value)}
                  className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                />
                {pP !== null && pP > maxPP && (
                  <p className="text-xs text-red-600 mt-0.5">Exceeds principal balance</p>
                )}
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">
                  2. Accumulated Interest
                </label>
                <input
                  type="text"
                  inputMode="decimal"
                  value={allocInterest}
                  onChange={(e) => setAllocInterest(e.target.value)}
                  className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                />
                {iP !== null && iP > maxIP && (
                  <p className="text-xs text-red-600 mt-0.5">Exceeds interest balance</p>
                )}
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">
                  3. Current Charges
                </label>
                <input
                  type="text"
                  inputMode="decimal"
                  value={allocCurrent}
                  onChange={(e) => setAllocCurrent(e.target.value)}
                  className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5"
                />
                {cP !== null && cP > maxCP && (
                  <p className="text-xs text-red-600 mt-0.5">Exceeds current charges</p>
                )}
              </div>
            </div>
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={onClose} className="px-3 py-1.5 border rounded-lg">
              Cancel
            </button>
            <button
              type="submit"
              disabled={!isAllocationValid || submitting}
              className="px-4 py-1.5 bg-slate-900 text-white rounded-lg hover:bg-slate-800 disabled:opacity-40"
            >
              {submitting ? "Recording..." : "Record Payment"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

function PaymentDetailModal({
  detail,
  downloading,
  onDownload,
  onClose,
  onReversed,
}: {
  detail: PaymentDetail;
  downloading: string | null;
  onDownload: (paymentId: string, receiptNo: string, format: "docx" | "pdf") => void;
  onClose: () => void;
  onReversed: (msg: string) => void;
}) {
  const [reverseOpen, setReverseOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [revErr, setRevErr] = useState("");
  const [reversing, setReversing] = useState(false);

  const canReverse = detail.entry_type === "payment" && detail.reversal === null;

  const handleReverse = async (e: React.FormEvent) => {
    e.preventDefault();
    setRevErr("");
    if (reason.trim().length < 3) {
      setRevErr("Please enter a meaningful reversal reason (at least 3 characters).");
      return;
    }
    if (!window.confirm("Create an immutable reversal entry for this payment? The original record will be preserved.")) {
      return;
    }
    setReversing(true);
    try {
      const res = await api.post<{ receipt_number: string }>(`/payments/${detail.id}/reverse`, {
        idempotency_key: crypto.randomUUID(),
        reason: reason.trim(),
      });
      onReversed(`Payment reversed via immutable entry ${res.data.receipt_number}.`);
    } catch (error) {
      setRevErr(extractError(error, "Failed to reverse payment."));
    } finally {
      setReversing(false);
    }
  };

  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-slate-900/40 p-4">
      <div className="bg-white rounded-xl border border-slate-200 shadow-lg max-w-lg w-full max-h-[90vh] overflow-y-auto p-5 space-y-4 text-sm">
        <div className="flex items-center justify-between border-b pb-3">
          <h3 className="text-base font-semibold text-slate-900">
            Receipt {detail.receipt_number}
          </h3>
          <button type="button" onClick={onClose} className="text-slate-500">Close</button>
        </div>

        <div className="space-y-1.5">
          <DetailRow label="Flat / Resident" value={`${detail.flat_number} — ${detail.resident_name || "—"}`} />
          <DetailRow label="Associated Bill" value={`#${detail.bill_number} (${detail.bill_month_label})`} />
          <DetailRow label="Actual Payment Date" value={detail.effective_payment_date} />
          <DetailRow label="Recorded Timestamp" value={new Date(detail.recorded_at).toLocaleString()} />
          <DetailRow label="Amount" value={formatINR(detail.amount)} />
          <DetailRow label="Mode / Reference" value={`${detail.payment_mode} / ${detail.reference_number || "N/A"}`} />
          <DetailRow label="Allocation Mode" value={`${detail.allocation_mode} (v${detail.policy_version})`} />
          {detail.remarks && <DetailRow label="Remarks" value={detail.remarks} />}
        </div>

        <div className="border-t pt-3">
          <div className="text-xs font-semibold uppercase text-slate-500 mb-1.5">Allocation Breakdown</div>
          {detail.allocation_mode === "UNALLOCATED_HISTORICAL" ? (
            <p className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-lg p-2.5">
              Unallocated historical import — no component allocations were fabricated.
            </p>
          ) : detail.allocations.length === 0 ? (
            <p className="text-slate-500 text-xs">No allocation lines.</p>
          ) : (
            <div className="space-y-1">
              {detail.allocations.map((a) => (
                <DetailRow key={a.id} label={a.bucket.replace(/_/g, " ")} value={formatINR(a.amount)} />
              ))}
            </div>
          )}
        </div>

        {detail.reversal && (
          <div className="border-t pt-3">
            <div className="text-xs font-semibold uppercase text-red-700 mb-1">Reversal Record</div>
            <div className="text-xs bg-red-50 border border-red-200 rounded-lg p-2.5 space-y-1 text-red-900">
              <div>Reversal Ref: {detail.reversal.receipt_number}</div>
              <div>Reason: {detail.reversal.reason}</div>
              <div>By: {detail.reversal.recorded_by || "admin"}</div>
            </div>
          </div>
        )}

        {reverseOpen && canReverse && (
          <form onSubmit={handleReverse} className="border-t pt-3 space-y-2">
            {revErr && <div className="text-xs text-red-700">{revErr}</div>}
            <label className="block text-xs font-medium text-slate-700">Reversal Reason *</label>
            <input
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="e.g. Cheque dishonored / data entry correction"
              required
              className="w-full border border-slate-300 rounded-lg px-3 py-1.5 text-sm"
            />
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setReverseOpen(false)} className="px-3 py-1 text-xs border rounded-lg">
                Cancel
              </button>
              <button
                type="submit"
                disabled={reversing}
                className="px-3 py-1 text-xs bg-red-600 text-white rounded-lg hover:bg-red-700 disabled:opacity-50"
              >
                {reversing ? "Reversing..." : "Confirm Reversal"}
              </button>
            </div>
          </form>
        )}

        <div className="flex flex-wrap justify-between gap-2 border-t pt-3">
          {canReverse && !reverseOpen ? (
            <button
              type="button"
              onClick={() => setReverseOpen(true)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs border border-red-300 text-red-700 rounded-lg hover:bg-red-50"
            >
              <RotateCcw className="w-3.5 h-3.5" /> Reverse Payment
            </button>
          ) : (
            <div />
          )}

          {detail.entry_type === "payment" && (
            <div className="flex gap-2">
              <button
                type="button"
                disabled={downloading === `${detail.id}-docx`}
                onClick={() => onDownload(detail.id, detail.receipt_number, "docx")}
                className="inline-flex items-center gap-1 px-3 py-1.5 text-xs border border-slate-300 rounded-lg hover:bg-slate-50"
              >
                <Download className="w-3.5 h-3.5" /> Receipt DOCX
              </button>
              <button
                type="button"
                disabled={downloading === `${detail.id}-pdf`}
                onClick={() => onDownload(detail.id, detail.receipt_number, "pdf")}
                className="inline-flex items-center gap-1 px-3 py-1.5 text-xs bg-slate-900 text-white rounded-lg hover:bg-slate-800"
              >
                <Download className="w-3.5 h-3.5" /> Receipt PDF
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function DetailRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between py-0.5">
      <span className="text-slate-500 capitalize">{label}</span>
      <span className="font-medium text-slate-900 text-right">{value}</span>
    </div>
  );
}
