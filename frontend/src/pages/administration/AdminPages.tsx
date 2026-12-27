import { useState } from "react";
import { KeyRound, Plus, Settings, Shield, UserCheck } from "lucide-react";
import { Card, DataTable, Modal, PageHeader, StatusBadge } from "../../components/common/UiPrimitives";
import { useToast } from "../../components/common/ToastContext";
import { useAppState } from "../../context/AppStateContext";
import type { UserRoleItem } from "../../data/mock/operationsData";

export function UserManagementPage() {
  const { users, setUsers, addAuditLog } = useAppState();
  const { showToast } = useToast();
  const [openAdd, setOpenAdd] = useState(false);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<UserRoleItem["role"]>("Accountant");

  const handleInvite = (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !email.trim()) return;
    setUsers((prev) => [
      { id: `usr-${Date.now()}`, name: name.trim(), email: email.trim(), role, lastActive: "Invited", status: "Invited" },
      ...prev,
    ]);
    addAuditLog("Invited User", "Administration", `Invited ${name.trim()} as ${role}`);
    showToast(`Invitation sent to ${email.trim()} (Demo).`, "success");
    setName("");
    setEmail("");
    setOpenAdd(false);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="User Management"
        subtitle="Manage SocietyDesk admin, treasurer, accountant, and gate security accounts."
        actions={
          <button
            type="button"
            onClick={() => setOpenAdd(true)}
            className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium rounded bg-primary text-white hover:bg-on-primary-container"
          >
            <Plus className="w-4 h-4" />
            Invite User
          </button>
        }
      />

      <DataTable
        data={users}
        rowKey={(r) => r.id}
        columns={[
          { key: "name", header: "User", render: (r) => <div><div className="font-medium">{r.name}</div><div className="text-xs text-text-secondary">{r.email}</div></div> },
          { key: "role", header: "Role", render: (r) => <StatusBadge label={r.role} tone="primary" /> },
          { key: "active", header: "Last Active", render: (r) => <span className="text-xs text-on-surface-variant">{r.lastActive}</span> },
          { key: "status", header: "Status", render: (r) => <StatusBadge label={r.status} tone={r.status === "Active" ? "success" : "warning"} dot /> },
        ]}
      />

      <Modal open={openAdd} onClose={() => setOpenAdd(false)} title="Invite Admin / Staff User" maxWidth="max-w-md">
        <form onSubmit={handleInvite} className="space-y-4 text-sm">
          <div>
            <label className="block text-xs font-medium text-on-surface-variant mb-1">Full Name</label>
            <input type="text" value={name} onChange={(e) => setName(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card" required />
          </div>
          <div>
            <label className="block text-xs font-medium text-on-surface-variant mb-1">Email Address</label>
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card" required />
          </div>
          <div>
            <label className="block text-xs font-medium text-on-surface-variant mb-1">Role</label>
            <select value={role} onChange={(e) => setRole(e.target.value as UserRoleItem["role"])} className="w-full px-3 py-2 rounded border border-outline bg-surface-card">
              <option value="Super Admin">Super Admin</option>
              <option value="Treasurer">Treasurer</option>
              <option value="Accountant">Accountant</option>
              <option value="Manager">Manager</option>
              <option value="Gate Security">Gate Security</option>
            </select>
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setOpenAdd(false)} className="px-3.5 py-2 text-xs rounded border border-outline-strong bg-surface-card">Cancel</button>
            <button type="submit" className="px-4 py-2 text-xs font-medium rounded bg-primary text-white">Send Invite</button>
          </div>
        </form>
      </Modal>
    </div>
  );
}

export function RolesPermissionsPage() {
  const matrix = [
    { module: "Billing & Charge Heads", admin: "Full", treasurer: "Approve", accountant: "Draft", security: "None" },
    { module: "Payments & Receipts", admin: "Full", treasurer: "Full", accountant: "Record", security: "None" },
    { module: "Advance Credits & Reversals", admin: "Full", treasurer: "Approve", accountant: "View", security: "None" },
    { module: "General Ledger & Audit", admin: "Full", treasurer: "Full", accountant: "Full", security: "None" },
    { module: "Visitors & Gate Log", admin: "Full", treasurer: "View", accountant: "None", security: "Full" },
  ];

  return (
    <div className="space-y-6">
      <PageHeader title="Roles & Permissions" subtitle="Role-based access control matrix across SocietyDesk modules." />
      <Card>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-outline text-xs uppercase text-text-secondary bg-surface-subtle/60">
                <th className="px-3 py-2 text-left">Module</th>
                <th className="px-3 py-2 text-center">Super Admin</th>
                <th className="px-3 py-2 text-center">Treasurer</th>
                <th className="px-3 py-2 text-center">Accountant</th>
                <th className="px-3 py-2 text-center">Gate Security</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-outline">
              {matrix.map((m) => (
                <tr key={m.module}>
                  <td className="px-3 py-2.5 font-medium">{m.module}</td>
                  <td className="px-3 py-2.5 text-center"><StatusBadge label={m.admin} tone="success" /></td>
                  <td className="px-3 py-2.5 text-center"><StatusBadge label={m.treasurer} tone="primary" /></td>
                  <td className="px-3 py-2.5 text-center"><StatusBadge label={m.accountant} tone="secondary" /></td>
                  <td className="px-3 py-2.5 text-center"><StatusBadge label={m.security} tone="neutral" /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

export function SettingsPage() {
  const { showToast } = useToast();
  const [billPrefix, setBillPrefix] = useState("BILL-2026-");
  const [receiptPrefix, setReceiptPrefix] = useState("RCP-2026-");
  const [graceDays, setGraceDays] = useState("15");
  const [docxNotice, setDocxNotice] = useState(true);

  return (
    <div className="space-y-6 max-w-2xl">
      <PageHeader title="System Settings" subtitle="Billing prefixes, DOCX export preferences, and financial defaults." />
      <Card>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            showToast("System settings saved (Demo).", "success");
          }}
          className="space-y-4 text-sm"
        >
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Bill Number Prefix</label>
              <input type="text" value={billPrefix} onChange={(e) => setBillPrefix(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card font-mono text-xs" />
            </div>
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Receipt Number Prefix</label>
              <input type="text" value={receiptPrefix} onChange={(e) => setReceiptPrefix(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card font-mono text-xs" />
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium text-on-surface-variant mb-1">Default Payment Grace Period (Days)</label>
            <input type="number" value={graceDays} onChange={(e) => setGraceDays(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card tabular-nums" />
          </div>
          <label className="flex items-center gap-2 text-xs text-on-surface-variant">
            <input type="checkbox" checked={docxNotice} onChange={(e) => setDocxNotice(e.target.checked)} />
            Show local DOCX-to-PDF conversion instruction on Bill & Receipt screens
          </label>
          <div className="flex items-center gap-2 pt-2">
            <button type="submit" className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium rounded bg-primary text-white hover:bg-on-primary-container">
              <Settings className="w-4 h-4" />
              Save Settings
            </button>
          </div>
        </form>
      </Card>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <Card>
          <div className="flex items-center gap-2 text-sm font-semibold"><Shield className="w-4 h-4 text-primary" /> Security Mode</div>
          <p className="text-xs text-on-surface-variant mt-1">Frontend Demo Mode active. Backend API calls are disconnected in this phase.</p>
        </Card>
        <Card>
          <div className="flex items-center gap-2 text-sm font-semibold"><KeyRound className="w-4 h-4 text-secondary" /> Session Policy</div>
          <p className="text-xs text-on-surface-variant mt-1">HttpOnly cookie + CSRF architecture ready for Phase 5 backend wiring.</p>
        </Card>
      </div>
    </div>
  );
}

export function AuditLogsPage() {
  const { auditLogs } = useAppState();
  return (
    <div className="space-y-6">
      <PageHeader title="Audit Logs" subtitle="Immutable activity trail of financial, billing, and administrative actions." />
      <DataTable
        data={auditLogs}
        rowKey={(r) => r.id}
        searchPlaceholder="Search actor, action or module..."
        searchFilter={(r, q) =>
          r.action.toLowerCase().includes(q) ||
          r.module.toLowerCase().includes(q) ||
          r.details.toLowerCase().includes(q)
        }
        columns={[
          { key: "time", header: "Timestamp", render: (r) => <span className="font-mono text-xs">{r.timestamp}</span> },
          { key: "actor", header: "Actor", render: (r) => <span className="inline-flex items-center gap-1 text-xs font-medium"><UserCheck className="w-3.5 h-3.5 text-primary" />{r.actor}</span> },
          { key: "module", header: "Module", render: (r) => <StatusBadge label={r.module} tone="neutral" /> },
          { key: "action", header: "Action", render: (r) => <span className="font-medium">{r.action}</span> },
          { key: "details", header: "Details", render: (r) => <span className="text-xs text-on-surface-variant">{r.details}</span> },
        ]}
      />
    </div>
  );
}
