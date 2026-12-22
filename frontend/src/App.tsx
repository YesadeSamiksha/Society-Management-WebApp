import { useEffect, useState } from "react";
import { api } from "./api/client";

type Tab = "summary" | "flats" | "billing" | "payments" | "excel";

interface SummaryData {
  total_flats: number;
  total_bills: number;
  undistributed_bills: number;
  within_deadline_bills: number;
  approaching_deadline_bills: number;
  overdue_bills: number;
  outstanding_principal: string;
  accumulated_interest: string;
  total_amount_due: string;
  total_collected: string;
}

export default function App() {
  const [token, setToken] = useState<string | null>(
    localStorage.getItem("admin_token")
  );
  const [username, setUsername] = useState("admin");
  const [password, setPassword] = useState("");
  const [authError, setAuthError] = useState("");
  const [tab, setTab] = useState<Tab>("summary");
  const [summary, setSummary] = useState<SummaryData | null>(null);

  useEffect(() => {
    if (!token) return;
    api
      .get<SummaryData>("/summaries/overview")
      .then((res) => setSummary(res.data))
      .catch(() => {});
  }, [token, tab]);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setAuthError("");
    try {
      const form = new URLSearchParams();
      form.append("username", username);
      form.append("password", password);
      const res = await api.post("/auth/login", form);
      localStorage.setItem("admin_token", res.data.access_token);
      setToken(res.data.access_token);
    } catch {
      setAuthError("Invalid administrator credentials.");
    }
  };

  const handleLogout = () => {
    localStorage.removeItem("admin_token");
    setToken(null);
  };

  if (!token) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-100 p-4">
        <form
          onSubmit={handleLogin}
          className="w-full max-w-sm bg-white rounded-xl shadow p-6 space-y-4"
        >
          <h1 className="text-xl font-semibold text-slate-800">
            Society Billing Admin
          </h1>
          {authError && (
            <p className="text-sm text-red-600 bg-red-50 p-2 rounded">
              {authError}
            </p>
          )}
          <div>
            <label className="block text-sm font-medium mb-1">Username</label>
            <input
              className="w-full border rounded-lg px-3 py-2 text-sm"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              required
            />
          </div>
          <div>
            <label className="block text-sm font-medium mb-1">Password</label>
            <input
              type="password"
              className="w-full border rounded-lg px-3 py-2 text-sm"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </div>
          <button
            type="submit"
            className="w-full bg-slate-900 text-white py-2 rounded-lg text-sm font-medium hover:bg-slate-800"
          >
            Sign In
          </button>
        </form>
      </div>
    );
  }

  return (
    <div className="min-h-screen flex flex-col">
      <header className="bg-white border-b px-6 py-3 flex items-center justify-between">
        <h1 className="font-semibold text-lg text-slate-800">
          Society Maintenance & Billing
        </h1>
        <div className="flex items-center gap-4">
          <nav className="flex gap-2 text-sm">
            {(
              [
                ["summary", "Summaries"],
                ["flats", "Flats & Residents"],
                ["billing", "Bills & Distribution"],
                ["payments", "Payments (Manual Allocation)"],
                ["excel", "Excel Import / Export"],
              ] as [Tab, string][]
            ).map(([key, label]) => (
              <button
                key={key}
                onClick={() => setTab(key)}
                className={`px-3 py-1.5 rounded-lg ${
                  tab === key
                    ? "bg-slate-900 text-white"
                    : "text-slate-600 hover:bg-slate-100"
                }`}
              >
                {label}
              </button>
            ))}
          </nav>
          <button
            onClick={handleLogout}
            className="text-sm text-red-600 hover:underline"
          >
            Logout
          </button>
        </div>
      </header>

      <main className="p-6 max-w-6xl w-full mx-auto space-y-6">
        {tab === "summary" && (
          <section className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <StatCard label="Total Flats" value={summary?.total_flats ?? 0} />
            <StatCard label="Undistributed Bills" value={summary?.undistributed_bills ?? 0} />
            <StatCard label="Within Deadline" value={summary?.within_deadline_bills ?? 0} />
            <StatCard label="Approaching Deadline" value={summary?.approaching_deadline_bills ?? 0} />
            <StatCard label="Overdue Bills" value={summary?.overdue_bills ?? 0} />
            <StatCard label="Outstanding Principal" value={`₹ ${summary?.outstanding_principal ?? "0.00"}`} />
            <StatCard label="Accumulated Interest" value={`₹ ${summary?.accumulated_interest ?? "0.00"}`} />
            <StatCard label="Total Amount Due" value={`₹ ${summary?.total_amount_due ?? "0.00"}`} />
          </section>
        )}

        {tab === "flats" && (
          <div className="bg-white rounded-xl border p-6 text-sm text-slate-600">
            Flats & Residents management connected to <code>/api/v1/flats</code> and <code>/api/v1/residents</code>.
          </div>
        )}
        {tab === "billing" && (
          <div className="bg-white rounded-xl border p-6 text-sm text-slate-600">
            Bill generation, physical distribution dates (30-day deadline), and daily simple interest accrual connected to <code>/api/v1/billing/*</code>.
          </div>
        )}
        {tab === "payments" && (
          <div className="bg-white rounded-xl border p-6 text-sm text-slate-600">
            Manual Payment Allocation (<code>allocation_mode = MANUAL</code>) with manual effective payment date connected to <code>/api/v1/payments</code>.
          </div>
        )}
        {tab === "excel" && (
          <div className="bg-white rounded-xl border p-6 text-sm text-slate-600">
            Read-only Excel inspection & recalculated Excel export connected to <code>/api/v1/excel/*</code>.
          </div>
        )}
      </main>
    </div>
  );
}

function StatCard({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="bg-white rounded-xl border p-4">
      <div className="text-xs text-slate-500">{label}</div>
      <div className="text-xl font-semibold text-slate-900 mt-1">{value}</div>
    </div>
  );
}
