import { useCallback, useEffect, useState } from "react";
import axios from "axios";
import { Plus, Search, Eye, Pencil, RefreshCw } from "lucide-react";
import { api } from "../api/client";
import type { FlatDetail, FlatItem, ResidentDetail, ResidentItem } from "../types/api";

type SubTab = "flats" | "residents";

const PHONE_RE = /^[0-9+\-\s]{7,15}$/;
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

function extractError(err: unknown, fallback: string): string {
  if (axios.isAxiosError(err)) {
    const detail = err.response?.data?.detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail) && detail[0]?.msg) return String(detail[0].msg);
  }
  return fallback;
}

export function ResidentsFlats() {
  const [subTab, setSubTab] = useState<SubTab>("flats");
  const [flats, setFlats] = useState<FlatItem[]>([]);
  const [residents, setResidents] = useState<ResidentItem[]>([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  // Modals
  const [flatFormOpen, setFlatFormOpen] = useState(false);
  const [editingFlat, setEditingFlat] = useState<FlatItem | null>(null);
  const [viewingFlat, setViewingFlat] = useState<FlatDetail | null>(null);

  const [residentFormOpen, setResidentFormOpen] = useState(false);
  const [editingResident, setEditingResident] = useState<ResidentItem | null>(null);
  const [viewingResident, setViewingResident] = useState<ResidentDetail | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [flatsRes, resRes] = await Promise.all([
        api.get<FlatItem[]>("/flats", { params: search.trim() ? { search: search.trim() } : {} }),
        api.get<ResidentItem[]>("/residents", { params: search.trim() ? { search: search.trim() } : {} }),
      ]);
      setFlats(flatsRes.data);
      setResidents(resRes.data);
    } catch (err) {
      setError(extractError(err, "Failed to load flats and residents."));
    } finally {
      setLoading(false);
    }
  }, [search]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const openViewFlat = async (id: string) => {
    try {
      const res = await api.get<FlatDetail>(`/flats/${id}`);
      setViewingFlat(res.data);
    } catch (err) {
      setError(extractError(err, "Failed to load flat details."));
    }
  };

  const openViewResident = async (id: string) => {
    try {
      const res = await api.get<ResidentDetail>(`/residents/${id}`);
      setViewingResident(res.data);
    } catch (err) {
      setError(extractError(err, "Failed to load resident details."));
    }
  };

  return (
    <div className="space-y-5">
      {/* Top Controls */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="inline-flex rounded-lg border border-slate-200 bg-white p-1">
          <button
            type="button"
            onClick={() => setSubTab("flats")}
            className={`px-3.5 py-1.5 text-sm font-medium rounded-md ${
              subTab === "flats" ? "bg-slate-900 text-white" : "text-slate-600 hover:text-slate-900"
            }`}
          >
            Flats ({flats.length})
          </button>
          <button
            type="button"
            onClick={() => setSubTab("residents")}
            className={`px-3.5 py-1.5 text-sm font-medium rounded-md ${
              subTab === "residents" ? "bg-slate-900 text-white" : "text-slate-600 hover:text-slate-900"
            }`}
          >
            Residents ({residents.length})
          </button>
        </div>

        <div className="flex items-center gap-2">
          <div className="relative flex-1 sm:w-64">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
            <input
              type="text"
              placeholder={subTab === "flats" ? "Search flat number..." : "Search resident or flat..."}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-full pl-9 pr-3 py-1.5 text-sm bg-white border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-slate-900"
            />
          </div>
          <button
            type="button"
            onClick={loadData}
            aria-label="Refresh list"
            className="p-2 border border-slate-300 bg-white rounded-lg text-slate-600 hover:bg-slate-50"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={() => {
              setSuccess("");
              if (subTab === "flats") {
                setEditingFlat(null);
                setFlatFormOpen(true);
              } else {
                setEditingResident(null);
                setResidentFormOpen(true);
              }
            }}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-sm font-medium rounded-lg bg-slate-900 text-white hover:bg-slate-800"
          >
            <Plus className="w-4 h-4" />
            <span>{subTab === "flats" ? "Add Flat" : "Add Resident"}</span>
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

      {/* Table */}
      <div className="bg-white rounded-xl border border-slate-200 overflow-x-auto">
        {loading ? (
          <div className="p-6 text-sm text-slate-500">Loading records...</div>
        ) : subTab === "flats" ? (
          flats.length === 0 ? (
            <div className="p-8 text-center text-sm text-slate-500">No flats found.</div>
          ) : (
            <table className="w-full text-sm text-left">
              <thead className="bg-slate-50 border-b border-slate-200 text-xs uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-3">Flat No.</th>
                  <th className="px-4 py-3">Wing / Area Label</th>
                  <th className="px-4 py-3">Unit Area (sq. ft.)</th>
                  <th className="px-4 py-3">Associated Resident</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {flats.map((f) => (
                  <tr key={f.id} className="hover:bg-slate-50">
                    <td className="px-4 py-3 font-medium text-slate-900">{f.flat_number}</td>
                    <td className="px-4 py-3 text-slate-600">{f.area_label || f.wing || "—"}</td>
                    <td className="px-4 py-3 text-slate-600">{f.unit_area_sqft}</td>
                    <td className="px-4 py-3 text-slate-700">{f.associated_resident_name || "Vacant / Unassigned"}</td>
                    <td className="px-4 py-3">
                      <StatusBadge active={f.is_active} label={f.is_active ? `Active (${f.status})` : "Inactive"} />
                    </td>
                    <td className="px-4 py-3 text-right space-x-2">
                      <button
                        type="button"
                        onClick={() => openViewFlat(f.id)}
                        className="inline-flex items-center gap-1 text-xs text-slate-600 hover:text-slate-900"
                      >
                        <Eye className="w-3.5 h-3.5" /> View
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setEditingFlat(f);
                          setFlatFormOpen(true);
                        }}
                        className="inline-flex items-center gap-1 text-xs text-slate-600 hover:text-slate-900"
                      >
                        <Pencil className="w-3.5 h-3.5" /> Edit
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )
        ) : residents.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">No residents found.</div>
        ) : (
          <table className="w-full text-sm text-left">
            <thead className="bg-slate-50 border-b border-slate-200 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">Resident Name</th>
                <th className="px-4 py-3">Flat No.</th>
                <th className="px-4 py-3">Mobile Number</th>
                <th className="px-4 py-3">Email</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200">
              {residents.map((r) => (
                <tr key={r.id} className="hover:bg-slate-50">
                  <td className="px-4 py-3 font-medium text-slate-900">{r.full_name}</td>
                  <td className="px-4 py-3 text-slate-700">{r.flat_number || "—"}</td>
                  <td className="px-4 py-3 text-slate-600">{r.phone || "—"}</td>
                  <td className="px-4 py-3 text-slate-600">{r.email || "—"}</td>
                  <td className="px-4 py-3">
                    <StatusBadge active={r.is_active} label={r.is_active ? "Active" : "Inactive"} />
                  </td>
                  <td className="px-4 py-3 text-right space-x-2">
                    <button
                      type="button"
                      onClick={() => openViewResident(r.id)}
                      className="inline-flex items-center gap-1 text-xs text-slate-600 hover:text-slate-900"
                    >
                      <Eye className="w-3.5 h-3.5" /> View
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setEditingResident(r);
                        setResidentFormOpen(true);
                      }}
                      className="inline-flex items-center gap-1 text-xs text-slate-600 hover:text-slate-900"
                    >
                      <Pencil className="w-3.5 h-3.5" /> Edit
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* Add/Edit Flat Modal */}
      {flatFormOpen && (
        <FlatFormModal
          initial={editingFlat}
          onClose={() => setFlatFormOpen(false)}
          onSaved={(msg) => {
            setFlatFormOpen(false);
            setSuccess(msg);
            loadData();
          }}
        />
      )}

      {/* View Flat Modal */}
      {viewingFlat && (
        <ModalShell title={`Flat ${viewingFlat.flat_number}`} onClose={() => setViewingFlat(null)}>
          <div className="space-y-3 text-sm">
            <DetailRow label="Wing / Area" value={viewingFlat.area_label || viewingFlat.wing || "—"} />
            <DetailRow label="Unit Area (sq. ft.)" value={viewingFlat.unit_area_sqft} />
            <DetailRow label="Status" value={`${viewingFlat.is_active ? "Active" : "Inactive"} (${viewingFlat.status})`} />
            <DetailRow
              label="Financial History"
              value={`${viewingFlat.bills_count} bill(s), ${viewingFlat.payments_count} payment(s)`}
            />
            <div>
              <div className="text-xs font-medium text-slate-500 uppercase mb-1">Associated Residents</div>
              {viewingFlat.residents.length === 0 ? (
                <p className="text-slate-500">None assigned.</p>
              ) : (
                <ul className="space-y-1">
                  {viewingFlat.residents.map((r) => (
                    <li key={r.id} className="text-slate-800">
                      {r.full_name} ({r.resident_type}, {r.is_active ? "Active" : "Inactive"})
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </ModalShell>
      )}

      {/* Add/Edit Resident Modal */}
      {residentFormOpen && (
        <ResidentFormModal
          initial={editingResident}
          flats={flats}
          onClose={() => setResidentFormOpen(false)}
          onSaved={(msg) => {
            setResidentFormOpen(false);
            setSuccess(msg);
            loadData();
          }}
        />
      )}

      {/* View Resident Modal */}
      {viewingResident && (
        <ModalShell title={viewingResident.full_name} onClose={() => setViewingResident(null)}>
          <div className="space-y-3 text-sm">
            <DetailRow label="Associated Flat" value={viewingResident.flat_number || "—"} />
            <DetailRow label="Mobile Number" value={viewingResident.phone || "—"} />
            <DetailRow label="Email" value={viewingResident.email || "—"} />
            <DetailRow label="Type" value={viewingResident.resident_type} />
            <DetailRow label="Status" value={viewingResident.is_active ? "Active" : "Inactive"} />
            <DetailRow label="Historical Bills" value={String(viewingResident.bills_count)} />
          </div>
        </ModalShell>
      )}
    </div>
  );
}

function FlatFormModal({
  initial,
  onClose,
  onSaved,
}: {
  initial: FlatItem | null;
  onClose: () => void;
  onSaved: (msg: string) => void;
}) {
  const [flatNumber, setFlatNumber] = useState(initial?.flat_number ?? "");
  const [wing, setWing] = useState(initial?.wing ?? "");
  const [areaLabel, setAreaLabel] = useState(initial?.area_label ?? "");
  const [unitArea, setUnitArea] = useState(initial?.unit_area_sqft ?? "");
  const [status, setStatus] = useState<"occupied" | "vacant">(initial?.status ?? "occupied");
  const [isActive, setIsActive] = useState(initial?.is_active ?? true);
  const [err, setErr] = useState("");
  const [saving, setSaving] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr("");
    if (!flatNumber.trim()) {
      setErr("Flat number is required.");
      return;
    }
    const areaNum = Number(unitArea);
    if (!unitArea.trim() || Number.isNaN(areaNum) || areaNum <= 0) {
      setErr("Unit area must be a positive number.");
      return;
    }
    if (initial && !window.confirm("Save changes to this flat? Historical bills and payments will be preserved.")) {
      return;
    }
    setSaving(true);
    try {
      const payload = {
        flat_number: flatNumber.trim(),
        wing: wing.trim() || null,
        area_label: areaLabel.trim() || null,
        unit_area_sqft: unitArea.trim(),
        status,
        is_active: isActive,
      };
      if (initial) {
        await api.patch(`/flats/${initial.id}`, payload);
        onSaved("Flat updated successfully.");
      } else {
        await api.post("/flats", payload);
        onSaved("Flat created successfully.");
      }
    } catch (error) {
      setErr(extractError(error, "Failed to save flat."));
    } finally {
      setSaving(false);
    }
  };

  return (
    <ModalShell title={initial ? "Edit Flat" : "Add Flat"} onClose={onClose}>
      <form onSubmit={handleSubmit} className="space-y-3 text-sm">
        {err && <div className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-red-700">{err}</div>}
        <div>
          <label className="block font-medium text-slate-700 mb-1">Flat Number *</label>
          <input
            value={flatNumber}
            onChange={(e) => setFlatNumber(e.target.value)}
            disabled={Boolean(initial?.has_financial_history)}
            className="w-full border border-slate-300 rounded-lg px-3 py-2 disabled:bg-slate-100"
            required
          />
          {initial?.has_financial_history && (
            <p className="text-xs text-amber-700 mt-1">
              Flat number is locked because historical bills or payments exist.
            </p>
          )}
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block font-medium text-slate-700 mb-1">Wing</label>
            <input
              value={wing}
              onChange={(e) => setWing(e.target.value)}
              className="w-full border border-slate-300 rounded-lg px-3 py-2"
            />
          </div>
          <div>
            <label className="block font-medium text-slate-700 mb-1">Unit Area (sq. ft.) *</label>
            <input
              type="number"
              step="0.01"
              value={unitArea}
              onChange={(e) => setUnitArea(e.target.value)}
              className="w-full border border-slate-300 rounded-lg px-3 py-2"
              required
            />
          </div>
        </div>
        <div>
          <label className="block font-medium text-slate-700 mb-1">Area Label</label>
          <input
            value={areaLabel}
            onChange={(e) => setAreaLabel(e.target.value)}
            className="w-full border border-slate-300 rounded-lg px-3 py-2"
          />
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block font-medium text-slate-700 mb-1">Occupancy</label>
            <select
              value={status}
              onChange={(e) => setStatus(e.target.value as "occupied" | "vacant")}
              className="w-full border border-slate-300 rounded-lg px-3 py-2"
            >
              <option value="occupied">Occupied</option>
              <option value="vacant">Vacant</option>
            </select>
          </div>
          <div className="flex items-end pb-2">
            <label className="inline-flex items-center gap-2">
              <input type="checkbox" checked={isActive} onChange={(e) => setIsActive(e.target.checked)} />
              <span>Active</span>
            </label>
          </div>
        </div>
        <div className="flex justify-end gap-2 pt-2">
          <button type="button" onClick={onClose} className="px-3 py-1.5 border rounded-lg">
            Cancel
          </button>
          <button
            type="submit"
            disabled={saving}
            className="px-4 py-1.5 bg-slate-900 text-white rounded-lg hover:bg-slate-800 disabled:opacity-50"
          >
            {saving ? "Saving..." : "Save"}
          </button>
        </div>
      </form>
    </ModalShell>
  );
}

function ResidentFormModal({
  initial,
  flats,
  onClose,
  onSaved,
}: {
  initial: ResidentItem | null;
  flats: FlatItem[];
  onClose: () => void;
  onSaved: (msg: string) => void;
}) {
  const [flatId, setFlatId] = useState(initial?.flat_id ?? (flats[0]?.id ?? ""));
  const [fullName, setFullName] = useState(initial?.full_name ?? "");
  const [phone, setPhone] = useState(initial?.phone ?? "");
  const [email, setEmail] = useState(initial?.email ?? "");
  const [residentType, setResidentType] = useState<"owner" | "tenant">(initial?.resident_type ?? "owner");
  const [isPrimary, setIsPrimary] = useState(initial?.is_primary ?? true);
  const [isActive, setIsActive] = useState(initial?.is_active ?? true);
  const [err, setErr] = useState("");
  const [saving, setSaving] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr("");
    if (!flatId) {
      setErr("Please select an existing flat.");
      return;
    }
    if (!fullName.trim()) {
      setErr("Resident name is required.");
      return;
    }
    if (phone.trim() && !PHONE_RE.test(phone.trim())) {
      setErr("Invalid mobile number format.");
      return;
    }
    if (email.trim() && !EMAIL_RE.test(email.trim())) {
      setErr("Invalid email address format.");
      return;
    }
    if (initial && !window.confirm("Save changes to this resident? Historical bills will not be modified.")) {
      return;
    }
    setSaving(true);
    try {
      const payload = {
        flat_id: flatId,
        full_name: fullName.trim(),
        phone: phone.trim() || null,
        email: email.trim() || null,
        resident_type: residentType,
        is_primary: isPrimary,
        is_active: isActive,
      };
      if (initial) {
        await api.patch(`/residents/${initial.id}`, payload);
        onSaved("Resident updated successfully.");
      } else {
        await api.post("/residents", payload);
        onSaved("Resident created successfully.");
      }
    } catch (error) {
      setErr(extractError(error, "Failed to save resident."));
    } finally {
      setSaving(false);
    }
  };

  return (
    <ModalShell title={initial ? "Edit Resident" : "Add Resident"} onClose={onClose}>
      <form onSubmit={handleSubmit} className="space-y-3 text-sm">
        {err && <div className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-red-700">{err}</div>}
        <div>
          <label className="block font-medium text-slate-700 mb-1">Associated Flat *</label>
          <select
            value={flatId}
            onChange={(e) => setFlatId(e.target.value)}
            disabled={Boolean(initial?.has_financial_history)}
            className="w-full border border-slate-300 rounded-lg px-3 py-2 disabled:bg-slate-100"
            required
          >
            <option value="">Select flat...</option>
            {flats.map((f) => (
              <option key={f.id} value={f.id}>
                {f.flat_number}
              </option>
            ))}
          </select>
          {initial?.has_financial_history && (
            <p className="text-xs text-amber-700 mt-1">
              Flat assignment is locked because historical bills exist for this resident.
            </p>
          )}
        </div>
        <div>
          <label className="block font-medium text-slate-700 mb-1">Resident Name *</label>
          <input
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            className="w-full border border-slate-300 rounded-lg px-3 py-2"
            required
          />
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block font-medium text-slate-700 mb-1">Mobile Number</label>
            <input
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              className="w-full border border-slate-300 rounded-lg px-3 py-2"
            />
          </div>
          <div>
            <label className="block font-medium text-slate-700 mb-1">Email</label>
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full border border-slate-300 rounded-lg px-3 py-2"
            />
          </div>
        </div>
        <div className="grid grid-cols-3 gap-3 items-center">
          <div>
            <label className="block font-medium text-slate-700 mb-1">Type</label>
            <select
              value={residentType}
              onChange={(e) => setResidentType(e.target.value as "owner" | "tenant")}
              className="w-full border border-slate-300 rounded-lg px-3 py-2"
            >
              <option value="owner">Owner</option>
              <option value="tenant">Tenant</option>
            </select>
          </div>
          <label className="inline-flex items-center gap-2 pt-5">
            <input type="checkbox" checked={isPrimary} onChange={(e) => setIsPrimary(e.target.checked)} />
            <span>Primary</span>
          </label>
          <label className="inline-flex items-center gap-2 pt-5">
            <input type="checkbox" checked={isActive} onChange={(e) => setIsActive(e.target.checked)} />
            <span>Active</span>
          </label>
        </div>
        <div className="flex justify-end gap-2 pt-2">
          <button type="button" onClick={onClose} className="px-3 py-1.5 border rounded-lg">
            Cancel
          </button>
          <button
            type="submit"
            disabled={saving}
            className="px-4 py-1.5 bg-slate-900 text-white rounded-lg hover:bg-slate-800 disabled:opacity-50"
          >
            {saving ? "Saving..." : "Save"}
          </button>
        </div>
      </form>
    </ModalShell>
  );
}

function ModalShell({
  title,
  onClose,
  children,
}: {
  title: string;
  onClose: () => void;
  children: React.ReactNode;
}) {
  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-slate-900/40 p-4">
      <div className="bg-white rounded-xl border border-slate-200 shadow-lg max-w-lg w-full p-5 space-y-4">
        <div className="flex items-center justify-between border-b border-slate-100 pb-3">
          <h3 className="text-base font-semibold text-slate-900">{title}</h3>
          <button type="button" onClick={onClose} className="text-sm text-slate-500 hover:text-slate-900">
            Close
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

function StatusBadge({ active, label }: { active: boolean; label: string }) {
  return (
    <span
      className={`inline-flex px-2 py-0.5 text-xs font-medium rounded-full ${
        active ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-600"
      }`}
    >
      {label}
    </span>
  );
}

function DetailRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between py-1 border-b border-slate-100">
      <span className="text-slate-500">{label}</span>
      <span className="font-medium text-slate-900">{value}</span>
    </div>
  );
}
