import { useEffect, useMemo, useRef, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  AlertCircle,
  ArrowLeftRight,
  Award,
  BarChart3,
  Bell,
  BookOpen,
  Boxes,
  Building,
  Building2,
  CalendarCheck,
  Car,
  CheckCheck,
  ChevronDown,
  ChevronRight,
  ClipboardCheck,
  Clock,
  FileBarChart,
  FileCheck2,
  FilePlus2,
  FileSpreadsheet,
  FileText,
  FolderOpen,
  GitFork,
  HelpCircle,
  History,
  Home,
  IndianRupee,
  Landmark,
  LayoutDashboard,
  Library,
  Megaphone,
  Menu,
  MessageSquareWarning,
  NotebookPen,
  PanelLeftClose,
  PanelLeftOpen,
  Percent,
  PieChart,
  Radio,
  Receipt,
  Search,
  Settings,
  Shield,
  ShieldCheck,
  Sliders,
  SlidersHorizontal,
  TrendingDown,
  TrendingUp,
  Truck,
  UserCheck,
  Users,
  UsersRound,
  Wallet,
  Wrench,
  X,
} from "lucide-react";
import { useAppState } from "../context/AppStateContext";
import { Modal } from "../components/common/UiPrimitives";
import { classNames } from "../utils/format";

interface NavItem {
  to: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  group: string;
}

const ADMIN_NAV_GROUPS: Array<{ title: string; items: NavItem[] }> = [
  {
    title: "Overview",
    items: [{ to: "/", label: "Dashboard", icon: LayoutDashboard, group: "Overview" }],
  },
  {
    title: "Society Management",
    items: [
      { to: "/society/profile", label: "Society Profile", icon: Landmark, group: "Society Management" },
      { to: "/society/wings", label: "Buildings & Wings", icon: Building, group: "Society Management" },
      { to: "/society/units", label: "Flats / Units", icon: Home, group: "Society Management" },
      { to: "/society/members", label: "Members & Residents", icon: Users, group: "Society Management" },
      { to: "/society/committee", label: "Committee Members", icon: Award, group: "Society Management" },
      { to: "/society/staff", label: "Staff & Employees", icon: UserCheck, group: "Society Management" },
      { to: "/society/vendors", label: "Vendors", icon: Truck, group: "Society Management" },
    ],
  },
  {
    title: "Maintenance Billing",
    items: [
      { to: "/billing", label: "Billing Dashboard", icon: Receipt, group: "Maintenance Billing" },
      { to: "/billing/config", label: "Maintenance Config", icon: SlidersHorizontal, group: "Maintenance Billing" },
      { to: "/billing/generate", label: "Bill Generation Wizard", icon: FilePlus2, group: "Maintenance Billing" },
      { to: "/billing/bills", label: "Bills & Invoices", icon: FileText, group: "Maintenance Billing" },
    ],
  },
  {
    title: "Payment Collection",
    items: [
      { to: "/payments/dashboard", label: "Payment Dashboard", icon: IndianRupee, group: "Payment Collection" },
      { to: "/payments", label: "Payments Listing", icon: CreditCardIconFallback, group: "Payment Collection" },
      { to: "/payments/record", label: "Record Payment", icon: FileCheck2, group: "Payment Collection" },
      { to: "/payments/receipts", label: "Receipts", icon: Receipt, group: "Payment Collection" },
    ],
  },
  {
    title: "Dues & Credits",
    items: [
      { to: "/finance/dues", label: "Outstanding Dues", icon: AlertCircle, group: "Dues & Credits" },
      { to: "/finance/interest", label: "Interest Management", icon: Percent, group: "Dues & Credits" },
      { to: "/finance/advances", label: "Advance Payments", icon: Wallet, group: "Dues & Credits" },
      { to: "/finance/ledger", label: "Member Ledger", icon: BookOpen, group: "Dues & Credits" },
    ],
  },
  {
    title: "Accounting",
    items: [
      { to: "/accounting", label: "Accounting Dashboard", icon: PieChart, group: "Accounting" },
      { to: "/accounting/coa", label: "Chart of Accounts", icon: GitFork, group: "Accounting" },
      { to: "/accounting/journal", label: "Journal Entries", icon: NotebookPen, group: "Accounting" },
      { to: "/accounting/income", label: "Income Management", icon: TrendingUp, group: "Accounting" },
      { to: "/accounting/expenses", label: "Expense Management", icon: TrendingDown, group: "Accounting" },
      { to: "/accounting/general-ledger", label: "General Ledger", icon: Library, group: "Accounting" },
      { to: "/accounting/cash-bank", label: "Cash & Bank", icon: ArrowLeftRight, group: "Accounting" },
      { to: "/accounting/bank-reconciliation", label: "Bank Reconciliation", icon: CheckCheck, group: "Accounting" },
      { to: "/accounting/budgets", label: "Budgets", icon: FileSpreadsheet, group: "Accounting" },
    ],
  },
  {
    title: "Financial Reports",
    items: [
      { to: "/reports", label: "Reports Dashboard", icon: BarChart3, group: "Financial Reports" },
      { to: "/reports/trial-balance", label: "Trial Balance", icon: FileBarChart, group: "Financial Reports" },
      { to: "/reports/balance-sheet", label: "Balance Sheet", icon: FileSpreadsheet, group: "Financial Reports" },
      { to: "/reports/income-expenditure", label: "Income & Expenditure", icon: TrendingUp, group: "Financial Reports" },
      { to: "/reports/receipts-payments", label: "Receipts & Payments", icon: ArrowLeftRight, group: "Financial Reports" },
      { to: "/reports/cash-book", label: "Cash Book", icon: BookOpen, group: "Financial Reports" },
      { to: "/reports/bank-book", label: "Bank Book", icon: Landmark, group: "Financial Reports" },
      { to: "/reports/collection", label: "Collection Reports", icon: IndianRupee, group: "Financial Reports" },
      { to: "/reports/expense", label: "Expense Reports", icon: TrendingDown, group: "Financial Reports" },
      { to: "/reports/outstanding", label: "Outstanding Reports", icon: AlertCircle, group: "Financial Reports" },
      { to: "/reports/member-ledger", label: "Member Ledger Reports", icon: Users, group: "Financial Reports" },
      { to: "/reports/audit", label: "Audit Reports", icon: ClipboardCheck, group: "Financial Reports" },
      { to: "/reports/custom", label: "Custom Reports", icon: Sliders, group: "Financial Reports" },
    ],
  },
  {
    title: "Operations",
    items: [
      { to: "/operations/complaints", label: "Complaints Dashboard", icon: MessageSquareWarning, group: "Operations" },
      { to: "/operations/complaints/list", label: "Complaints Listing", icon: MessageSquareWarning, group: "Operations" },
      { to: "/operations/visitors", label: "Visitor Management", icon: ShieldCheck, group: "Operations" },
      { to: "/operations/parking", label: "Parking Management", icon: Car, group: "Operations" },
      { to: "/operations/facilities", label: "Facility Booking", icon: CalendarCheck, group: "Operations" },
      { to: "/operations/assets", label: "Asset Management", icon: Wrench, group: "Operations" },
      { to: "/operations/inventory", label: "Inventory Management", icon: Boxes, group: "Operations" },
      { to: "/operations/attendance", label: "Staff Attendance", icon: Clock, group: "Operations" },
    ],
  },
  {
    title: "Communication",
    items: [
      { to: "/communication/notices", label: "Notice Board", icon: Megaphone, group: "Communication" },
      { to: "/communication/announcements", label: "Announcements", icon: Radio, group: "Communication" },
      { to: "/communication/meetings", label: "Meetings & AGM", icon: UsersRound, group: "Communication" },
      { to: "/communication/documents", label: "Document Management", icon: FolderOpen, group: "Communication" },
      { to: "/communication/notifications", label: "Notifications", icon: Bell, group: "Communication" },
    ],
  },
  {
    title: "Administration",
    items: [
      { to: "/admin/users", label: "User Management", icon: Users, group: "Administration" },
      { to: "/admin/roles", label: "Roles & Permissions", icon: Shield, group: "Administration" },
      { to: "/admin/settings", label: "Settings", icon: Settings, group: "Administration" },
      { to: "/admin/audit-logs", label: "Audit Logs", icon: History, group: "Administration" },
    ],
  },
];

function CreditCardIconFallback({ className }: { className?: string }) {
  return <IndianRupee className={className} />;
}

export function AdminLayout() {
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [notifOpen, setNotifOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const { financialYear, setFinancialYear, notices } = useAppState();
  const location = useLocation();
  const navigate = useNavigate();

  const allNavItems = useMemo(() => ADMIN_NAV_GROUPS.flatMap((g) => g.items), []);
  const headerActionsRef = useRef<HTMLDivElement>(null);

  const currentMeta = useMemo(() => {
    const exact = allNavItems.find((i) => i.to === location.pathname);
    if (exact) return { group: exact.group, label: exact.label };
    if (location.pathname.startsWith("/billing/bills/")) return { group: "Maintenance Billing", label: "Bill Details" };
    if (location.pathname.startsWith("/payments/")) return { group: "Payment Collection", label: "Payment Details" };
    if (location.pathname.startsWith("/operations/complaints/")) return { group: "Operations", label: "Complaint Details" };
    return { group: "Overview", label: "Dashboard" };
  }, [allNavItems, location.pathname]);

  const searchResults = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return [];
    return allNavItems.filter(
      (i) => i.label.toLowerCase().includes(q) || i.group.toLowerCase().includes(q)
    ).slice(0, 6);
  }, [allNavItems, searchQuery]);

  useEffect(() => {
    document.title = `${currentMeta.label} — SocietyDesk ERP`;
    window.scrollTo(0, 0);
  }, [currentMeta.label, location.pathname]);

  useEffect(() => {
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setNotifOpen(false);
        setProfileOpen(false);
      }
    };
    const handleClickOutside = (e: MouseEvent) => {
      if (headerActionsRef.current && !headerActionsRef.current.contains(e.target as Node)) {
        setNotifOpen(false);
        setProfileOpen(false);
      }
    };
    window.addEventListener("keydown", handleKey);
    document.addEventListener("mousedown", handleClickOutside);
    return () => {
      window.removeEventListener("keydown", handleKey);
      document.removeEventListener("mousedown", handleClickOutside);
    };
  }, []);

  return (
    <div className="min-h-screen flex bg-surface text-on-surface">
      {mobileOpen && (
        <div
          className="fixed inset-0 bg-primary/35 z-30 lg:hidden"
          onClick={() => setMobileOpen(false)}
        />
      )}

      {/* Left Sidebar */}
      <aside
        className={classNames(
          "fixed inset-y-0 left-0 z-40 bg-surface-card border-r border-outline flex flex-col transition-all duration-150 lg:static",
          collapsed ? "w-[68px]" : "w-64",
          mobileOpen ? "translate-x-0" : "-translate-x-full lg:translate-x-0"
        )}
      >
        <div className="h-16 px-4 border-b border-outline flex items-center justify-between gap-2 shrink-0">
          <NavLink to="/" className="flex items-center gap-2.5 min-w-0">
            <div className="w-8 h-8 rounded bg-primary text-on-primary flex items-center justify-center shrink-0">
              <Building2 className="w-4 h-4" />
            </div>
            {!collapsed && (
              <div className="min-w-0">
                <div className="text-base font-semibold text-primary leading-tight truncate">SocietyDesk</div>
                <div className="text-[11px] font-semibold text-on-surface-variant truncate">Society Management ERP</div>
              </div>
            )}
          </NavLink>
          <button
            type="button"
            aria-label="Toggle navigation sidebar"
            onClick={() => setCollapsed((c) => !c)}
            className="hidden lg:flex w-7 h-7 rounded border border-outline bg-surface-card text-on-surface-variant hover:bg-surface-subtle hover:text-on-surface items-center justify-center shrink-0"
          >
            {collapsed ? <PanelLeftOpen className="w-4 h-4" /> : <PanelLeftClose className="w-4 h-4" />}
          </button>
          <button
            type="button"
            aria-label="Close navigation"
            onClick={() => setMobileOpen(false)}
            className="lg:hidden p-1 rounded text-on-surface-variant hover:bg-surface-subtle"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <nav aria-label="Primary Navigation" className="flex-1 overflow-y-auto px-2 py-4 space-y-4">
          {ADMIN_NAV_GROUPS.map((group) => (
            <div key={group.title} className="space-y-1">
              {!collapsed && (
                <div className="px-2.5 text-[11px] font-semibold uppercase tracking-wider text-on-surface-variant">
                  {group.title}
                </div>
              )}
              {group.items.map((item) => {
                const Icon = item.icon;
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.to === "/" || item.to === "/billing" || item.to === "/payments" || item.to === "/accounting" || item.to === "/reports" || item.to === "/operations/complaints"}
                    onClick={() => setMobileOpen(false)}
                    title={collapsed ? item.label : undefined}
                    className={({ isActive }) =>
                      classNames(
                        "flex items-center gap-2.5 px-2.5 py-2 rounded text-[13px] transition-colors",
                        isActive
                          ? "bg-primary text-on-primary font-medium"
                          : "text-on-surface-variant hover:bg-surface-subtle hover:text-on-surface"
                      )
                    }
                  >
                    <Icon className="w-4 h-4 shrink-0" />
                    {!collapsed && <span className="truncate">{item.label}</span>}
                  </NavLink>
                );
              })}
            </div>
          ))}
        </nav>

        <div className="p-3 border-t border-outline">
          <button
            type="button"
            title="Switch to Resident Portal"
            onClick={() => navigate("/resident")}
            className="w-full px-3 py-2 rounded border border-outline-strong bg-surface text-xs font-medium text-primary hover:bg-primary-container transition-colors flex items-center justify-center gap-2"
          >
            <Home className="w-3.5 h-3.5 shrink-0" />
            {!collapsed && <span>Switch to Resident Portal</span>}
          </button>
        </div>
      </aside>

      {/* Main Content Shell */}
      <div className="flex-1 min-w-0 flex flex-col">
        <header className="h-16 bg-surface-card border-b border-outline px-4 lg:px-6 flex items-center justify-between gap-3 sticky top-0 z-20">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              aria-label="Open navigation"
              onClick={() => setMobileOpen(true)}
              className="lg:hidden p-1.5 rounded border border-outline text-on-surface-variant hover:bg-surface-subtle"
            >
              <Menu className="w-4 h-4" />
            </button>
            <nav aria-label="Breadcrumb" className="flex items-center gap-1.5 text-sm min-w-0">
              <span className="text-on-surface-variant hidden sm:inline truncate">{currentMeta.group}</span>
              <ChevronRight className="w-3.5 h-3.5 text-on-surface-variant hidden sm:inline shrink-0" />
              <span className="font-semibold text-on-surface truncate">{currentMeta.label}</span>
            </nav>
          </div>

          <div ref={headerActionsRef} className="flex items-center gap-2.5">
            {/* Global Search */}
            <div className="relative w-64 hidden md:block">
              <Search className="w-4 h-4 text-on-surface-variant absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                type="search"
                aria-label="Global search"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Jump to module or page..."
                className="w-full pl-9 pr-3 py-1.5 rounded border border-outline-strong bg-surface text-xs text-on-surface placeholder:text-on-surface-variant focus:bg-surface-card focus:border-primary focus:outline-none"
              />
              {searchResults.length > 0 && (
                <div className="absolute left-0 right-0 mt-1 bg-surface-card border border-outline rounded-md shadow-lg py-1 z-30">
                  {searchResults.map((res) => (
                    <button
                      key={res.to}
                      type="button"
                      onClick={() => {
                        navigate(res.to);
                        setSearchQuery("");
                      }}
                      className="w-full px-3 py-2 text-left text-xs hover:bg-surface-subtle flex items-center justify-between"
                    >
                      <span className="font-medium text-on-surface">{res.label}</span>
                      <span className="text-on-surface-variant">{res.group}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>

            {/* Financial Year Selector */}
            <select
              aria-label="Financial Year"
              value={financialYear}
              onChange={(e) => setFinancialYear(e.target.value)}
              className="px-2.5 py-1.5 rounded border border-outline-strong bg-surface-card text-xs font-medium text-on-surface focus:border-primary focus:outline-none"
            >
              <option value="2026-27">FY 2026–27</option>
              <option value="2025-26">FY 2025–26</option>
              <option value="2024-25">FY 2024–25</option>
            </select>

            {/* Notifications */}
            <div className="relative">
              <button
                type="button"
                aria-label="Notifications"
                onClick={() => {
                  setNotifOpen((o) => !o);
                  setProfileOpen(false);
                }}
                className="relative w-9 h-9 rounded border border-outline bg-surface-card text-on-surface-variant hover:bg-surface-subtle hover:text-on-surface flex items-center justify-center"
              >
                <Bell className="w-4 h-4" />
                <span className="absolute -top-1 -right-1 min-w-4 h-4 px-1 rounded-full bg-danger text-on-danger text-[10px] font-semibold flex items-center justify-center">
                  {notices.length}
                </span>
              </button>
              {notifOpen && (
                <div className="absolute right-0 mt-2 w-80 max-w-[calc(100vw-2rem)] bg-surface-card border border-outline rounded-md shadow-lg p-3 z-30 space-y-2">
                  <div className="flex items-center justify-between border-b border-outline pb-2">
                    <span className="text-xs font-semibold text-on-surface">Recent Alerts</span>
                    <button
                      type="button"
                      onClick={() => {
                        setNotifOpen(false);
                        navigate("/communication/notifications");
                      }}
                      className="text-xs text-secondary-dark hover:underline"
                    >
                      View all
                    </button>
                  </div>
                  {notices.slice(0, 3).map((n) => (
                    <div key={n.id} className="text-xs border-b border-outline/60 pb-2 last:border-0 last:pb-0">
                      <div className="font-medium text-on-surface">{n.title}</div>
                      <div className="text-on-surface-variant mt-0.5">{n.publishedAt}</div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Help */}
            <button
              type="button"
              aria-label="Help and Demo Info"
              onClick={() => setHelpOpen(true)}
              className="hidden sm:flex w-9 h-9 rounded border border-outline bg-surface-card text-on-surface-variant hover:bg-surface-subtle hover:text-on-surface items-center justify-center"
            >
              <HelpCircle className="w-4 h-4" />
            </button>

            {/* Profile Dropdown */}
            <div className="relative">
              <button
                type="button"
                onClick={() => {
                  setProfileOpen((o) => !o);
                  setNotifOpen(false);
                }}
                className="flex items-center gap-2 pl-2.5 pr-2 py-1.5 rounded border border-outline bg-surface-card hover:bg-surface-subtle"
              >
                <div className="w-7 h-7 rounded-full bg-primary text-on-primary flex items-center justify-center text-xs font-medium shrink-0">
                  AK
                </div>
                <div className="text-left hidden sm:block">
                  <div className="text-xs font-medium text-on-surface leading-tight">Arvind Kulkarni</div>
                  <div className="text-[11px] text-on-surface-variant leading-tight">Hon. Secretary</div>
                </div>
                <ChevronDown className="w-3.5 h-3.5 text-on-surface-variant" />
              </button>
              {profileOpen && (
                <div className="absolute right-0 mt-2 w-56 max-w-[calc(100vw-2rem)] bg-surface-card border border-outline rounded-md shadow-lg py-1 z-30 text-xs">
                  <div className="px-3 py-2 border-b border-outline">
                    <div className="font-semibold text-on-surface">Greenfield Residency CHS</div>
                    <div className="text-on-surface-variant">Frontend Demo Mode (Mock Data)</div>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      setProfileOpen(false);
                      navigate("/admin/settings");
                    }}
                    className="w-full px-3 py-2 text-left hover:bg-surface-subtle"
                  >
                    Society Settings
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setProfileOpen(false);
                      navigate("/resident");
                    }}
                    className="w-full px-3 py-2 text-left hover:bg-surface-subtle text-primary font-medium"
                  >
                    Switch to Resident Portal
                  </button>
                </div>
              )}
            </div>
          </div>
        </header>

        <main className="flex-1 p-4 sm:p-6 max-w-[1440px] w-full mx-auto flex flex-col gap-6">
          <Outlet />
        </main>
      </div>

      <Modal
        open={helpOpen}
        onClose={() => setHelpOpen(false)}
        title="SocietyDesk Frontend Demo"
        subtitle="Frontend-only interactive ERP preview"
      >
        <div className="text-sm text-on-surface-variant space-y-2">
          <p>
            This is the frontend-only SocietyDesk ERP workspace built from the Stitch designs using synthetic Indian
            housing society data (Greenfield Residency CHS Ltd.).
          </p>
          <p>
            All forms, tables, filters, bill generation, payment entry, and resident interactions run locally in React
            state for demonstration before backend integration.
          </p>
        </div>
      </Modal>
    </div>
  );
}
