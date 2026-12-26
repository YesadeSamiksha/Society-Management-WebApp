import { useState } from "react";
import axios from "axios";
import { api, setCsrfToken } from "../api/client";

interface LoginScreenProps {
  onLoginSuccess: () => void;
  sessionExpiredMessage?: string;
}

export function LoginScreen({ onLoginSuccess, sessionExpiredMessage }: LoginScreenProps) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState(sessionExpiredMessage || "");
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setSubmitting(true);

    try {
      const form = new URLSearchParams();
      form.append("username", username.trim());
      form.append("password", password);
      const res = await api.post<{ csrf_token?: string }>("/auth/login", form);
      if (res.data.csrf_token) {
        setCsrfToken(res.data.csrf_token);
      }
      setPassword("");
      onLoginSuccess();
    } catch (err) {
      if (axios.isAxiosError(err)) {
        if (err.response?.status === 401) {
          setError("Invalid administrator username or password.");
        } else if (err.response?.status === 429) {
          const detail = err.response.data?.detail;
          setError(
            typeof detail === "string"
              ? detail
              : "Too many failed login attempts. Please try again later."
          );
        } else if (err.response) {
          setError("Server error while signing in. Please try again.");
        } else {
          setError("Unable to reach the billing server. Check your connection.");
        }
      } else {
        setError("An unexpected error occurred.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-100 px-4">
      <div className="w-full max-w-sm bg-white rounded-xl border border-slate-200 shadow-sm p-6">
        <div className="mb-6">
          <h1 className="text-xl font-semibold text-slate-900">
            Society Maintenance &amp; Billing
          </h1>
          <p className="text-sm text-slate-500 mt-1">
            Administrator Sign In
          </p>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4" noValidate={false}>
          {error && (
            <div
              role="alert"
              className="text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg px-3 py-2"
            >
              {error}
            </div>
          )}

          <div>
            <label htmlFor="admin-username" className="block text-sm font-medium text-slate-700 mb-1">
              Username
            </label>
            <input
              id="admin-username"
              type="text"
              autoComplete="username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              required
              disabled={submitting}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-slate-900"
            />
          </div>

          <div>
            <label htmlFor="admin-password" className="block text-sm font-medium text-slate-700 mb-1">
              Password
            </label>
            <input
              id="admin-password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              disabled={submitting}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-slate-900"
            />
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-lg bg-slate-900 text-white py-2.5 text-sm font-medium hover:bg-slate-800 disabled:opacity-50"
          >
            {submitting ? "Signing in..." : "Sign In"}
          </button>
        </form>
      </div>
    </div>
  );
}
