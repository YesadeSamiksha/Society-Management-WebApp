import { useState } from "react";
import axios from "axios";
import { Upload, Download, CheckCircle2, AlertTriangle } from "lucide-react";
import { api } from "../api/client";
import type { ExcelImportCommitResponse, ExcelInspectResponse } from "../types/api";

const MAX_UPLOAD_BYTES = 4 * 1024 * 1024;

function extractError(err: unknown, fallback: string): string {
  if (axios.isAxiosError(err)) {
    const detail = err.response?.data?.detail;
    if (typeof detail === "string") return detail;
  }
  return fallback;
}

export function ExcelManagement() {
  const [file, setFile] = useState<File | null>(null);
  const [inspecting, setInspecting] = useState(false);
  const [committing, setCommitting] = useState(false);
  const [exporting, setExporting] = useState<string | null>(null);
  const [onDuplicate, setOnDuplicate] = useState<"skip" | "error">("skip");

  const [preview, setPreview] = useState<ExcelInspectResponse | null>(null);
  const [commitResult, setCommitResult] = useState<ExcelImportCommitResponse | null>(null);
  const [exportWarnings, setExportWarnings] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const handleInspect = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) {
      setError("Please select an .xlsm, .xlsx, or .csv file first.");
      return;
    }
    if (file.size > MAX_UPLOAD_BYTES) {
      setError("Selected file exceeds the 4 MB upload limit.");
      return;
    }
    setError("");
    setSuccess("");
    setCommitResult(null);
    setInspecting(true);
    try {
      const form = new FormData();
      form.append("file", file);
      const res = await api.post<ExcelInspectResponse>("/excel/inspect", form);
      setPreview(res.data);
    } catch (err) {
      setError(extractError(err, "Failed to inspect workbook."));
    } finally {
      setInspecting(false);
    }
  };

  const handleCommit = async () => {
    if (!preview) return;
    if (
      !window.confirm(
        `Commit ${preview.valid_rows} valid row(s) from ${preview.filename}? Historical bills will never be overwritten, and historical payments will be imported as unallocated for review.`
      )
    ) {
      return;
    }
    setError("");
    setSuccess("");
    setCommitting(true);
    try {
      const res = await api.post<ExcelImportCommitResponse>(`/excel/import/${preview.batch_id}`, {
        on_duplicate: onDuplicate,
      });
      setCommitResult(res.data);
      setSuccess(`Import batch committed (${res.data.bills_created} bill(s) created).`);
    } catch (err) {
      setError(extractError(err, "Failed to commit import batch."));
    } finally {
      setCommitting(false);
    }
  };

  const handleExport = async (fmt: "xlsm" | "xlsx" | "csv") => {
    setError("");
    setExportWarnings([]);
    setExporting(fmt);
    try {
      const res = await api.get<Blob>("/excel/export", {
        params: { format: fmt },
        responseType: "blob",
      });
      const warnHeader = res.headers["x-export-warnings"];
      if (typeof warnHeader === "string" && warnHeader.trim()) {
        setExportWarnings(warnHeader.split(" | "));
      }
      const url = window.URL.createObjectURL(res.data);
      const a = document.createElement("a");
      a.href = url;
      a.download = `society_billing_export.${fmt}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
    } catch (err) {
      setError(extractError(err, `Failed to export ${fmt.toUpperCase()} workbook.`));
    } finally {
      setExporting(null);
    }
  };

  return (
    <div className="space-y-6">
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

      {/* Export Section */}
      <section className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
        <div>
          <h3 className="text-base font-semibold text-slate-900">Export Billing Workbook</h3>
          <p className="text-sm text-slate-500 mt-0.5">
            XLSM export preserves the original template structure and VBA project without modifying the source template.
          </p>
        </div>

        <div className="flex flex-wrap gap-3">
          <button
            type="button"
            disabled={exporting !== null}
            onClick={() => handleExport("xlsm")}
            className="inline-flex items-center gap-2 px-4 py-2 text-sm font-medium rounded-lg bg-slate-900 text-white hover:bg-slate-800 disabled:opacity-50"
          >
            <Download className="w-4 h-4" />
            {exporting === "xlsm" ? "Exporting..." : "Export XLSM (Macro-Safe)"}
          </button>
          <button
            type="button"
            disabled={exporting !== null}
            onClick={() => handleExport("xlsx")}
            className="inline-flex items-center gap-2 px-4 py-2 text-sm font-medium rounded-lg border border-slate-300 bg-white text-slate-800 hover:bg-slate-50 disabled:opacity-50"
          >
            <Download className="w-4 h-4" />
            {exporting === "xlsx" ? "Exporting..." : "Export XLSX"}
          </button>
          <button
            type="button"
            disabled={exporting !== null}
            onClick={() => handleExport("csv")}
            className="inline-flex items-center gap-2 px-4 py-2 text-sm font-medium rounded-lg border border-slate-300 bg-white text-slate-800 hover:bg-slate-50 disabled:opacity-50"
          >
            <Download className="w-4 h-4" />
            {exporting === "csv" ? "Exporting..." : "Export CSV (Plain Data)"}
          </button>
        </div>

        <p className="text-xs text-slate-500">
          Note: CSV exports plain tabular data only and cannot retain Excel formatting, formulas, or VBA macros.
        </p>

        {exportWarnings.length > 0 && (
          <div className="bg-amber-50 border border-amber-200 rounded-lg p-3 text-xs text-amber-900 space-y-1">
            <div className="font-semibold">Export Warnings:</div>
            {exportWarnings.map((w, idx) => (
              <div key={idx}>• {w}</div>
            ))}
          </div>
        )}
      </section>

      {/* Import Section */}
      <section className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
        <div>
          <h3 className="text-base font-semibold text-slate-900">Import Excel Workbook</h3>
          <p className="text-sm text-slate-500 mt-0.5">
            Upload an <code>.xlsm</code>, <code>.xlsx</code>, or <code>.csv</code> file to preview and validate rows before committing.
          </p>
        </div>

        <form onSubmit={handleInspect} className="flex flex-col sm:flex-row sm:items-center gap-3">
          <input
            type="file"
            accept=".xlsm,.xlsx,.csv"
            onChange={(e) => {
              setFile(e.target.files?.[0] ?? null);
              setPreview(null);
              setCommitResult(null);
            }}
            className="text-sm text-slate-700 file:mr-3 file:py-1.5 file:px-3 file:rounded-lg file:border file:border-slate-300 file:bg-slate-50 file:text-sm file:font-medium"
          />
          <button
            type="submit"
            disabled={!file || inspecting}
            className="inline-flex items-center gap-2 px-4 py-2 text-sm font-medium rounded-lg bg-slate-900 text-white hover:bg-slate-800 disabled:opacity-40"
          >
            <Upload className="w-4 h-4" />
            {inspecting ? "Inspecting..." : "Preview & Validate"}
          </button>
        </form>

        {preview && (
          <div className="border-t pt-4 space-y-4">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-sm">
              <CountBox label="Valid / Total Rows" value={`${preview.valid_rows} / ${preview.total_rows}`} />
              <CountBox label="Flats / Residents" value={`${preview.estimated_flats_count} / ${preview.estimated_residents_count}`} />
              <CountBox label="Bills to Import" value={String(preview.estimated_bills_count)} />
              <CountBox
                label="Historical Payments (Review)"
                value={String(preview.estimated_historical_payments_count)}
              />
            </div>

            {preview.duplicate_file_warning && (
              <div className="bg-amber-50 border border-amber-200 rounded-lg p-3 text-xs text-amber-900 flex items-center gap-2">
                <AlertTriangle className="w-4 h-4 shrink-0" />
                <span>A file with this exact SHA-256 hash was previously committed.</span>
              </div>
            )}

            {preview.estimated_historical_payments_count > 0 && (
              <div className="bg-amber-50 border border-amber-200 rounded-lg p-3 text-xs text-amber-900">
                <strong>Historical Payments Notice:</strong> {preview.estimated_historical_payments_count} historical
                payment(s) will be imported as <code>UNALLOCATED_HISTORICAL</code> and flagged for administrator
                review without fabricating component allocations.
              </div>
            )}

            {(preview.estimated_advance_credit_count ?? 0) > 0 && (
              <div className="bg-blue-50 border border-blue-200 rounded-lg p-3 text-xs text-blue-900">
                <strong>Historical Advance Credits Notice:</strong> {preview.estimated_advance_credit_count} record(s)
                detected as <code>HISTORICAL_ADVANCE_CREDIT</code>. Credits remain unapplied until explicitly approved
                by the administrator.
              </div>
            )}

            {preview.unsupported_extensions_warnings.length > 0 && (
              <div className="bg-slate-50 border border-slate-200 rounded-lg p-3 text-xs text-slate-700 space-y-1">
                {preview.unsupported_extensions_warnings.map((w, i) => (
                  <div key={i}>• {w}</div>
                ))}
              </div>
            )}

            {/* Validation Table (zero PII) */}
            <div className="border rounded-lg overflow-x-auto max-h-64 overflow-y-auto">
              <table className="w-full text-xs text-left">
                <thead className="bg-slate-50 border-b text-slate-500 uppercase">
                  <tr>
                    <th className="px-3 py-2">Row</th>
                    <th className="px-3 py-2">Flat No.</th>
                    <th className="px-3 py-2">Bill No.</th>
                    <th className="px-3 py-2">Month</th>
                    <th className="px-3 py-2">Status</th>
                    <th className="px-3 py-2">Messages</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {preview.rows.map((r) => (
                    <tr key={r.row_number}>
                      <td className="px-3 py-2">{r.row_number}</td>
                      <td className="px-3 py-2 font-medium">{r.flat_number || "—"}</td>
                      <td className="px-3 py-2">{r.bill_number || "—"}</td>
                      <td className="px-3 py-2">{r.bill_month || "—"}</td>
                      <td className="px-3 py-2">
                        {r.is_valid ? (
                          <span className="text-emerald-700 font-medium">Valid</span>
                        ) : (
                          <span className="text-red-700 font-medium">Error</span>
                        )}
                        {r.record_type === "HISTORICAL_ADVANCE_CREDIT" && (
                          <span className="ml-1.5 inline-block px-1.5 py-0.5 rounded bg-blue-50 text-blue-800 border border-blue-200 text-[10px] font-medium">
                            HISTORICAL_ADVANCE_CREDIT
                          </span>
                        )}
                      </td>
                      <td className="px-3 py-2 text-red-700">
                        {[...r.errors, ...r.warnings].join("; ") || "OK"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {!commitResult && (
              <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
                <div className="flex items-center gap-2 text-sm">
                  <label htmlFor="dup-policy" className="text-slate-600">On Duplicate Bill:</label>
                  <select
                    id="dup-policy"
                    value={onDuplicate}
                    onChange={(e) => setOnDuplicate(e.target.value as "skip" | "error")}
                    className="border border-slate-300 rounded-lg px-2.5 py-1 text-sm"
                  >
                    <option value="skip">Skip Existing</option>
                    <option value="error">Fail on Duplicate</option>
                  </select>
                </div>

                <button
                  type="button"
                  disabled={preview.valid_rows === 0 || committing}
                  onClick={handleCommit}
                  className="inline-flex items-center gap-2 px-4 py-2 text-sm font-medium rounded-lg bg-emerald-700 text-white hover:bg-emerald-800 disabled:opacity-40"
                >
                  <CheckCircle2 className="w-4 h-4" />
                  {committing ? "Committing..." : `Confirm & Import ${preview.valid_rows} Valid Row(s)`}
                </button>
              </div>
            )}

            {commitResult && (
              <div className="bg-emerald-50 border border-emerald-200 rounded-lg p-3 text-xs text-emerald-900 space-y-1">
                <div className="font-semibold">Import Committed</div>
                <div>
                  Flats created: {commitResult.flats_created} (matched: {commitResult.flats_matched}) | Bills created:{" "}
                  {commitResult.bills_created} (skipped: {commitResult.bills_skipped}) | Unallocated historical payments:{" "}
                  {commitResult.payments_imported_unallocated} (flagged for review:{" "}
                  {commitResult.payments_flagged_for_review})
                </div>
              </div>
            )}
          </div>
        )}
      </section>
    </div>
  );
}

function CountBox({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
      <div className="text-xs text-slate-500">{label}</div>
      <div className="text-lg font-semibold text-slate-900 mt-0.5">{value}</div>
    </div>
  );
}
