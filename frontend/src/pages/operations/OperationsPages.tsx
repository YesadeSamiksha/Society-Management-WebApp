import { useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  ArrowLeft,
  CalendarDays,
  Car,
  CheckCircle2,
  ClipboardList,
  Clock,
  Package,
  Plus,
  ShieldCheck,
  Users,
  Wrench,
} from "lucide-react";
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
import type { ComplaintItem, VisitorItem } from "../../data/mock/operationsData";
import { formatDateIN, formatINR } from "../../utils/format";

function complaintTone(status: ComplaintItem["status"]) {
  if (status === "Resolved") return "success" as const;
  if (status === "In Progress") return "warning" as const;
  return "danger" as const;
}

export function ComplaintsDashboardPage() {
  const { complaints } = useAppState();
  const navigate = useNavigate();

  const openCount = complaints.filter((c) => c.status === "Open").length;
  const inProgressCount = complaints.filter((c) => c.status === "In Progress").length;
  const resolvedCount = complaints.filter((c) => c.status === "Resolved").length;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Complaints Helpdesk"
        subtitle="Resident service requests, SLA tracking, and staff assignment."
        actions={
          <button
            type="button"
            onClick={() => navigate("/operations/complaints/list")}
            className="px-4 py-2 text-sm font-medium rounded bg-primary text-white hover:bg-on-primary-container"
          >
            View All Tickets
          </button>
        }
      />

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <StatCard label="Open Tickets" value={String(openCount)} icon={<ClipboardList className="w-5 h-5" />} tone="danger" onClick={() => navigate("/operations/complaints/list")} />
        <StatCard label="In Progress" value={String(inProgressCount)} icon={<Clock className="w-5 h-5" />} tone="warning" onClick={() => navigate("/operations/complaints/list")} />
        <StatCard label="Resolved" value={String(resolvedCount)} icon={<CheckCircle2 className="w-5 h-5" />} tone="success" onClick={() => navigate("/operations/complaints/list")} />
      </div>

      <Card title="Active Tickets">
        <div className="divide-y divide-outline text-sm">
          {complaints.map((c) => (
            <div key={c.id} className="py-3 flex flex-wrap items-center justify-between gap-3">
              <div>
                <div className="font-medium text-on-surface">
                  <span className="font-mono text-xs text-primary mr-2">{c.ticketNo}</span>
                  {c.subject}
                </div>
                <div className="text-xs text-text-secondary">
                  {c.flatNumber} · {c.residentName} · {c.category} · Assigned to {c.assignedTo}
                </div>
              </div>
              <div className="flex items-center gap-2">
                <StatusBadge label={c.status} tone={complaintTone(c.status)} dot />
                <button
                  type="button"
                  onClick={() => navigate(`/operations/complaints/${c.id}`)}
                  className="px-2.5 py-1 text-xs rounded border border-outline bg-surface-card hover:bg-surface-subtle"
                >
                  Open
                </button>
              </div>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}

export function ComplaintsListingPage() {
  const { complaints, setComplaints, addAuditLog } = useAppState();
  const { showToast } = useToast();
  const navigate = useNavigate();
  const [statusFilter, setStatusFilter] = useState("All");
  const [openNew, setOpenNew] = useState(false);
  const [flatNumber, setFlatNumber] = useState("A-101");
  const [residentName, setResidentName] = useState("Rajesh Sharma");
  const [category, setCategory] = useState<ComplaintItem["category"]>("Plumbing");
  const [priority, setPriority] = useState<ComplaintItem["priority"]>("Medium");
  const [subject, setSubject] = useState("");
  const [description, setDescription] = useState("");

  const filtered = useMemo(
    () => (statusFilter === "All" ? complaints : complaints.filter((c) => c.status === statusFilter)),
    [complaints, statusFilter]
  );

  const handleCreate = (e: React.FormEvent) => {
    e.preventDefault();
    if (!subject.trim()) return;
    const ticketNo = `CMP-2026-${complaints.length + 107}`;
    const item: ComplaintItem = {
      id: `cmp-${Date.now()}`,
      ticketNo,
      flatNumber,
      residentName,
      category,
      subject: subject.trim(),
      priority,
      assignedTo: "Mahesh Pawar",
      createdAt: "2026-12-27",
      status: "Open",
      description: description.trim() || "Logged by society desk.",
    };
    setComplaints((prev) => [item, ...prev]);
    addAuditLog("Created Complaint", "Helpdesk", `Logged ${ticketNo} for ${flatNumber}`);
    showToast(`Ticket ${ticketNo} created.`, "success");
    setSubject("");
    setDescription("");
    setOpenNew(false);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Complaints Listing"
        subtitle="Manage all society maintenance tickets and assignments."
        actions={
          <button
            type="button"
            onClick={() => setOpenNew(true)}
            className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium rounded bg-primary text-white hover:bg-on-primary-container"
          >
            <Plus className="w-4 h-4" />
            New Ticket
          </button>
        }
      />

      <DataTable
        data={filtered}
        rowKey={(r) => r.id}
        searchPlaceholder="Search ticket, flat, resident or subject..."
        searchFilter={(r, q) =>
          r.ticketNo.toLowerCase().includes(q) ||
          r.flatNumber.toLowerCase().includes(q) ||
          r.subject.toLowerCase().includes(q)
        }
        filterSlot={
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="px-3 py-1.5 text-sm rounded border border-outline bg-surface-card"
            aria-label="Filter by status"
          >
            <option value="All">All Statuses</option>
            <option value="Open">Open</option>
            <option value="In Progress">In Progress</option>
            <option value="Resolved">Resolved</option>
          </select>
        }
        columns={[
          { key: "ticket", header: "Ticket", render: (r) => <span className="font-mono text-xs font-semibold text-primary">{r.ticketNo}</span> },
          { key: "flat", header: "Flat", render: (r) => <span className="font-medium">{r.flatNumber}</span> },
          { key: "subject", header: "Subject", render: (r) => r.subject },
          { key: "category", header: "Category", render: (r) => <span className="text-xs">{r.category}</span> },
          { key: "priority", header: "Priority", render: (r) => <StatusBadge label={r.priority} tone={r.priority === "High" ? "danger" : r.priority === "Medium" ? "warning" : "neutral"} /> },
          { key: "status", header: "Status", render: (r) => <StatusBadge label={r.status} tone={complaintTone(r.status)} dot /> },
          {
            key: "action",
            header: "Action",
            align: "right",
            render: (r) => (
              <button
                type="button"
                onClick={() => navigate(`/operations/complaints/${r.id}`)}
                className="px-2.5 py-1 text-xs rounded border border-outline bg-surface-card hover:bg-surface-subtle"
              >
                Manage
              </button>
            ),
          },
        ]}
      />

      <Modal open={openNew} onClose={() => setOpenNew(false)} title="Log New Complaint" maxWidth="max-w-md">
        <form onSubmit={handleCreate} className="space-y-4 text-sm">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Flat No</label>
              <input type="text" value={flatNumber} onChange={(e) => setFlatNumber(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card" required />
            </div>
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Resident</label>
              <input type="text" value={residentName} onChange={(e) => setResidentName(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card" required />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Category</label>
              <select value={category} onChange={(e) => setCategory(e.target.value as ComplaintItem["category"])} className="w-full px-3 py-2 rounded border border-outline bg-surface-card">
                <option value="Plumbing">Plumbing</option>
                <option value="Electrical">Electrical</option>
                <option value="Lift">Lift</option>
                <option value="Security">Security</option>
                <option value="Housekeeping">Housekeeping</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Priority</label>
              <select value={priority} onChange={(e) => setPriority(e.target.value as ComplaintItem["priority"])} className="w-full px-3 py-2 rounded border border-outline bg-surface-card">
                <option value="High">High</option>
                <option value="Medium">Medium</option>
                <option value="Low">Low</option>
              </select>
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium text-on-surface-variant mb-1">Subject</label>
            <input type="text" value={subject} onChange={(e) => setSubject(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card" required />
          </div>
          <div>
            <label className="block text-xs font-medium text-on-surface-variant mb-1">Description</label>
            <textarea value={description} onChange={(e) => setDescription(e.target.value)} rows={3} className="w-full px-3 py-2 rounded border border-outline bg-surface-card" />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setOpenNew(false)} className="px-3.5 py-2 text-xs rounded border border-outline-strong bg-surface-card">Cancel</button>
            <button type="submit" className="px-4 py-2 text-xs font-medium rounded bg-primary text-white">Create Ticket</button>
          </div>
        </form>
      </Modal>
    </div>
  );
}

export function ComplaintDetailsPage() {
  const { complaintId } = useParams();
  const { complaints, setComplaints, addAuditLog } = useAppState();
  const { showToast } = useToast();
  const navigate = useNavigate();

  const ticket = complaints.find((c) => c.id === complaintId) ?? complaints[0];

  if (!ticket) {
    return (
      <Card>
        <p className="text-sm text-on-surface-variant">Ticket not found.</p>
      </Card>
    );
  }

  const updateStatus = (status: ComplaintItem["status"]) => {
    setComplaints((prev) => prev.map((c) => (c.id === ticket.id ? { ...c, status } : c)));
    addAuditLog("Updated Complaint", "Helpdesk", `${ticket.ticketNo} marked ${status}`);
    showToast(`Ticket ${ticket.ticketNo} updated to ${status}.`, "success");
  };

  return (
    <div className="space-y-6 max-w-3xl">
      <PageHeader
        title={`${ticket.ticketNo} — ${ticket.subject}`}
        subtitle={`Flat ${ticket.flatNumber} · ${ticket.residentName} · Logged ${formatDateIN(ticket.createdAt)}`}
        actions={
          <button
            type="button"
            onClick={() => navigate("/operations/complaints/list")}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 text-sm rounded border border-outline-strong bg-surface-card hover:bg-surface-subtle"
          >
            <ArrowLeft className="w-4 h-4" />
            All Tickets
          </button>
        }
      />

      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-outline">
          <div className="flex items-center gap-2">
            <StatusBadge label={ticket.category} tone="primary" />
            <StatusBadge label={ticket.priority} tone={ticket.priority === "High" ? "danger" : "warning"} />
            <StatusBadge label={ticket.status} tone={complaintTone(ticket.status)} dot />
          </div>
          <div className="text-xs text-text-secondary">Assigned to: <strong>{ticket.assignedTo}</strong></div>
        </div>
        <p className="py-4 text-sm text-on-surface">{ticket.description}</p>
        <div className="pt-4 border-t border-outline flex flex-wrap gap-2">
          <button type="button" onClick={() => updateStatus("Open")} className="px-3 py-1.5 text-xs rounded border border-outline bg-surface-card hover:bg-surface-subtle">Mark Open</button>
          <button type="button" onClick={() => updateStatus("In Progress")} className="px-3 py-1.5 text-xs rounded bg-warning text-white">Mark In Progress</button>
          <button type="button" onClick={() => updateStatus("Resolved")} className="px-3 py-1.5 text-xs rounded bg-secondary text-white">Mark Resolved</button>
        </div>
      </Card>
    </div>
  );
}

export function VisitorManagementPage() {
  const { visitors, setVisitors, addAuditLog } = useAppState();
  const { showToast } = useToast();
  const [openAdd, setOpenAdd] = useState(false);
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [flatNumber, setFlatNumber] = useState("A-402");
  const [purpose, setPurpose] = useState<VisitorItem["purpose"]>("Guest");
  const [vehicleNo, setVehicleNo] = useState("—");

  const handleAdd = (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !phone.trim()) return;
    const item: VisitorItem = {
      id: `vis-${Date.now()}`,
      name: name.trim(),
      phone: phone.trim(),
      flatNumber,
      purpose,
      vehicleNo: vehicleNo.trim() || "—",
      entryTime: "Just now",
      exitTime: "—",
      status: "Inside",
    };
    setVisitors((prev) => [item, ...prev]);
    addAuditLog("Checked In Visitor", "Gate", `${name.trim()} to ${flatNumber}`);
    showToast(`Visitor ${name.trim()} checked in.`, "success");
    setName("");
    setPhone("");
    setOpenAdd(false);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Visitor Management"
        subtitle="Main gate check-in / check-out log for guests, deliveries, and service staff."
        actions={
          <button
            type="button"
            onClick={() => setOpenAdd(true)}
            className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium rounded bg-primary text-white hover:bg-on-primary-container"
          >
            <Plus className="w-4 h-4" />
            Log Visitor Entry
          </button>
        }
      />

      <DataTable
        data={visitors}
        rowKey={(r) => r.id}
        searchPlaceholder="Search visitor, flat or vehicle..."
        searchFilter={(r, q) =>
          r.name.toLowerCase().includes(q) || r.flatNumber.toLowerCase().includes(q)
        }
        columns={[
          { key: "name", header: "Visitor", render: (r) => <div><div className="font-medium">{r.name}</div><div className="text-xs text-text-secondary">{r.phone}</div></div> },
          { key: "flat", header: "Flat", render: (r) => <span className="font-semibold">{r.flatNumber}</span> },
          { key: "purpose", header: "Purpose", render: (r) => <StatusBadge label={r.purpose} tone="neutral" /> },
          { key: "vehicle", header: "Vehicle", render: (r) => <span className="font-mono text-xs">{r.vehicleNo}</span> },
          { key: "time", header: "In / Out", render: (r) => <span className="text-xs">{r.entryTime} → {r.exitTime}</span> },
          { key: "status", header: "Status", render: (r) => <StatusBadge label={r.status} tone={r.status === "Inside" ? "warning" : "success"} dot /> },
          {
            key: "action",
            header: "Action",
            align: "right",
            render: (r) =>
              r.status === "Inside" ? (
                <button
                  type="button"
                  onClick={() => {
                    setVisitors((prev) => prev.map((v) => (v.id === r.id ? { ...v, status: "Checked Out", exitTime: "Now" } : v)));
                    showToast(`${r.name} checked out.`, "info");
                  }}
                  className="px-2.5 py-1 text-xs rounded bg-secondary text-white"
                >
                  Check Out
                </button>
              ) : (
                <span className="text-xs text-text-secondary">Done</span>
              ),
          },
        ]}
      />

      <Modal open={openAdd} onClose={() => setOpenAdd(false)} title="Gate Visitor Check-In" maxWidth="max-w-md">
        <form onSubmit={handleAdd} className="space-y-4 text-sm">
          <div>
            <label className="block text-xs font-medium text-on-surface-variant mb-1">Visitor Name</label>
            <input type="text" value={name} onChange={(e) => setName(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card" required />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Mobile</label>
              <input type="text" value={phone} onChange={(e) => setPhone(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card" required />
            </div>
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Visiting Flat</label>
              <input type="text" value={flatNumber} onChange={(e) => setFlatNumber(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card" required />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Purpose</label>
              <select value={purpose} onChange={(e) => setPurpose(e.target.value as VisitorItem["purpose"])} className="w-full px-3 py-2 rounded border border-outline bg-surface-card">
                <option value="Guest">Guest</option>
                <option value="Delivery">Delivery</option>
                <option value="Cab">Cab</option>
                <option value="Service">Service</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Vehicle No</label>
              <input type="text" value={vehicleNo} onChange={(e) => setVehicleNo(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card" />
            </div>
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setOpenAdd(false)} className="px-3.5 py-2 text-xs rounded border border-outline-strong bg-surface-card">Cancel</button>
            <button type="submit" className="px-4 py-2 text-xs font-medium rounded bg-primary text-white">Check In</button>
          </div>
        </form>
      </Modal>
    </div>
  );
}

export function ParkingManagementPage() {
  const { parking } = useAppState();
  const allocated = parking.filter((p) => p.status === "Allocated").length;

  return (
    <div className="space-y-6">
      <PageHeader title="Parking Management" subtitle="Basement & Stilt 2-wheeler / 4-wheeler slot allocations." />
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <StatCard label="Allocated Slots" value={String(allocated)} icon={<Car className="w-5 h-5" />} tone="primary" />
        <StatCard label="Available Slots" value={String(parking.length - allocated)} icon={<ShieldCheck className="w-5 h-5" />} tone="success" />
      </div>
      <DataTable
        data={parking}
        rowKey={(r) => r.id}
        searchPlaceholder="Search slot, flat or vehicle..."
        searchFilter={(r, q) =>
          r.slotCode.toLowerCase().includes(q) ||
          r.flatNumber.toLowerCase().includes(q) ||
          r.vehicleNumber.toLowerCase().includes(q)
        }
        columns={[
          { key: "slot", header: "Slot Code", render: (r) => <span className="font-mono text-xs font-semibold text-primary">{r.slotCode}</span> },
          { key: "zone", header: "Zone", render: (r) => r.zone },
          { key: "type", header: "Type", render: (r) => r.vehicleType },
          { key: "flat", header: "Flat", render: (r) => <span className="font-medium">{r.flatNumber}</span> },
          { key: "veh", header: "Vehicle No", render: (r) => <span className="font-mono text-xs">{r.vehicleNumber}</span> },
          { key: "status", header: "Status", render: (r) => <StatusBadge label={r.status} tone={r.status === "Allocated" ? "primary" : "success"} dot /> },
        ]}
      />
    </div>
  );
}

export function FacilityBookingPage() {
  const { facilities, setFacilities, addAuditLog } = useAppState();
  const { showToast } = useToast();

  const updateStatus = (id: string, status: "Approved" | "Cancelled") => {
    setFacilities((prev) => prev.map((f) => (f.id === id ? { ...f, status } : f)));
    addAuditLog("Facility Booking", "Operations", `Booking ${id} marked ${status}`);
    showToast(`Booking ${status.toLowerCase()}.`, "info");
  };

  return (
    <div className="space-y-6">
      <PageHeader title="Facility Booking" subtitle="Approve clubhouse, terrace lawn, and guest suite reservations." />
      <DataTable
        data={facilities}
        rowKey={(r) => r.id}
        columns={[
          { key: "facility", header: "Facility", render: (r) => <span className="font-medium">{r.facility}</span> },
          { key: "flat", header: "Flat & Resident", render: (r) => `${r.flatNumber} · ${r.residentName}` },
          { key: "date", header: "Date & Slot", render: (r) => <span className="text-xs">{formatDateIN(r.date)} · {r.slot}</span> },
          { key: "fee", header: "Fee", align: "right", render: (r) => <span className="tabular-nums font-semibold">{formatINR(r.fee)}</span> },
          { key: "status", header: "Status", render: (r) => <StatusBadge label={r.status} tone={r.status === "Approved" ? "success" : r.status === "Pending" ? "warning" : "danger"} dot /> },
          {
            key: "action",
            header: "Action",
            align: "right",
            render: (r) =>
              r.status === "Pending" ? (
                <div className="inline-flex gap-1.5">
                  <button type="button" onClick={() => updateStatus(r.id, "Approved")} className="px-2.5 py-1 text-xs rounded bg-secondary text-white">Approve</button>
                  <button type="button" onClick={() => updateStatus(r.id, "Cancelled")} className="px-2.5 py-1 text-xs rounded border border-outline text-danger">Decline</button>
                </div>
              ) : (
                <span className="text-xs text-text-secondary">—</span>
              ),
          },
        ]}
      />
    </div>
  );
}

export function AssetManagementPage() {
  const { assets } = useAppState();
  return (
    <div className="space-y-6">
      <PageHeader title="Asset Management" subtitle="Society elevators, DG sets, pumps, CCTV, and solar plant register." />
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <StatCard label="Registered Assets" value={String(assets.length)} icon={<Wrench className="w-5 h-5" />} tone="primary" />
        <StatCard label="Total Asset Value" value={formatINR(assets.reduce((s, a) => s + a.value, 0))} icon={<CalendarDays className="w-5 h-5" />} tone="secondary" />
      </div>
      <DataTable
        data={assets}
        rowKey={(r) => r.id}
        columns={[
          { key: "code", header: "Code", render: (r) => <span className="font-mono text-xs text-primary">{r.assetCode}</span> },
          { key: "name", header: "Asset Name", render: (r) => <span className="font-medium">{r.name}</span> },
          { key: "cat", header: "Category", render: (r) => r.category },
          { key: "loc", header: "Location", render: (r) => <span className="text-xs">{r.location}</span> },
          { key: "service", header: "Next Service", render: (r) => <span className="text-xs">{formatDateIN(r.nextServiceDate)}</span> },
          { key: "status", header: "Status", render: (r) => <StatusBadge label={r.status} tone={r.status === "Operational" ? "success" : "warning"} dot /> },
        ]}
      />
    </div>
  );
}

export function InventoryManagementPage() {
  const { inventory } = useAppState();
  return (
    <div className="space-y-6">
      <PageHeader title="Inventory Management" subtitle="Maintenance consumables, electrical spares, and housekeeping stock." />
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <StatCard label="Tracked SKUs" value={String(inventory.length)} icon={<Package className="w-5 h-5" />} tone="primary" />
        <StatCard label="Low Stock Alerts" value={String(inventory.filter((i) => i.status === "Low Stock").length)} icon={<Package className="w-5 h-5" />} tone="warning" />
      </div>
      <DataTable
        data={inventory}
        rowKey={(r) => r.id}
        columns={[
          { key: "sku", header: "SKU", render: (r) => <span className="font-mono text-xs text-primary">{r.sku}</span> },
          { key: "name", header: "Item", render: (r) => <span className="font-medium">{r.name}</span> },
          { key: "cat", header: "Category", render: (r) => r.category },
          { key: "qty", header: "In Stock", align: "right", render: (r) => <span className="tabular-nums font-semibold">{r.quantity} {r.unit}</span> },
          { key: "reorder", header: "Reorder Level", align: "right", render: (r) => <span className="tabular-nums text-xs">{r.reorderLevel} {r.unit}</span> },
          { key: "status", header: "Status", render: (r) => <StatusBadge label={r.status} tone={r.status === "In Stock" ? "success" : "warning"} dot /> },
        ]}
      />
    </div>
  );
}

export function StaffAttendancePage() {
  const { attendance } = useAppState();
  return (
    <div className="space-y-6">
      <PageHeader title="Staff Attendance" subtitle="Daily biometric / gate shift log for society staff." />
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <StatCard label="Present Today" value={String(attendance.filter((a) => a.status === "Present").length)} icon={<Users className="w-5 h-5" />} tone="success" />
        <StatCard label="Late Check-in" value={String(attendance.filter((a) => a.status === "Late").length)} icon={<Clock className="w-5 h-5" />} tone="warning" />
        <StatCard label="Absent" value={String(attendance.filter((a) => a.status === "Absent").length)} icon={<Users className="w-5 h-5" />} tone="danger" />
      </div>
      <DataTable
        data={attendance}
        rowKey={(r) => r.id}
        columns={[
          { key: "emp", header: "Code", render: (r) => <span className="font-mono text-xs text-primary">{r.empCode}</span> },
          { key: "name", header: "Staff Member", render: (r) => <span className="font-medium">{r.name}</span> },
          { key: "dept", header: "Department", render: (r) => r.department },
          { key: "in", header: "Check-In", render: (r) => <span className="text-xs">{r.checkIn}</span> },
          { key: "out", header: "Check-Out", render: (r) => <span className="text-xs">{r.checkOut}</span> },
          { key: "status", header: "Status", render: (r) => <StatusBadge label={r.status} tone={r.status === "Present" ? "success" : r.status === "Late" ? "warning" : "danger"} dot /> },
        ]}
      />
    </div>
  );
}
