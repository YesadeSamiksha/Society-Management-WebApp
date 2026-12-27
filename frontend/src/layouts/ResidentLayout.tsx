import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  Building2,
  CalendarCheck,
  FileText,
  IndianRupee,
  LayoutDashboard,
  Megaphone,
  Menu,
  MessageSquareWarning,
  PanelLeftClose,
  PanelLeftOpen,
  Shield,
  UserCircle,
  X,
} from "lucide-react";
import { classNames } from "../utils/format";

const RESIDENT_NAV = [
  { to: "/resident", label: "Resident Dashboard", icon: LayoutDashboard, end: true },
  { to: "/resident/bills", label: "My Bills", icon: FileText },
  { to: "/resident/payments", label: "My Payments", icon: IndianRupee },
  { to: "/resident/complaints", label: "My Complaints", icon: MessageSquareWarning },
  { to: "/resident/facilities", label: "Facility Booking", icon: CalendarCheck },
  { to: "/resident/notices", label: "Notices & Documents", icon: Megaphone },
  { to: "/resident/profile", label: "My Profile", icon: UserCircle },
];

export function ResidentLayout() {
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const location = useLocation();
  const navigate = useNavigate();

  const currentItem =
    RESIDENT_NAV.find((item) => item.to === location.pathname) ??
    RESIDENT_NAV[0];

  useEffect(() => {
    document.title = `${currentItem.label} — SocietyDesk Resident Portal`;
  }, [currentItem.label]);

  return (
    <div className="min-h-screen flex bg-surface text-on-surface">
      {mobileOpen && (
        <div
          className="fixed inset-0 bg-primary/35 z-30 lg:hidden"
          onClick={() => setMobileOpen(false)}
        />
      )}

      <aside
        className={classNames(
          "fixed inset-y-0 left-0 z-40 bg-surface-card border-r border-outline flex flex-col transition-all duration-150 lg:static",
          collapsed ? "w-[68px]" : "w-64",
          mobileOpen ? "translate-x-0" : "-translate-x-full lg:translate-x-0"
        )}
      >
        <div className="h-16 px-4 border-b border-outline flex items-center justify-between gap-2 shrink-0">
          <NavLink to="/resident" className="flex items-center gap-2.5 min-w-0">
            <div className="w-8 h-8 rounded bg-primary text-on-primary flex items-center justify-center shrink-0">
              <Building2 className="w-4 h-4" />
            </div>
            {!collapsed && (
              <div className="min-w-0">
                <div className="text-base font-semibold text-primary leading-tight">SocietyDesk</div>
                <div className="text-[11px] font-semibold text-on-surface-variant">Resident Portal</div>
              </div>
            )}
          </NavLink>
          <button
            type="button"
            aria-label="Toggle resident sidebar"
            onClick={() => setCollapsed((c) => !c)}
            className="hidden lg:flex w-7 h-7 rounded border border-outline bg-surface-card text-on-surface-variant hover:bg-surface-subtle items-center justify-center shrink-0"
          >
            {collapsed ? <PanelLeftOpen className="w-4 h-4" /> : <PanelLeftClose className="w-4 h-4" />}
          </button>
          <button
            type="button"
            aria-label="Close resident navigation"
            onClick={() => setMobileOpen(false)}
            className="lg:hidden p-1 rounded text-on-surface-variant hover:bg-surface-subtle"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {!collapsed && (
          <div className="px-4 py-3 border-b border-outline bg-surface-subtle/50">
            <div className="text-xs font-medium text-on-surface-variant">Greenfield Residency</div>
            <div className="flex items-center justify-between mt-1">
              <span className="text-sm font-semibold text-primary">Flat A-402</span>
              <span className="px-2 py-0.5 rounded-full bg-secondary-container text-on-secondary-container text-[11px] font-semibold">
                Owner
              </span>
            </div>
          </div>
        )}

        <nav aria-label="Resident Navigation" className="flex-1 overflow-y-auto px-2 py-4 space-y-1">
          {!collapsed && (
            <div className="px-2.5 pb-1 text-[11px] font-semibold uppercase tracking-wider text-on-surface-variant">
              My Home
            </div>
          )}
          {RESIDENT_NAV.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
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
        </nav>

        <div className="p-3 border-t border-outline">
          <button
            type="button"
            title="Switch to Admin ERP"
            onClick={() => navigate("/")}
            className="w-full px-3 py-2 rounded border border-outline-strong bg-surface text-xs font-medium text-primary hover:bg-primary-container transition-colors flex items-center justify-center gap-2"
          >
            <Shield className="w-3.5 h-3.5 shrink-0" />
            {!collapsed && <span>Switch to Admin ERP</span>}
          </button>
        </div>
      </aside>

      <div className="flex-1 min-w-0 flex flex-col">
        <header className="h-16 bg-surface-card border-b border-outline px-4 lg:px-6 flex items-center justify-between gap-3 sticky top-0 z-20">
          <div className="flex items-center gap-3">
            <button
              type="button"
              aria-label="Open resident navigation"
              onClick={() => setMobileOpen(true)}
              className="lg:hidden p-1.5 rounded border border-outline text-on-surface-variant hover:bg-surface-subtle"
            >
              <Menu className="w-4 h-4" />
            </button>
            <span className="text-sm font-semibold text-on-surface">Resident Portal · Flat A-402</span>
          </div>

          <div className="flex items-center gap-3">
            <span className="hidden sm:inline text-xs text-on-surface-variant">Vikram Joshi</span>
            <div className="w-8 h-8 rounded-full bg-secondary text-white flex items-center justify-center text-xs font-semibold">
              VJ
            </div>
          </div>
        </header>

        <main className="flex-1 p-4 sm:p-6 max-w-[1440px] w-full mx-auto flex flex-col gap-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
