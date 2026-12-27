import { useState } from "react";
import { Bell, Calendar, Download, FileText, Megaphone, Pin, Plus, Send } from "lucide-react";
import { Card, DataTable, Modal, PageHeader, StatusBadge } from "../../components/common/UiPrimitives";
import { useToast } from "../../components/common/ToastContext";
import { useAppState } from "../../context/AppStateContext";
import type { MeetingItem, NoticeItem } from "../../data/mock/operationsData";
import { formatDateIN } from "../../utils/format";

export function NoticeBoardPage() {
  const { notices, setNotices, addAuditLog } = useAppState();
  const { showToast } = useToast();
  const [openNew, setOpenNew] = useState(false);
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState<NoticeItem["category"]>("General");
  const [summary, setSummary] = useState("");
  const [pinned, setPinned] = useState(false);

  const handlePublish = (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim() || !summary.trim()) return;
    const item: NoticeItem = {
      id: `not-${Date.now()}`,
      title: title.trim(),
      category,
      publishedAt: "2026-12-27",
      publishedBy: "Managing Committee",
      pinned,
      summary: summary.trim(),
    };
    setNotices((prev) => [item, ...prev]);
    addAuditLog("Published Notice", "Communication", title.trim());
    showToast("Notice published to resident board.", "success");
    setTitle("");
    setSummary("");
    setOpenNew(false);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Society Notice Board"
        subtitle="Official circulars, maintenance schedules, and AGM notices."
        actions={
          <button
            type="button"
            onClick={() => setOpenNew(true)}
            className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium rounded bg-primary text-white hover:bg-on-primary-container"
          >
            <Plus className="w-4 h-4" />
            Publish Notice
          </button>
        }
      />

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {notices.map((n) => (
          <Card key={n.id}>
            <div className="flex items-start justify-between gap-2">
              <div className="flex items-center gap-2">
                <StatusBadge label={n.category} tone={n.category === "Emergency" ? "danger" : n.category === "AGM" ? "primary" : "secondary"} />
                {n.pinned && (
                  <span className="inline-flex items-center gap-1 text-xs font-medium text-primary">
                    <Pin className="w-3.5 h-3.5" /> Pinned
                  </span>
                )}
              </div>
              <span className="text-xs text-text-secondary">{formatDateIN(n.publishedAt)}</span>
            </div>
            <h3 className="text-base font-semibold text-on-surface mt-3">{n.title}</h3>
            <p className="text-sm text-on-surface-variant mt-1.5">{n.summary}</p>
            <div className="text-xs text-text-secondary mt-3 pt-2 border-t border-outline">
              Published by {n.publishedBy}
            </div>
          </Card>
        ))}
      </div>

      <Modal open={openNew} onClose={() => setOpenNew(false)} title="Publish New Notice" maxWidth="max-w-md">
        <form onSubmit={handlePublish} className="space-y-4 text-sm">
          <div>
            <label className="block text-xs font-medium text-on-surface-variant mb-1">Notice Title</label>
            <input type="text" value={title} onChange={(e) => setTitle(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card" required />
          </div>
          <div>
            <label className="block text-xs font-medium text-on-surface-variant mb-1">Category</label>
            <select value={category} onChange={(e) => setCategory(e.target.value as NoticeItem["category"])} className="w-full px-3 py-2 rounded border border-outline bg-surface-card">
              <option value="General">General</option>
              <option value="Maintenance">Maintenance</option>
              <option value="AGM">AGM</option>
              <option value="Emergency">Emergency</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-on-surface-variant mb-1">Circular Summary</label>
            <textarea value={summary} onChange={(e) => setSummary(e.target.value)} rows={4} className="w-full px-3 py-2 rounded border border-outline bg-surface-card" required />
          </div>
          <label className="inline-flex items-center gap-2 text-xs">
            <input type="checkbox" checked={pinned} onChange={(e) => setPinned(e.target.checked)} />
            Pin to top of Resident Dashboard
          </label>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setOpenNew(false)} className="px-3.5 py-2 text-xs rounded border border-outline-strong bg-surface-card">Cancel</button>
            <button type="submit" className="px-4 py-2 text-xs font-medium rounded bg-primary text-white">Publish</button>
          </div>
        </form>
      </Modal>
    </div>
  );
}

export function AnnouncementsPage() {
  const { showToast } = useToast();
  const [audience, setAudience] = useState("All Residents");
  const [channel, setChannel] = useState("WhatsApp + App Push");
  const [message, setMessage] = useState("");

  const handleSend = (e: React.FormEvent) => {
    e.preventDefault();
    if (!message.trim()) return;
    showToast(`Announcement queued for ${audience} via ${channel} (Demo).`, "success");
    setMessage("");
  };

  return (
    <div className="space-y-6 max-w-2xl">
      <PageHeader title="Broadcast Announcements" subtitle="Send instant society alerts across wings or resident groups (Demo)." />
      <Card>
        <form onSubmit={handleSend} className="space-y-4 text-sm">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Target Audience</label>
              <select value={audience} onChange={(e) => setAudience(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card">
                <option>All Residents</option>
                <option>Owners Only</option>
                <option>Wing A</option>
                <option>Wing B</option>
                <option>Managing Committee</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Delivery Channel</label>
              <select value={channel} onChange={(e) => setChannel(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card">
                <option>WhatsApp + App Push</option>
                <option>Email + App Push</option>
                <option>SMS Alert</option>
              </select>
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium text-on-surface-variant mb-1">Announcement Message</label>
            <textarea
              value={message}
              onChange={(e) => setMessage(e.target.value)}
              rows={4}
              placeholder="Write announcement text..."
              className="w-full px-3 py-2 rounded border border-outline bg-surface-card"
              required
            />
          </div>
          <button type="submit" className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium rounded bg-primary text-white hover:bg-on-primary-container">
            <Send className="w-4 h-4" />
            Send Broadcast
          </button>
        </form>
      </Card>
    </div>
  );
}

export function MeetingsAgmPage() {
  const { meetings, setMeetings, addAuditLog } = useAppState();
  const { showToast } = useToast();
  const [openAdd, setOpenAdd] = useState(false);
  const [title, setTitle] = useState("");
  const [type, setType] = useState<MeetingItem["type"]>("Managing Committee");
  const [date, setDate] = useState("2027-01-10");
  const [venue, setVenue] = useState("Clubhouse Seminar Hall");

  const handleAdd = (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    setMeetings((prev) => [
      { id: `mtg-${Date.now()}`, title: title.trim(), type, date, venue, quorumRequired: 10, status: "Scheduled" },
      ...prev,
    ]);
    addAuditLog("Scheduled Meeting", "Communication", `${type}: ${title.trim()}`);
    showToast("Meeting scheduled.", "success");
    setTitle("");
    setOpenAdd(false);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Meetings & AGM"
        subtitle="Annual General Meetings, SGM, and Managing Committee schedules."
        actions={
          <button
            type="button"
            onClick={() => setOpenAdd(true)}
            className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium rounded bg-primary text-white hover:bg-on-primary-container"
          >
            <Calendar className="w-4 h-4" />
            Schedule Meeting
          </button>
        }
      />

      <DataTable
        data={meetings}
        rowKey={(r) => r.id}
        columns={[
          { key: "title", header: "Meeting Title", render: (r) => <span className="font-medium">{r.title}</span> },
          { key: "type", header: "Type", render: (r) => <StatusBadge label={r.type} tone="primary" /> },
          { key: "date", header: "Date", render: (r) => <span className="text-xs">{formatDateIN(r.date)}</span> },
          { key: "venue", header: "Venue", render: (r) => r.venue },
          { key: "quorum", header: "Quorum", align: "right", render: (r) => <span className="tabular-nums">{r.quorumRequired}</span> },
          { key: "status", header: "Status", render: (r) => <StatusBadge label={r.status} tone={r.status === "Scheduled" ? "warning" : "success"} dot /> },
        ]}
      />

      <Modal open={openAdd} onClose={() => setOpenAdd(false)} title="Schedule Society Meeting" maxWidth="max-w-md">
        <form onSubmit={handleAdd} className="space-y-4 text-sm">
          <div>
            <label className="block text-xs font-medium text-on-surface-variant mb-1">Title</label>
            <input type="text" value={title} onChange={(e) => setTitle(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card" required />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Type</label>
              <select value={type} onChange={(e) => setType(e.target.value as MeetingItem["type"])} className="w-full px-3 py-2 rounded border border-outline bg-surface-card">
                <option value="AGM">AGM</option>
                <option value="SGM">SGM</option>
                <option value="Managing Committee">Managing Committee</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-on-surface-variant mb-1">Date</label>
              <input type="date" value={date} onChange={(e) => setDate(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card" required />
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium text-on-surface-variant mb-1">Venue</label>
            <input type="text" value={venue} onChange={(e) => setVenue(e.target.value)} className="w-full px-3 py-2 rounded border border-outline bg-surface-card" required />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setOpenAdd(false)} className="px-3.5 py-2 text-xs rounded border border-outline-strong bg-surface-card">Cancel</button>
            <button type="submit" className="px-4 py-2 text-xs font-medium rounded bg-primary text-white">Schedule</button>
          </div>
        </form>
      </Modal>
    </div>
  );
}

export function DocumentManagementPage() {
  const { documents } = useAppState();
  const { showToast } = useToast();

  return (
    <div className="space-y-6">
      <PageHeader
        title="Document Repository"
        subtitle="Society bye-laws, AGM minutes, statutory audit reports, and resident NOC forms."
      />
      <DataTable
        data={documents}
        rowKey={(r) => r.id}
        searchPlaceholder="Search document name or category..."
        searchFilter={(r, q) =>
          r.name.toLowerCase().includes(q) || r.category.toLowerCase().includes(q)
        }
        columns={[
          { key: "name", header: "Document", render: (r) => <div className="inline-flex items-center gap-2 font-medium"><FileText className="w-4 h-4 text-primary" />{r.name}</div> },
          { key: "cat", header: "Category", render: (r) => <StatusBadge label={r.category} tone="neutral" /> },
          { key: "date", header: "Uploaded", render: (r) => <span className="text-xs">{formatDateIN(r.uploadedAt)}</span> },
          { key: "size", header: "Size", render: (r) => <span className="text-xs tabular-nums">{r.size}</span> },
          { key: "vis", header: "Access", render: (r) => <StatusBadge label={r.visibility} tone={r.visibility === "All Residents" ? "success" : "warning"} /> },
          {
            key: "action",
            header: "Action",
            align: "right",
            render: (r) => (
              <button
                type="button"
                onClick={() => showToast(`Downloaded ${r.name} (Demo).`, "info")}
                className="inline-flex items-center gap-1 px-2.5 py-1 text-xs rounded border border-outline bg-surface-card hover:bg-surface-subtle"
              >
                <Download className="w-3.5 h-3.5" />
                Download
              </button>
            ),
          },
        ]}
      />
    </div>
  );
}

export function NotificationsPage() {
  const { showToast } = useToast();
  const [items, setItems] = useState([
    { id: "n1", title: "3 historical payment receipts queued for manual reconciliation", time: "10 mins ago", read: false },
    { id: "n2", title: "Monthly maintenance bill cycle Dec 2026 published for 96 units", time: "2 hours ago", read: false },
    { id: "n3", title: "Water pump AMC inspection due in 5 days", time: "Yesterday", read: true },
  ]);

  return (
    <div className="space-y-6 max-w-3xl">
      <PageHeader
        title="Notifications Center"
        subtitle="System alerts, billing reminders, and workflow notifications."
        actions={
          <button
            type="button"
            onClick={() => {
              setItems((prev) => prev.map((i) => ({ ...i, read: true })));
              showToast("All notifications marked read.", "info");
            }}
            className="px-3.5 py-2 text-xs font-medium rounded border border-outline-strong bg-surface-card hover:bg-surface-subtle"
          >
            Mark All Read
          </button>
        }
      />
      <Card>
        <div className="divide-y divide-outline">
          {items.map((item) => (
            <div key={item.id} className="py-3 flex items-start justify-between gap-3">
              <div className="flex items-start gap-3">
                <div className="w-8 h-8 rounded-full bg-primary-container text-primary flex items-center justify-center shrink-0">
                  {item.read ? <Bell className="w-4 h-4" /> : <Megaphone className="w-4 h-4" />}
                </div>
                <div>
                  <div className={`text-sm ${item.read ? "text-on-surface-variant" : "font-semibold text-on-surface"}`}>
                    {item.title}
                  </div>
                  <div className="text-xs text-text-secondary mt-0.5">{item.time}</div>
                </div>
              </div>
              {!item.read && <StatusBadge label="Unread" tone="primary" dot />}
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}
