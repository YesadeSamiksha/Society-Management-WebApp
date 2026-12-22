import { useEffect, useState } from "react";
import {
  api,
  attachUnauthorizedHandler,
  clearStoredToken,
  getStoredToken,
} from "./api/client";
import { BillsManagement } from "./components/BillsManagement";
import { Dashboard } from "./components/Dashboard";
import { ExcelManagement } from "./components/ExcelManagement";
import { Layout } from "./components/Layout";
import { LoginScreen } from "./components/LoginScreen";
import { OutstandingDues } from "./components/OutstandingDues";
import { PaymentsManagement } from "./components/PaymentsManagement";
import { ResidentsFlats } from "./components/ResidentsFlats";
import type { AdminUser, NavSection } from "./types/api";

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
      ) : section === "bills" ? (
        <BillsManagement />
      ) : section === "payments" ? (
        <PaymentsManagement />
      ) : section === "outstanding_dues" ? (
        <OutstandingDues />
      ) : (
        <ExcelManagement />
      )}
    </Layout>
  );
}
