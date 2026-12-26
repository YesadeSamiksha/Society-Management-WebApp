import { useEffect, useState } from "react";
import {
  api,
  attachUnauthorizedHandler,
  setCsrfToken,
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
    setCheckingAuth(true);
    try {
      const res = await api.get<AdminUser>("/auth/me");
      if (res.data.csrf_token) {
        setCsrfToken(res.data.csrf_token);
      }
      setAdminUser(res.data);
      setSessionMessage("");
    } catch {
      setCsrfToken(null);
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

  const handleLogout = async () => {
    try {
      await api.post("/auth/logout");
    } catch {
      // Clear local session state even if server call fails
    } finally {
      setCsrfToken(null);
      setAdminUser(null);
      setSessionMessage("");
      setSection("dashboard");
    }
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
