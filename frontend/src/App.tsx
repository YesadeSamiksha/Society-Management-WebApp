import { useEffect, useState } from "react";
import {
  api,
  attachUnauthorizedHandler,
  clearStoredToken,
  getStoredToken,
} from "./api/client";
import { Dashboard } from "./components/Dashboard";
import { Layout } from "./components/Layout";
import { LoginScreen } from "./components/LoginScreen";
import { ResidentsFlats } from "./components/ResidentsFlats";
import type { AdminUser, NavSection } from "./types/api";

const COMING_SOON_DESCRIPTIONS: Record<Exclude<NavSection, "dashboard" | "residents_flats">, string> = {
  bills: "Bill generation, distribution date recording, and Word/PDF downloads will be implemented in the next phase.",
  payments: "Manual payment allocation recording and receipt downloads will be implemented in the next phase.",
  outstanding_dues: "Flat-wise outstanding dues and interest ledger views will be implemented in the next phase.",
  excel: "Workbook inspection, staged import, and XLSM/XLSX/CSV export will be implemented in the next phase.",
};

export default function App() {
  const [adminUser, setAdminUser] = useState<AdminUser | null>(null);
  const [checkingAuth, setCheckingAuth] = useState(true);
  const [sessionMessage, setSessionMessage] = useState("");
  const [section, setSection] = useState<NavSection>("dashboard");

  const verifySession = async () => {
    const token = getStoredToken();
    if (!token) {
      setAdminUser(null);
      setCheckingAuth(false);
      return;
    }
    setCheckingAuth(true);
    try {
      const res = await api.get<AdminUser>("/auth/me");
      setAdminUser(res.data);
      setSessionMessage("");
    } catch {
      clearStoredToken();
      setAdminUser(null);
    } finally {
      setCheckingAuth(false);
    }
  };

  useEffect(() => {
    verifySession();
    const detach = attachUnauthorizedHandler(() => {
      setAdminUser(null);
      setSessionMessage("Your session has expired. Please sign in again.");
    });
    return detach;
  }, []);

  const handleLogout = () => {
    clearStoredToken();
    setAdminUser(null);
    setSessionMessage("");
    setSection("dashboard");
  };

  if (checkingAuth) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50 text-sm text-slate-500">
        Verifying administrator session...
      </div>
    );
  }

  if (!adminUser) {
    return (
      <LoginScreen
        onLoginSuccess={verifySession}
        sessionExpiredMessage={sessionMessage}
      />
    );
  }

  return (
    <Layout
      activeSection={section}
      onSelectSection={setSection}
      adminUsername={adminUser.username}
      onLogout={handleLogout}
    >
      {section === "dashboard" ? (
        <Dashboard />
      ) : section === "residents_flats" ? (
        <ResidentsFlats />
      ) : (
        <div className="bg-white rounded-xl border border-slate-200 p-6 space-y-2">
          <h3 className="text-base font-semibold text-slate-900">Coming Soon</h3>
          <p className="text-sm text-slate-600">{COMING_SOON_DESCRIPTIONS[section]}</p>
        </div>
      )}
    </Layout>
  );
}
