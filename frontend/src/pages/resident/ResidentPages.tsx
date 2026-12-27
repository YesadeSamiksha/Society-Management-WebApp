import { useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Bell,
  CalendarDays,
  CheckCircle2,
  ClipboardList,
  CreditCard,
  Download,
  FileText,
  Home,
  Plus,
  Receipt,
  User,
} from "lucide-react";
import {
  Card,
  DataTable,
  Modal,
  PageHeader,
  StatCard,
  StatusBadge,
} from "../../components/common/UiPrimitives";
import { useToast } from "../../components/common/ToastContext";
import { useAppState } from "../../context/AppStateContext";
import type { ComplaintItem } from "../../data/mock/operationsData";
import { formatDateIN, formatINR } from "../../utils/format";

const RESIDENT_FLAT = "A-402";
const RESIDENT_NAME = "Vikram Joshi";

export function ResidentDashboardPage() {
  const { bills, payments, complaints, notices } = useAppState();
  const navigate = useNavigate();

  const myBills = bills.filter((b) => b.flatNumber === RESIDENT_FLAT);
  const myDue = myBills.reduce((s, b) => s + b.balanceDue, 0);
  const myPaid = payments.filter((p) => p.flatNumber === RESIDENT_FLAT && p.status !== "Reversed");
  const myOpenTickets = complaints.filter((c) => c.flatNumber === RESIDENT_FLAT && c.status !== "Resolved");

  return (
    <div className="space-y-6">
      <PageHeader
        title={`Welcome, ${RESIDENT_NAME}`}
        subtitle={`Flat ${RESIDENT_FLAT} · Greenfield Residency CHS Ltd. (Demo Resident Portal)`}
        actions={
          <button
            type="button"
            onClick={() => navigate("/resident/bills")}
            className="px-4 py-2 text-sm font-medium rounded bg-primary text-white hover:bg-on-primary-container"
          >
            View & Pay Bills
          </button>
        }
      />

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          label="Current Due"
          value={formatINR(myDue)}
          subtext={myDue === 0 ? "All dues cleared" : "Due 15 Jan 2027"}
          icon={<FileText className="w-5 h-5" />}
          tone={myDue > 0 ? "warning" : "success"}
          onClick={() => navigate("/resident/bills")}
        />
        <StatCard
          label="Payments Recorded"
          value={String(myPaid.length)}
          subtext="Latest receipt verified"
          icon={<Receipt className="w-5 h-5" />}
          tone="primary"
          onClick={() => navigate("/resident/payments")}
        />
        <StatCard
          label="Active Complaints"
          value={String(myOpenTickets.length)}
          subtext="Track technician status"
          icon={<ClipboardList className="w-5 h-5" />}
          tone="secondary"
          onClick={() => navigate("/resident/complaints")}
        />
        <StatCard
          label="Pinned Notices"
          value={String(notices.filter((n) => n.pinned).length)}
          subtext="Latest AGM & water circulars"
          icon={<Bell className="w-5 h-5" />}
          tone="primary"
          onClick={() => navigate("/resident/notices")}
        />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card title="Recent Maintenance Bills" headerAction={<button type="button" onClick={() => navigate("/resident/bills")} className="text-xs font-medium text-primary hover:underline">All Bills →</button>}>
          <div className="divide-y divide-outline text-sm">
            {myBills.map((b) => (
              <div key={b.id} className="py-2.5 flex items-center justify-between">
                <div>
                  <div className="font-medium">{b.monthLabel} ({b.billNumber})</div>
                  <div className="text-xs text-text-secondary">Due {formatDateIN(b.dueDate)}</div>
                </div>
                <div className="text-right">
                  <div className="tabular-nums font-semibold">{formatINR(b.totalPayable)}</div>
                  <StatusBadge label={b.status} tone={b.status === "Paid" ? "success" : "warning"} dot />
                </div>
              </div>
            ))}
          </div>
        </Card>

        <Card title="Latest Society Notices" headerAction={<button type="button" onClick={() => navigate("/resident/notices")} className="text-xs font-medium text-primary hover:underline">Notice Board →</button>}>
          <div className="divide-y divide-outline text-sm">
            {notices.slice(0, 3).map((n) => (
              <div key={n.id} className="py-2.5">
                <div className="flex items-center justify-between">
                  <span className="font-medium">{n.title}</span>
                  <span className="text-xs text-text-secondary">{formatDateIN(n.publishedAt)}</span>
                </div>
                <p className="text-xs text-on-surface-variant mt-1">{n.summary}</p>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </div>
  );
}

export function MyBillsPage() {
  const { bills, setBills, payments, setPayments, setLedgerEntries } = useAppState();
  const { showToast } = useToast();
  const [payBillId, setPayBillId] = useState<string | null>(null);
  const [upiRef, setUpiRef] = useState("");

  const myBills = bills.filter((b) => b.flatNumber === RESIDENT_FLAT);
  const targetBill = myBills.find((b) => b.id === payBillId);

  const handleDemoPay = (e: React.FormEvent) => {
    e.preventDefault();
    if (!targetBill) return;
    const amt = targetBill.balanceDue;
    const receiptNo = `RCP-2026-${payments.length + 1091}`;
    setPayments((prev) => [
      {
        id: `pay-${Date.now()}`,
        receiptNumber: receiptNo,
        date: "2026-12-27",
        flatNumber: RESIDENT_FLAT,
        memberName: RESIDENT_NAME,
        billNumber: targetBill.billNumber,
        amount: amt,
        mode: "UPI",
        referenceNo: upiRef.trim() || `UPI-DEMO-${Date.now().toString().slice(-6)}`,
        allocatedPrincipal: targetBill.previousPrincipal,
        allocatedInterest: targetBill.interest,
        allocatedCurrent: Math.max(0, amt - targetBill.previousPrincipal - targetBill.interest),
        status: "Pending Review",
      },
      ...prev,
    ]);
    setBills((prev) =>
      prev.map((b) => (b.id === targetBill.id ? { ...b, paidAmount: b.totalPayable, balanceDue: 0, status: "Paid" } : b))
    );
    setLedgerEntries((prev) => [
      {
        id: `ldg-res-${Date.now()}`,
        date: "2026-12-27",
        flatNumber: RESIDENT_FLAT,
        particulars: `Resident Demo Payment (UPI · ${receiptNo})`,
        refNo: receiptNo,
        debit: 0,
        credit: amt,
        balance: 0,
      },
      ...prev,
    ]);
    showToast(`Demo payment submitted (${formatINR(amt)}). Receipt ${receiptNo} queued for admin verification.`, "success");
    setPayBillId(null);
    setUpiRef("");
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="My Maintenance Bills"
        subtitle={`Flat ${RESIDENT_FLAT} · Download DOCX bills and export locally as PDF.`}
      />

      <div className="p-3 rounded-md border border-primary/20 bg-primary-container/35 text-xs text-on-primary-container">
        Download the DOCX file and export it as PDF using Microsoft Word or LibreOffice on your computer.
      </div>

      <DataTable
        data={myBills}
        rowKey={(r) => r.id}
        columns={[
          { key: "bill", header: "Bill No", render: (r) => <span className="font-mono text-xs font-semibold text-primary">{r.billNumber}</span> },
          { key: "month", header: "Cycle", render: (r) => r.monthLabel },
          { key: "due", header: "Due Date", render: (r) => <span className="text-xs">{formatDateIN(r.dueDate)}</span> },
          { key: "total", header: "Total Payable", align: "right", render: (r) => <span className="tabular-nums font-semibold">{formatINR(r.totalPayable)}</span> },
          { key: "bal", header: "Balance Due", align: "right", render: (r) => <span className="tabular-nums font-semibold">{formatINR(r.balanceDue)}</span> },
          { key: "status", header: "Status", render: (r) => <StatusBadge label={r.status} tone={r.status === "Paid" ? "success" : "warning"} dot /> },
          {
            key: "action",
            header: "Actions",
            align: "right",
            render: (r) => (
              <div className="inline-flex gap-1.5">
                <button
                  type="button"
                  onClick={() => showToast(`Downloading ${r.billNumber}.docx (Demo)`, "info")}
                  className="inline-flex items-center gap-1 px-2.5 py-1 text-xs rounded border border-outline bg-surface-card hover:bg-surface-subtle"
                >
                  <Download className="w-3.5 h-3.5" />
                  DOCX
                </button>
                {r.balanceDue > 0 && (
                  <button
                    type="button"
                    onClick={() => setPayBillId(r.id)}
                    className="inline-flex items-center gap-1 px-2.5 py-1 text-xs rounded bg-primary text-white"
                  >
                    <CreditCard className="w-3.5 h-3.5" />
                    Pay Demo
                  </button>
                )}
              </div>
            ),
          },
        ]}
      />

      <Modal open={Boolean(targetBill)} onClose={() => setPayBillId(null)} title="Submit Demo Maintenance Payment" maxWidth="max-w-md">
        {targetBill && (
          <form onSubmit={handleDemoPay} className="space-y-4 text-sm">
            <div className="p-3 rounded bg-surface-subtle border border-outline flex justify-between font-semibold">
              <span>{targetBill.billNumber} ({targetBill.monthLabel})</span>
              <span className="tabular-nums text-primary">{formatINR(targetBill.balanceDue)}</span>
            </div>
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">UPI Transaction / UTR Reference</label>
              <input
                type="text"
                value={upiRef}
                onChange={(e) => setUpiRef(e.target.value)}
                placeholder="e.g. UPI-4361992011"
                className="w-full px-3 py-2 rounded border border-outline bg-surface-card"
                required
              />
            </div>
            <p className="text-xs text-text-secondary">
              Note: This is a frontend-only demo interaction and does not process real money.
            </p>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setPayBillId(null)} className="px-3.5 py-2 text-xs rounded border border-outline-strong bg-surface-card">Cancel</button>
              <button type="submit" className="px-4 py-2 text-xs font-medium rounded bg-primary text-white">Submit Payment</button>
            </div>
          </form>
        )}
      </Modal>
    </div>
  );
}

export function MyPaymentsPage() {
  const { payments } = useAppState();
  const { showToast } = useToast();
  const myPayments = payments.filter((p) => p.flatNumber === RESIDENT_FLAT);

  return (
    <div className="space-y-6">
      <PageHeader title="My Payment Receipts" subtitle={`Flat ${RESIDENT_FLAT} · Payment history and DOCX receipts.`} />
      <DataTable
        data={myPayments}
        rowKey={(r) => r.id}
        columns={[
          { key: "rcp", header: "Receipt No", render: (r) => <span className="font-mono text-xs font-semibold text-primary">{r.receiptNumber}</span> },
          { key: "date", header: "Date", render: (r) => <span className="text-xs">{formatDateIN(r.date)}</span> },
          { key: "mode", header: "Mode", render: (r) => `${r.mode} (${r.referenceNo})` },
          { key: "amt", header: "Amount", align: "right", render: (r) => <span className="tabular-nums font-semibold">{formatINR(r.amount)}</span> },
          { key: "status", header: "Status", render: (r) => <StatusBadge label={r.status} tone={r.status === "Verified" ? "success" : r.status === "Pending Review" ? "warning" : "danger"} dot /> },
          {
            key: "dl",
            header: "Receipt",
            align: "right",
            render: (r) => (
              <button
                type="button"
                onClick={() => showToast(`Downloading ${r.receiptNumber}.docx (Demo)`, "info")}
                className="inline-flex items-center gap-1 px-2.5 py-1 text-xs rounded border border-outline bg-surface-card hover:bg-surface-subtle"
              >
                <Download className="w-3.5 h-3.5" />
                DOCX
              </button>
            ),
          },
        ]}
      />
    </div>
  );
}

export function MyComplaintsPage() {
  const { complaints, setComplaints } = useAppState();
  const { showToast } = useToast();
  const [openAdd, setOpenAdd] = useState(false);
  const [category, setCategory] = useState<ComplaintItem["category"]>("Plumbing");
  const [subject, setSubject] = useState("");
  const [description, setDescription] = useState("");

  const myTickets = complaints.filter((c) => c.flatNumber === RESIDENT_FLAT);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!subject.trim()) return;
    const ticketNo = `CMP-2026-${complaints.length + 107}`;
    setComplaints((prev) => [
      {
        id: `cmp-${Date.now()}`,
        ticketNo,
        flatNumber: RESIDENT_FLAT,
        residentName: RESIDENT_NAME,
        category,
        subject: subject.trim(),
        priority: "Medium",
        assignedTo: "Society Helpdesk",
        createdAt: "2026-12-27",
        status: "Open",
        description: description.trim(),
      },
      ...prev,
    ]);
    showToast(`Complaint ${ticketNo} submitted.`, "success");
    setSubject("");
    setDescription("");
    setOpenAdd(false);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="My Complaints"
        subtitle={`Flat ${RESIDENT_FLAT} · Raise maintenance requests and track resolution.`}
        actions={
          <button
            type="button"
            onClick={() => setOpenAdd(true)}
            className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium rounded bg-primary text-white hover:bg-on-primary-container"
          >
            <Plus className="w-4 h-4" />
            Raise Complaint
          </button>
        }
      />

      <DataTable
        data={myTickets}
        rowKey={(r) => r.id}
        columns={[
          { key: "ticket", header: "Ticket", render: (r) => <span className="font-mono text-xs font-semibold text-primary">{r.ticketNo}</span> },
          { key: "cat", header: "Category", render: (r) => r.category },
          { key: "sub", header: "Subject", render: (r) => r.subject },
          { key: "assigned", header: "Assigned To", render: (r) => r.assignedTo },
          { key: "status", header: "Status", render: (r) => <StatusBadge label={r.status} tone={r.status === "Resolved" ? "success" : r.status === "In Progress" ? "warning" : "danger"} dot /> },
        ]}
      />

      <Modal open={openAdd} onClose={() => setOpenAdd(false)} title="Submit Maintenance Complaint" maxWidth="max-w-md">
        <form onSubmit={handleSubmit} className="space-y-4 text-sm">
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
            <label className="block text-xs font-medium text-on-surface-variant mb-1">Subject</label>
            <input type="text" value={subject} onChange={(e) => setSubject(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card" required />
          </div>
          <div>
            <label className="block text-xs font-medium text-on-surface-variant mb-1">Details</label>
            <textarea value={description} onChange={(e) => setDescription(e.target.value)} rows={3} className="w-full px-3 py-2 rounded border border-outline bg-surface-card" required />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setOpenAdd(false)} className="px-3.5 py-2 text-xs rounded border border-outline-strong bg-surface-card">Cancel</button>
            <button type="submit" className="px-4 py-2 text-xs font-medium rounded bg-primary text-white">Submit</button>
          </div>
        </form>
      </Modal>
    </div>
  );
}

export function ResidentFacilityBookingPage() {
  const { facilities, setFacilities } = useAppState();
  const { showToast } = useToast();
  const [facility, setFacility] = useState<"Clubhouse Hall" | "Terrace Lawn" | "Badminton Court" | "Guest Suite">("Clubhouse Hall");
  const [date, setDate] = useState("2027-01-12");
  const [slot, setSlot] = useState("6:00 PM – 9:00 PM");

  const myBookings = facilities.filter((f) => f.flatNumber === RESIDENT_FLAT);

  const handleBook = (e: React.FormEvent) => {
    e.preventDefault();
    setFacilities((prev) => [
      {
        id: `fac-${Date.now()}`,
        facility,
        flatNumber: RESIDENT_FLAT,
        residentName: RESIDENT_NAME,
        date,
        slot,
        fee: facility === "Badminton Court" ? 200 : 2500,
        status: "Pending",
      },
      ...prev,
    ]);
    showToast(`Booking request submitted for ${facility}.`, "success");
  };

  return (
    <div className="space-y-6">
      <PageHeader title="Book Society Facility" subtitle="Request Clubhouse Hall, Terrace Lawn, Badminton Court, or Guest Suite." />
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <Card title="New Booking Request">
          <form onSubmit={handleBook} className="space-y-4 text-sm">
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Facility</label>
              <select value={facility} onChange={(e) => setFacility(e.target.value as typeof facility)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card">
                <option value="Clubhouse Hall">Clubhouse Hall (₹2,500)</option>
                <option value="Terrace Lawn">Terrace Lawn (₹2,500)</option>
                <option value="Badminton Court">Badminton Court (₹200)</option>
                <option value="Guest Suite">Guest Suite (₹2,500)</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Date</label>
              <input type="date" value={date} onChange={(e) => setDate(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card" required />
            </div>
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Time Slot</label>
              <input type="text" value={slot} onChange={(e) => setSlot(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card" required />
            </div>
            <button type="submit" className="w-full inline-flex justify-center items-center gap-1.5 px-4 py-2 text-sm font-medium rounded bg-primary text-white">
              <CalendarDays className="w-4 h-4" />
              Request Booking
            </button>
          </form>
        </Card>

        <Card title="My Reservations" className="lg:col-span-2">
          <div className="divide-y divide-outline text-sm">
            {myBookings.length === 0 ? (
              <p className="py-4 text-on-surface-variant">No reservations found for {RESIDENT_FLAT}.</p>
            ) : (
              myBookings.map((b) => (
                <div key={b.id} className="py-3 flex items-center justify-between">
                  <div>
                    <div className="font-medium">{b.facility}</div>
                    <div className="text-xs text-text-secondary">{formatDateIN(b.date)} · {b.slot}</div>
                  </div>
                  <div className="text-right">
                    <div className="tabular-nums font-semibold">{formatINR(b.fee)}</div>
                    <StatusBadge label={b.status} tone={b.status === "Approved" ? "success" : b.status === "Pending" ? "warning" : "danger"} dot />
                  </div>
                </div>
              ))
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}

export function NoticesDocumentsPage() {
  const { notices, documents } = useAppState();
  const { showToast } = useToast();
  const residentDocs = documents.filter((d) => d.visibility === "All Residents");

  return (
    <div className="space-y-6">
      <PageHeader title="Notices & Society Documents" subtitle="Official circulars, bye-laws, and AGM minutes." />
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card title="Recent Notices">
          <div className="divide-y divide-outline text-sm">
            {notices.map((n) => (
              <div key={n.id} className="py-3">
                <div className="flex items-center justify-between">
                  <span className="font-semibold">{n.title}</span>
                  <StatusBadge label={n.category} tone="primary" />
                </div>
                <p className="text-xs text-on-surface-variant mt-1">{n.summary}</p>
              </div>
            ))}
          </div>
        </Card>

        <Card title="Shared Documents">
          <div className="divide-y divide-outline text-sm">
            {residentDocs.map((d) => (
              <div key={d.id} className="py-3 flex items-center justify-between gap-2">
                <div>
                  <div className="font-medium">{d.name}</div>
                  <div className="text-xs text-text-secondary">{d.category} · {d.size}</div>
                </div>
                <button
                  type="button"
                  onClick={() => showToast(`Downloading ${d.name} (Demo).`, "info")}
                  className="inline-flex items-center gap-1 px-2.5 py-1 text-xs rounded border border-outline bg-surface-card hover:bg-surface-subtle"
                >
                  <Download className="w-3.5 h-3.5" />
                  Download
                </button>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </div>
  );
}

export function MyProfilePage() {
  const { showToast } = useToast();
  const [phone, setPhone] = useState("+91 98201 44512");
  const [email, setEmail] = useState("vikram.joshi@example.in");
  const [vehicle, setVehicle] = useState("MH-43-EF-2044");

  return (
    <div className="space-y-6 max-w-2xl">
      <PageHeader title="My Profile" subtitle={`Flat ${RESIDENT_FLAT} · Owner Member Record`} />
      <Card>
        <div className="flex items-center gap-4 pb-4 border-b border-outline">
          <div className="w-12 h-12 rounded-full bg-primary text-white flex items-center justify-center font-semibold text-base">
            VJ
          </div>
          <div>
            <div className="font-semibold text-base flex items-center gap-2">
              {RESIDENT_NAME}
              <StatusBadge label="Primary Owner" tone="success" />
            </div>
            <div className="text-xs text-text-secondary flex items-center gap-2 mt-0.5">
              <Home className="w-3.5 h-3.5" /> Wing A · 4th Floor · 1,150 Sq.Ft. (3 BHK)
            </div>
          </div>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            showToast("Resident contact preferences updated (Demo).", "success");
          }}
          className="space-y-4 pt-4 text-sm"
        >
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Registered Mobile</label>
              <input type="text" value={phone} onChange={(e) => setPhone(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card" />
            </div>
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Email Address</label>
              <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card" />
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium text-on-surface-variant mb-1">Registered Vehicle</label>
            <input type="text" value={vehicle} onChange={(e) => setVehicle(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card font-mono text-xs" />
          </div>
          <button type="submit" className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium rounded bg-primary text-white hover:bg-on-primary-container">
            <User className="w-4 h-4" />
            Update Contact Details
          </button>
        </form>
      </Card>
      <div className="flex items-center gap-2 text-xs text-text-secondary">
        <CheckCircle2 className="w-4 h-4 text-secondary" />
        Ownership & Share Certificate updates require Managing Committee verification.
      </div>
    </div>
  );
}
