import { useNavigate } from "react-router-dom";
import {
  AlertCircle,
  ArrowUpRight,
  Building2,
  CalendarCheck,
  FilePlus2,
  FileText,
  Home,
  IndianRupee,
  Megaphone,
  MessageSquareWarning,
  Plus,
  Users,
  Wallet,
} from "lucide-react";
import { Card, PageHeader, StatCard, StatusBadge, SvgBarChart } from "../../components/common/UiPrimitives";
import { useAppState } from "../../context/AppStateContext";
import { MONTHLY_COLLECTION_CHART } from "../../data/mock/financeData";
import { formatDateIN, formatINR } from "../../utils/format";

export function AdminDashboardPage() {
  const navigate = useNavigate();
  const { bills, payments, complaints, notices, units, financialYear } = useAppState();

  const totalCollected = payments
    .filter((p) => p.status !== "Reversed")
    .reduce((acc, p) => acc + p.amount, 0);
  const totalOutstanding = bills.reduce((acc, b) => acc + b.balanceDue, 0);
  const openComplaints = complaints.filter((c) => c.status !== "Resolved").length;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Good afternoon, Admin"
        subtitle={`Greenfield Residency CHS · FY ${financialYear} · Demo Mode`}
        actions={
          <>
            <button
              type="button"
              onClick={() => navigate("/payments/record")}
              className="inline-flex items-center gap-2 px-4 py-2 rounded border border-outline-strong bg-surface-card text-sm font-medium text-on-surface hover:bg-surface-subtle"
            >
              <IndianRupee className="w-4 h-4" />
              Record Payment
            </button>
            <button
              type="button"
              onClick={() => navigate("/billing/generate")}
              className="inline-flex items-center gap-2 px-4 py-2 rounded bg-primary text-on-primary text-sm font-medium hover:bg-on-primary-container"
            >
              <Plus className="w-4 h-4" />
              Generate Bills
            </button>
          </>
        }
      />

      {/* Quick Actions Strip */}
      <section aria-label="Quick Actions" className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
        {[
          { label: "Generate Bills", to: "/billing/generate", icon: FilePlus2 },
          { label: "Record Payment", to: "/payments/record", icon: IndianRupee },
          { label: "Add Member", to: "/society/members", icon: Users },
          { label: "Post Notice", to: "/communication/notices", icon: Megaphone },
          { label: "Log Complaint", to: "/operations/complaints/list", icon: MessageSquareWarning },
          { label: "Book Facility", to: "/operations/facilities", icon: CalendarCheck },
        ].map((qa) => {
          const Icon = qa.icon;
          return (
            <button
              key={qa.to}
              type="button"
              onClick={() => navigate(qa.to)}
              className="bg-surface-card border border-outline rounded-md p-3.5 hover:border-primary hover:bg-surface-subtle/60 transition-colors flex items-center gap-2.5 text-left"
            >
              <div className="w-8 h-8 rounded bg-primary-container text-primary flex items-center justify-center shrink-0">
                <Icon className="w-4 h-4" />
              </div>
              <span className="text-xs font-semibold text-on-surface">{qa.label}</span>
            </button>
          );
        })}
      </section>

      {/* KPI Row */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          label="Total Units Occupied"
          value={`${units.filter((u) => u.occupancy !== "Vacant").length} / 96`}
          subtext="4 Wings · 95.8% occupancy"
          icon={<Home className="w-4 h-4" />}
          onClick={() => navigate("/society/units")}
        />
        <StatCard
          label="Collections (Sample + YTD)"
          value={formatINR(419500 + totalCollected)}
          subtext="+8.4% vs last month"
          tone="secondary"
          icon={<Wallet className="w-4 h-4" />}
          onClick={() => navigate("/payments/dashboard")}
        />
        <StatCard
          label="Total Outstanding Dues"
          value={formatINR(totalOutstanding)}
          subtext={`${bills.filter((b) => b.balanceDue > 0).length} bills pending`}
          tone="warning"
          icon={<AlertCircle className="w-4 h-4" />}
          onClick={() => navigate("/finance/dues")}
        />
        <StatCard
          label="Open Complaints"
          value={String(openComplaints)}
          subtext="1 high priority ticket"
          tone="danger"
          icon={<MessageSquareWarning className="w-4 h-4" />}
          onClick={() => navigate("/operations/complaints")}
        />
      </div>

      {/* Main Analytics + Pending Actions */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <Card
          title="Monthly Collection vs Expense"
          subtitle="Last 6 months (INR)"
          className="lg:col-span-2"
          headerAction={
            <div className="flex items-center gap-4 text-xs text-on-surface-variant">
              <span className="inline-flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-sm bg-primary" /> Collection
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-sm bg-secondary" /> Expense
              </span>
            </div>
          }
        >
          <SvgBarChart data={MONTHLY_COLLECTION_CHART} />
        </Card>

        <Card
          title="Pending Committee Actions"
          subtitle="Items requiring review"
          headerAction={
            <button
              type="button"
              onClick={() => navigate("/finance/dues")}
              className="text-xs font-medium text-primary hover:underline inline-flex items-center gap-1"
            >
              Open Dues <ArrowUpRight className="w-3.5 h-3.5" />
            </button>
          }
        >
          <div className="space-y-3 text-sm">
            {[
              { title: "Verify Cheque #884120 (Flat B-304)", badge: "Payment", tone: "warning" as const, to: "/payments" },
              { title: "Review 2 Advance Credit balances", badge: "Credits", tone: "primary" as const, to: "/finance/advances" },
              { title: "Renew ShieldGuard Security AMC", badge: "Vendor", tone: "danger" as const, to: "/society/vendors" },
              { title: "Approve Guest Suite booking (D-204)", badge: "Facility", tone: "secondary" as const, to: "/operations/facilities" },
            ].map((item) => (
              <button
                key={item.title}
                type="button"
                onClick={() => navigate(item.to)}
                className="w-full p-3 rounded border border-outline hover:bg-surface-subtle/60 flex items-center justify-between gap-2 text-left transition-colors"
              >
                <span className="text-xs font-medium text-on-surface">{item.title}</span>
                <StatusBadge label={item.badge} tone={item.tone} />
              </button>
            ))}
          </div>
        </Card>
      </div>

      {/* Recent Payments + Notices */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card
          title="Recent Payments"
          headerAction={
            <button
              type="button"
              onClick={() => navigate("/payments")}
              className="text-xs font-medium text-primary hover:underline"
            >
              View all
            </button>
          }
        >
          <div className="divide-y divide-outline">
            {payments.slice(0, 4).map((p) => (
              <div key={p.id} className="py-2.5 flex items-center justify-between gap-3 text-sm">
                <div>
                  <div className="font-medium text-on-surface">
                    {p.flatNumber} · {p.memberName}
                  </div>
                  <div className="text-xs text-on-surface-variant font-mono">
                    {p.receiptNumber} · {p.mode} · {formatDateIN(p.date)}
                  </div>
                </div>
                <div className="text-right">
                  <div className="font-semibold tabular-nums text-on-surface">{formatINR(p.amount)}</div>
                  <StatusBadge
                    label={p.status}
                    tone={p.status === "Verified" ? "success" : p.status === "Reversed" ? "danger" : "warning"}
                  />
                </div>
              </div>
            ))}
          </div>
        </Card>

        <Card
          title="Society Notices & Circulars"
          headerAction={
            <button
              type="button"
              onClick={() => navigate("/communication/notices")}
              className="text-xs font-medium text-primary hover:underline"
            >
              Manage Notices
            </button>
          }
        >
          <div className="space-y-3">
            {notices.slice(0, 3).map((n) => (
              <div key={n.id} className="p-3 rounded border border-outline bg-surface/50">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-on-surface">{n.title}</span>
                  <StatusBadge label={n.category} tone={n.category === "Maintenance" ? "warning" : "primary"} />
                </div>
                <p className="text-xs text-on-surface-variant mt-1">{n.summary}</p>
              </div>
            ))}
          </div>
        </Card>
      </div>

      {/* Society Footer Summary */}
      <div className="bg-surface-card border border-outline rounded-md px-5 py-3 flex flex-wrap items-center justify-between gap-2 text-xs text-on-surface-variant">
        <span className="inline-flex items-center gap-1.5">
          <Building2 className="w-3.5 h-3.5 text-primary" />
          Greenfield Residency Co-operative Housing Society Ltd.
        </span>
        <span className="inline-flex items-center gap-1.5">
          <FileText className="w-3.5 h-3.5 text-secondary" />
          Frontend Demo Mode — Mock calculations only
        </span>
      </div>
    </div>
  );
}
