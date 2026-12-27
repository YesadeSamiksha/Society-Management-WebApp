import { useState } from "react";
import { Plus, Edit2, Building, Home, Users, Award, UserCheck, Truck, Landmark } from "lucide-react";
import { Card, DataTable, Modal, PageHeader, StatCard, StatusBadge, type TableColumn } from "../../components/common/UiPrimitives";
import { useToast } from "../../components/common/ToastContext";
import { useAppState } from "../../context/AppStateContext";
import type {
  CommitteeMemberItem,
  MemberItem,
  StaffItem,
  UnitItem,
  VendorItem,
  WingItem,
} from "../../data/mock/societyData";
import { formatDateIN, formatINR } from "../../utils/format";

export function SocietyProfilePage() {
  const { societyProfile, setSocietyProfile, addAuditLog } = useAppState();
  const { showToast } = useToast();
  const [form, setForm] = useState(societyProfile);

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault();
    setSocietyProfile(form);
    addAuditLog("SOCIETY_UPDATED", "Society", "Updated society profile details (Demo)");
    showToast("Society profile updated successfully.", "success");
  };

  return (
    <div className="space-y-6">
      <PageHeader title="Society Profile" subtitle="Registered details, statutory identifiers, and office contact" />
      <form onSubmit={handleSave} className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <Card title="Registration & Statutory Info" className="lg:col-span-2">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-sm">
            <div className="sm:col-span-2">
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Society Name</label>
              <input
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                required
                className="w-full px-3 py-2 rounded border border-outline-strong bg-surface-card"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Registration Number</label>
              <input
                value={form.registrationNo}
                onChange={(e) => setForm({ ...form, registrationNo: e.target.value })}
                required
                className="w-full px-3 py-2 rounded border border-outline-strong bg-surface-card font-mono text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Registration Date</label>
              <input
                type="date"
                value={form.registrationDate}
                onChange={(e) => setForm({ ...form, registrationDate: e.target.value })}
                className="w-full px-3 py-2 rounded border border-outline-strong bg-surface-card"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">PAN</label>
              <input
                value={form.pan}
                onChange={(e) => setForm({ ...form, pan: e.target.value })}
                className="w-full px-3 py-2 rounded border border-outline-strong bg-surface-card font-mono text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">GSTIN</label>
              <input
                value={form.gstin}
                onChange={(e) => setForm({ ...form, gstin: e.target.value })}
                className="w-full px-3 py-2 rounded border border-outline-strong bg-surface-card font-mono text-xs"
              />
            </div>
            <div className="sm:col-span-2">
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Registered Address</label>
              <input
                value={form.address}
                onChange={(e) => setForm({ ...form, address: e.target.value })}
                className="w-full px-3 py-2 rounded border border-outline-strong bg-surface-card"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Office Email</label>
              <input
                type="email"
                value={form.email}
                onChange={(e) => setForm({ ...form, email: e.target.value })}
                className="w-full px-3 py-2 rounded border border-outline-strong bg-surface-card"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Office Phone</label>
              <input
                value={form.phone}
                onChange={(e) => setForm({ ...form, phone: e.target.value })}
                className="w-full px-3 py-2 rounded border border-outline-strong bg-surface-card"
              />
            </div>
          </div>
          <div className="mt-5 flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setForm(societyProfile)}
              className="px-4 py-2 text-sm rounded border border-outline-strong bg-surface-card hover:bg-surface-subtle"
            >
              Reset
            </button>
            <button
              type="submit"
              className="px-4 py-2 text-sm font-medium rounded bg-primary text-on-primary hover:bg-on-primary-container"
            >
              Save Profile
            </button>
          </div>
        </Card>

        <Card title="Society Snapshot">
          <div className="space-y-4 text-sm">
            <div className="flex items-center gap-3 p-3 rounded bg-surface-subtle">
              <Landmark className="w-5 h-5 text-primary" />
              <div>
                <div className="font-semibold text-on-surface">{form.city}, {form.state}</div>
                <div className="text-xs text-on-surface-variant">PIN: {form.pincode}</div>
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="p-3 rounded border border-outline">
                <div className="text-xs text-on-surface-variant">Wings</div>
                <div className="text-lg font-semibold text-on-surface">{form.totalWings}</div>
              </div>
              <div className="p-3 rounded border border-outline">
                <div className="text-xs text-on-surface-variant">Total Units</div>
                <div className="text-lg font-semibold text-on-surface">{form.totalUnits}</div>
              </div>
            </div>
          </div>
        </Card>
      </form>
    </div>
  );
}

export function BuildingsWingsPage() {
  const { wings, setWings } = useAppState();
  const { showToast } = useToast();
  const [open, setOpen] = useState(false);
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [floors, setFloors] = useState("6");
  const [supervisor, setSupervisor] = useState("Ramesh Patil");

  const handleAdd = (e: React.FormEvent) => {
    e.preventDefault();
    const item: WingItem = {
      id: `w-${Date.now()}`,
      code: code.trim().toUpperCase(),
      name: name.trim(),
      floors: Number(floors) || 6,
      unitsPerFloor: 4,
      totalUnits: (Number(floors) || 6) * 4,
      occupiedUnits: (Number(floors) || 6) * 4,
      supervisor,
    };
    setWings((prev) => [...prev, item]);
    setOpen(false);
    setCode("");
    setName("");
    showToast(`Wing ${item.code} added.`, "success");
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Buildings & Wings"
        subtitle="Manage towers, floors, unit capacity, and wing supervisors"
        actions={
          <button
            type="button"
            onClick={() => setOpen(true)}
            className="inline-flex items-center gap-2 px-4 py-2 rounded bg-primary text-on-primary text-sm font-medium hover:bg-on-primary-container"
          >
            <Plus className="w-4 h-4" /> Add Wing
          </button>
        }
      />
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        {wings.map((w) => (
          <Card key={w.id}>
            <div className="flex items-start justify-between">
              <div>
                <span className="inline-flex px-2 py-0.5 rounded bg-primary-container text-primary text-xs font-semibold">
                  Wing {w.code}
                </span>
                <h3 className="text-base font-semibold text-on-surface mt-2">{w.name}</h3>
              </div>
              <Building className="w-5 h-5 text-on-surface-variant" />
            </div>
            <div className="mt-4 space-y-1.5 text-xs text-on-surface-variant">
              <div className="flex justify-between"><span>Floors:</span><strong className="text-on-surface">{w.floors}</strong></div>
              <div className="flex justify-between"><span>Occupied / Total:</span><strong className="text-on-surface">{w.occupiedUnits} / {w.totalUnits}</strong></div>
              <div className="flex justify-between"><span>Supervisor:</span><strong className="text-on-surface">{w.supervisor}</strong></div>
            </div>
          </Card>
        ))}
      </div>

      <Modal open={open} onClose={() => setOpen(false)} title="Add Building / Wing">
        <form onSubmit={handleAdd} className="space-y-3 text-sm">
          <div>
            <label className="block text-xs font-medium mb-1">Wing Code</label>
            <input required value={code} onChange={(e) => setCode(e.target.value)} placeholder="E" className="w-full px-3 py-2 rounded border border-outline-strong" />
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Wing Name</label>
            <input required value={name} onChange={(e) => setName(e.target.value)} placeholder="Wing E — Eucalyptus" className="w-full px-3 py-2 rounded border border-outline-strong" />
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Floors</label>
            <input type="number" min={1} required value={floors} onChange={(e) => setFloors(e.target.value)} className="w-full px-3 py-2 rounded border border-outline-strong" />
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Supervisor</label>
            <input required value={supervisor} onChange={(e) => setSupervisor(e.target.value)} className="w-full px-3 py-2 rounded border border-outline-strong" />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setOpen(false)} className="px-3 py-1.5 rounded border border-outline-strong">Cancel</button>
            <button type="submit" className="px-4 py-1.5 rounded bg-primary text-on-primary font-medium">Create Wing</button>
          </div>
        </form>
      </Modal>
    </div>
  );
}

export function FlatsUnitsPage() {
  const { units, setUnits } = useAppState();
  const { showToast } = useToast();
  const [wingFilter, setWingFilter] = useState("ALL");
  const [open, setOpen] = useState(false);
  const [flatNo, setFlatNo] = useState("");
  const [wing, setWing] = useState("A");
  const [area, setArea] = useState("980");
  const [owner, setOwner] = useState("");

  const filtered = wingFilter === "ALL" ? units : units.filter((u) => u.wing === wingFilter);

  const columns: TableColumn<UnitItem>[] = [
    { key: "flat", header: "Flat / Unit", sortValue: (r) => r.flatNumber, render: (r) => <span className="font-mono font-semibold text-primary">{r.flatNumber}</span> },
    { key: "wing", header: "Wing", render: (r) => `Wing ${r.wing}` },
    { key: "type", header: "Configuration", render: (r) => r.type },
    { key: "area", header: "Area (Sq.Ft.)", align: "right", sortValue: (r) => r.areaSqft, render: (r) => <span className="tabular-nums">{r.areaSqft}</span> },
    { key: "owner", header: "Owner", render: (r) => r.ownerName },
    {
      key: "occ",
      header: "Occupancy",
      render: (r) => (
        <StatusBadge
          label={r.occupancy}
          tone={r.occupancy === "Owner Occupied" ? "success" : r.occupancy === "Tenant Occupied" ? "primary" : "warning"}
        />
      ),
    },
    { key: "due", header: "Outstanding", align: "right", sortValue: (r) => r.outstanding, render: (r) => <span className="tabular-nums font-medium">{formatINR(r.outstanding)}</span> },
  ];

  const handleAdd = (e: React.FormEvent) => {
    e.preventDefault();
    const next: UnitItem = {
      id: `u-${Date.now()}`,
      flatNumber: flatNo.trim().toUpperCase(),
      wing,
      floor: 1,
      type: "2 BHK",
      areaSqft: Number(area) || 980,
      occupancy: "Owner Occupied",
      ownerName: owner.trim(),
      outstanding: 0,
    };
    setUnits((prev) => [next, ...prev]);
    setOpen(false);
    setFlatNo("");
    setOwner("");
    showToast(`Unit ${next.flatNumber} added.`, "success");
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Flats & Units"
        subtitle="Master unit directory with carpet area, occupancy, and dues"
        actions={
          <button
            type="button"
            onClick={() => setOpen(true)}
            className="inline-flex items-center gap-2 px-4 py-2 rounded bg-primary text-on-primary text-sm font-medium hover:bg-on-primary-container"
          >
            <Plus className="w-4 h-4" /> Add Unit
          </button>
        }
      />

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <StatCard label="Listed Units" value={String(units.length)} icon={<Home className="w-4 h-4" />} />
        <StatCard label="Owner Occupied" value={String(units.filter((u) => u.occupancy === "Owner Occupied").length)} tone="success" />
        <StatCard label="Total Unit Dues" value={formatINR(units.reduce((s, u) => s + u.outstanding, 0))} tone="warning" />
      </div>

      <DataTable
        data={filtered}
        columns={columns}
        rowKey={(r) => r.id}
        searchPlaceholder="Search flat or owner..."
        searchFilter={(r, q) => r.flatNumber.toLowerCase().includes(q) || r.ownerName.toLowerCase().includes(q)}
        filterSlot={
          <select
            aria-label="Filter by wing"
            value={wingFilter}
            onChange={(e) => setWingFilter(e.target.value)}
            className="px-3 py-1.5 text-sm rounded border border-outline-strong bg-surface-card"
          >
            <option value="ALL">All Wings</option>
            <option value="A">Wing A</option>
            <option value="B">Wing B</option>
            <option value="C">Wing C</option>
            <option value="D">Wing D</option>
          </select>
        }
      />

      <Modal open={open} onClose={() => setOpen(false)} title="Add Flat / Unit">
        <form onSubmit={handleAdd} className="space-y-3 text-sm">
          <div>
            <label className="block text-xs font-medium mb-1">Flat Number</label>
            <input required value={flatNo} onChange={(e) => setFlatNo(e.target.value)} placeholder="A-601" className="w-full px-3 py-2 rounded border border-outline-strong" />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium mb-1">Wing</label>
              <select value={wing} onChange={(e) => setWing(e.target.value)} className="w-full px-3 py-2 rounded border border-outline-strong">
                <option value="A">Wing A</option>
                <option value="B">Wing B</option>
                <option value="C">Wing C</option>
                <option value="D">Wing D</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Area (Sq.Ft.)</label>
              <input type="number" required value={area} onChange={(e) => setArea(e.target.value)} className="w-full px-3 py-2 rounded border border-outline-strong" />
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Owner Name</label>
            <input required value={owner} onChange={(e) => setOwner(e.target.value)} className="w-full px-3 py-2 rounded border border-outline-strong" />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setOpen(false)} className="px-3 py-1.5 rounded border border-outline-strong">Cancel</button>
            <button type="submit" className="px-4 py-1.5 rounded bg-primary text-on-primary font-medium">Save Unit</button>
          </div>
        </form>
      </Modal>
    </div>
  );
}

export function MembersResidentsPage() {
  const { members, setMembers } = useAppState();
  const { showToast } = useToast();
  const [roleFilter, setRoleFilter] = useState("ALL");
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [flat, setFlat] = useState("A-101");
  const [role, setRole] = useState<MemberItem["role"]>("Owner");
  const [phone, setPhone] = useState("");

  const filtered = roleFilter === "ALL" ? members : members.filter((m) => m.role === roleFilter);

  const columns: TableColumn<MemberItem>[] = [
    { key: "name", header: "Member Name", sortValue: (r) => r.name, render: (r) => <span className="font-medium text-on-surface">{r.name}</span> },
    { key: "flat", header: "Flat", render: (r) => <span className="font-mono">{r.flatNumber}</span> },
    { key: "role", header: "Role", render: (r) => <StatusBadge label={r.role} tone={r.role === "Owner" ? "primary" : "secondary"} /> },
    { key: "phone", header: "Phone", render: (r) => r.phone },
    { key: "share", header: "Share Cert.", render: (r) => <span className="font-mono text-xs">{r.shareCertNo}</span> },
    { key: "move", header: "Move-In Date", render: (r) => formatDateIN(r.moveInDate) },
    { key: "status", header: "Status", render: (r) => <StatusBadge label={r.status} tone={r.status === "Active" ? "success" : "neutral"} /> },
  ];

  const handleAdd = (e: React.FormEvent) => {
    e.preventDefault();
    const item: MemberItem = {
      id: `m-${Date.now()}`,
      name: name.trim(),
      flatNumber: flat.trim().toUpperCase(),
      role,
      phone: phone.trim() || "98201 99000",
      email: "member@example.in",
      shareCertNo: role === "Owner" ? `SC-${members.length + 90}` : "—",
      moveInDate: new Date().toISOString().slice(0, 10),
      status: "Active",
    };
    setMembers((prev) => [item, ...prev]);
    setOpen(false);
    setName("");
    setPhone("");
    showToast(`Member ${item.name} added.`, "success");
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Members & Residents"
        subtitle="Owners, co-owners, and tenants with share certificate records"
        actions={
          <button
            type="button"
            onClick={() => setOpen(true)}
            className="inline-flex items-center gap-2 px-4 py-2 rounded bg-primary text-on-primary text-sm font-medium"
          >
            <Plus className="w-4 h-4" /> Add Member
          </button>
        }
      />
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <StatCard label="Total Residents" value={String(members.length)} icon={<Users className="w-4 h-4" />} />
        <StatCard label="Registered Owners" value={String(members.filter((m) => m.role === "Owner").length)} tone="primary" />
        <StatCard label="Active Tenants" value={String(members.filter((m) => m.role === "Tenant").length)} tone="secondary" />
      </div>
      <DataTable
        data={filtered}
        columns={columns}
        rowKey={(r) => r.id}
        searchPlaceholder="Search member, flat, phone..."
        searchFilter={(r, q) => r.name.toLowerCase().includes(q) || r.flatNumber.toLowerCase().includes(q) || r.phone.includes(q)}
        filterSlot={
          <select
            aria-label="Filter by member role"
            value={roleFilter}
            onChange={(e) => setRoleFilter(e.target.value)}
            className="px-3 py-1.5 text-sm rounded border border-outline-strong bg-surface-card"
          >
            <option value="ALL">All Roles</option>
            <option value="Owner">Owner</option>
            <option value="Co-Owner">Co-Owner</option>
            <option value="Tenant">Tenant</option>
          </select>
        }
      />

      <Modal open={open} onClose={() => setOpen(false)} title="Add Member / Resident">
        <form onSubmit={handleAdd} className="space-y-3 text-sm">
          <div>
            <label className="block text-xs font-medium mb-1">Full Name</label>
            <input required value={name} onChange={(e) => setName(e.target.value)} className="w-full px-3 py-2 rounded border border-outline-strong" />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium mb-1">Flat Number</label>
              <input required value={flat} onChange={(e) => setFlat(e.target.value)} className="w-full px-3 py-2 rounded border border-outline-strong" />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Role</label>
              <select value={role} onChange={(e) => setRole(e.target.value as MemberItem["role"])} className="w-full px-3 py-2 rounded border border-outline-strong">
                <option value="Owner">Owner</option>
                <option value="Co-Owner">Co-Owner</option>
                <option value="Tenant">Tenant</option>
              </select>
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Phone</label>
            <input required value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="98201 00000" className="w-full px-3 py-2 rounded border border-outline-strong" />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setOpen(false)} className="px-3 py-1.5 rounded border border-outline-strong">Cancel</button>
            <button type="submit" className="px-4 py-1.5 rounded bg-primary text-on-primary font-medium">Add Member</button>
          </div>
        </form>
      </Modal>
    </div>
  );
}

export function CommitteeMembersPage() {
  const { committee, setCommittee } = useAppState();
  const { showToast } = useToast();
  const [editItem, setEditItem] = useState<CommitteeMemberItem | null>(null);

  const columns: TableColumn<CommitteeMemberItem>[] = [
    { key: "name", header: "Office Bearer", render: (r) => <span className="font-medium text-on-surface">{r.name}</span> },
    { key: "desig", header: "Designation", render: (r) => <StatusBadge label={r.designation} tone="primary" /> },
    { key: "flat", header: "Flat", render: (r) => <span className="font-mono">{r.flatNumber}</span> },
    { key: "phone", header: "Contact", render: (r) => r.phone },
    { key: "tenure", header: "Tenure", render: (r) => `${formatDateIN(r.tenureFrom)} – ${formatDateIN(r.tenureTo)}` },
    { key: "status", header: "Status", render: (r) => <StatusBadge label={r.status} tone={r.status === "Active" ? "success" : "warning"} /> },
    {
      key: "act",
      header: "Action",
      align: "right",
      render: (r) => (
        <button
          type="button"
          onClick={() => setEditItem(r)}
          className="inline-flex items-center gap-1 text-xs text-primary hover:underline"
        >
          <Edit2 className="w-3.5 h-3.5" /> Edit
        </button>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader title="Managing Committee" subtitle="Elected office bearers and statutory committee tenure" />
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <StatCard label="Committee Size" value={String(committee.length)} icon={<Award className="w-4 h-4" />} />
        <StatCard label="Active Bearers" value={String(committee.filter((c) => c.status === "Active").length)} tone="success" />
        <StatCard label="Term Ending Soon" value={String(committee.filter((c) => c.status === "Term Ending").length)} tone="warning" />
      </div>
      <DataTable
        data={committee}
        columns={columns}
        rowKey={(r) => r.id}
        searchPlaceholder="Search office bearer..."
        searchFilter={(r, q) => r.name.toLowerCase().includes(q) || r.designation.toLowerCase().includes(q)}
      />
      <Modal open={!!editItem} onClose={() => setEditItem(null)} title="Update Committee Member">
        {editItem && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              setCommittee((prev) => prev.map((c) => (c.id === editItem.id ? editItem : c)));
              setEditItem(null);
              showToast("Committee record updated.", "success");
            }}
            className="space-y-3 text-sm"
          >
            <div>
              <label className="block text-xs font-medium mb-1">Name</label>
              <input
                value={editItem.name}
                onChange={(e) => setEditItem({ ...editItem, name: e.target.value })}
                className="w-full px-3 py-2 rounded border border-outline-strong"
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Phone</label>
              <input
                value={editItem.phone}
                onChange={(e) => setEditItem({ ...editItem, phone: e.target.value })}
                className="w-full px-3 py-2 rounded border border-outline-strong"
              />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setEditItem(null)} className="px-3 py-1.5 rounded border border-outline-strong">Cancel</button>
              <button type="submit" className="px-4 py-1.5 rounded bg-primary text-on-primary font-medium">Save</button>
            </div>
          </form>
        )}
      </Modal>
    </div>
  );
}

export function StaffEmployeesPage() {
  const { staff, setStaff } = useAppState();
  const { showToast } = useToast();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [dept, setDept] = useState<StaffItem["department"]>("Security");
  const [role, setRole] = useState("");
  const [salary, setSalary] = useState("18000");

  const columns: TableColumn<StaffItem>[] = [
    { key: "code", header: "Code", render: (r) => <span className="font-mono text-xs">{r.empCode}</span> },
    { key: "name", header: "Staff Name", render: (r) => <span className="font-medium text-on-surface">{r.name}</span> },
    { key: "dept", header: "Department", render: (r) => r.department },
    { key: "role", header: "Role", render: (r) => r.role },
    { key: "shift", header: "Shift", render: (r) => <span className="text-xs">{r.shift}</span> },
    { key: "sal", header: "Monthly Salary", align: "right", render: (r) => <span className="tabular-nums">{formatINR(r.salary)}</span> },
    { key: "status", header: "Status", render: (r) => <StatusBadge label={r.status} tone={r.status === "Active" ? "success" : "warning"} /> },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Staff & Employees"
        subtitle="Society office, security, housekeeping, and maintenance personnel"
        actions={
          <button
            type="button"
            onClick={() => setOpen(true)}
            className="inline-flex items-center gap-2 px-4 py-2 rounded bg-primary text-on-primary text-sm font-medium"
          >
            <Plus className="w-4 h-4" /> Add Staff
          </button>
        }
      />
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <StatCard label="Total Staff" value={String(staff.length)} icon={<UserCheck className="w-4 h-4" />} />
        <StatCard label="Monthly Payroll" value={formatINR(staff.reduce((s, x) => s + x.salary, 0))} tone="secondary" />
        <StatCard label="On Leave" value={String(staff.filter((x) => x.status === "On Leave").length)} tone="warning" />
      </div>
      <DataTable
        data={staff}
        columns={columns}
        rowKey={(r) => r.id}
        searchPlaceholder="Search staff or department..."
        searchFilter={(r, q) => r.name.toLowerCase().includes(q) || r.department.toLowerCase().includes(q)}
      />
      <Modal open={open} onClose={() => setOpen(false)} title="Add Staff Member">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setStaff((prev) => [
              ...prev,
              {
                id: `st-${Date.now()}`,
                empCode: `EMP-0${prev.length + 1}`,
                name: name.trim(),
                department: dept,
                role: role.trim() || "Support Staff",
                shift: "Morning (7 AM–3 PM)",
                phone: "98190 99000",
                salary: Number(salary) || 18000,
                status: "Active",
              },
            ]);
            setOpen(false);
            setName("");
            setRole("");
            showToast("Staff member added.", "success");
          }}
          className="space-y-3 text-sm"
        >
          <div>
            <label className="block text-xs font-medium mb-1">Name</label>
            <input required value={name} onChange={(e) => setName(e.target.value)} className="w-full px-3 py-2 rounded border border-outline-strong" />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium mb-1">Department</label>
              <select value={dept} onChange={(e) => setDept(e.target.value as StaffItem["department"])} className="w-full px-3 py-2 rounded border border-outline-strong">
                <option value="Security">Security</option>
                <option value="Housekeeping">Housekeeping</option>
                <option value="Maintenance">Maintenance</option>
                <option value="Office">Office</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Salary (INR)</label>
              <input type="number" required value={salary} onChange={(e) => setSalary(e.target.value)} className="w-full px-3 py-2 rounded border border-outline-strong" />
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Role</label>
            <input required value={role} onChange={(e) => setRole(e.target.value)} className="w-full px-3 py-2 rounded border border-outline-strong" />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setOpen(false)} className="px-3 py-1.5 rounded border border-outline-strong">Cancel</button>
            <button type="submit" className="px-4 py-1.5 rounded bg-primary text-on-primary font-medium">Save</button>
          </div>
        </form>
      </Modal>
    </div>
  );
}

export function VendorsPage() {
  const { vendors, setVendors } = useAppState();
  const { showToast } = useToast();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [cat, setCat] = useState<VendorItem["category"]>("Electrical");
  const [retainer, setRetainer] = useState("15000");

  const columns: TableColumn<VendorItem>[] = [
    { key: "name", header: "Vendor Name", render: (r) => <span className="font-medium text-on-surface">{r.name}</span> },
    { key: "cat", header: "Category", render: (r) => r.category },
    { key: "contact", header: "Contact", render: (r) => `${r.contactPerson} (${r.phone})` },
    { key: "gst", header: "GSTIN", render: (r) => <span className="font-mono text-xs">{r.gstin}</span> },
    { key: "end", header: "Contract End", render: (r) => formatDateIN(r.contractEnd) },
    { key: "ret", header: "Monthly Retainer", align: "right", render: (r) => <span className="tabular-nums">{formatINR(r.monthlyRetainer)}</span> },
    { key: "status", header: "Status", render: (r) => <StatusBadge label={r.status} tone={r.status === "Active" ? "success" : "warning"} /> },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Vendors & AMC Contracts"
        subtitle="Annual maintenance contracts, service agencies, and monthly retainers"
        actions={
          <button
            type="button"
            onClick={() => setOpen(true)}
            className="inline-flex items-center gap-2 px-4 py-2 rounded bg-primary text-on-primary text-sm font-medium"
          >
            <Plus className="w-4 h-4" /> Add Vendor
          </button>
        }
      />
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <StatCard label="Active Vendors" value={String(vendors.length)} icon={<Truck className="w-4 h-4" />} />
        <StatCard label="Monthly AMC Outflow" value={formatINR(vendors.reduce((s, v) => s + v.monthlyRetainer, 0))} tone="secondary" />
        <StatCard label="Renewals Due" value={String(vendors.filter((v) => v.status === "Renewal Due").length)} tone="warning" />
      </div>
      <DataTable
        data={vendors}
        columns={columns}
        rowKey={(r) => r.id}
        searchPlaceholder="Search vendor or category..."
        searchFilter={(r, q) => r.name.toLowerCase().includes(q) || r.category.toLowerCase().includes(q)}
      />
      <Modal open={open} onClose={() => setOpen(false)} title="Add Vendor">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setVendors((prev) => [
              ...prev,
              {
                id: `v-${Date.now()}`,
                name: name.trim(),
                category: cat,
                contactPerson: "Account Manager",
                phone: "98211 99000",
                gstin: "27AAACT0000A1Z5",
                contractEnd: "2027-12-31",
                monthlyRetainer: Number(retainer) || 15000,
                status: "Active",
              },
            ]);
            setOpen(false);
            setName("");
            showToast("Vendor added.", "success");
          }}
          className="space-y-3 text-sm"
        >
          <div>
            <label className="block text-xs font-medium mb-1">Vendor Name</label>
            <input required value={name} onChange={(e) => setName(e.target.value)} className="w-full px-3 py-2 rounded border border-outline-strong" />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium mb-1">Category</label>
              <select value={cat} onChange={(e) => setCat(e.target.value as VendorItem["category"])} className="w-full px-3 py-2 rounded border border-outline-strong">
                <option value="Electrical">Electrical</option>
                <option value="Plumbing">Plumbing</option>
                <option value="Lift AMC">Lift AMC</option>
                <option value="Security Agency">Security Agency</option>
                <option value="Housekeeping">Housekeeping</option>
                <option value="Water Tanker">Water Tanker</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Monthly Retainer (INR)</label>
              <input type="number" required value={retainer} onChange={(e) => setRetainer(e.target.value)} className="w-full px-3 py-2 rounded border border-outline-strong" />
            </div>
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setOpen(false)} className="px-3 py-1.5 rounded border border-outline-strong">Cancel</button>
            <button type="submit" className="px-4 py-1.5 rounded bg-primary text-on-primary font-medium">Add Vendor</button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
