import { useEffect, useState } from "react";
import { BrowserRouter, Link, Route, Routes, useLocation } from "react-router-dom";
import {
  BarChart3,
  Building2,
  ClipboardCheck,
  FileText,
  FlaskConical,
  KeyRound,
  LogOut,
  Map as MapIcon,
  Menu,
  Shield,
  Upload,
  X,
} from "lucide-react";
import { apiFetch, getAuthMeta, getToken, setAuth } from "./api";
import { AdminPage } from "./pages/AdminPage";
import { AnalyticsPage } from "./pages/AnalyticsPage";
import { DailyBriefingPage } from "./pages/DailyBriefingPage";
import { DataImportPage } from "./pages/DataImportPage";
import { DepartmentViewPage } from "./pages/DepartmentViewPage";
import { EvaluationPage } from "./pages/EvaluationPage";
import { IncidentDetailPage } from "./pages/IncidentDetailPage";
import { LiveOperationsPage } from "./pages/LiveOperationsPage";
import { ReviewQueuePage } from "./pages/ReviewQueuePage";
import { SignInOverviewPage } from "./pages/SignInOverviewPage";

const NAV = [
  { to: "/live-ops", label: "Live Ops", icon: MapIcon },
  { to: "/reviews", label: "Review Queue", icon: ClipboardCheck },
  { to: "/departments", label: "Departments", icon: Building2 },
  { to: "/briefings", label: "Daily Briefings", icon: FileText },
  { to: "/analytics", label: "Analytics", icon: BarChart3 },
  { to: "/evaluation", label: "Eval & Traces", icon: FlaskConical },
  { to: "/admin", label: "Admin", icon: Shield },
  { to: "/import", label: "Import Data", icon: Upload },
];

const DEMO_ACCOUNTS = [
  {
    role: "Admin",
    email: "admin@cityops.local",
    password: "admin-dev-password",
    style: "bg-light-primary-container text-light-on-primary-container border-light-primary/25",
  },
  {
    role: "Operator",
    email: "operator@cityops.local",
    password: "operator-dev-password",
    style: "bg-success-bg text-success border-emerald-200",
  },
  {
    role: "Officer",
    email: "officer@cityops.local",
    password: "officer-dev-password",
    style: "bg-warning-bg text-warning border-amber-200",
  },
  {
    role: "Viewer",
    email: "viewer@cityops.local",
    password: "viewer-dev-password",
    style: "bg-p4-bg text-p4-text border-p4-border",
  },
];

function BrandMark() {
  return (
    <svg className="w-7 h-7 shrink-0" viewBox="0 0 28 28" fill="none" aria-hidden="true">
      <circle cx="14" cy="14" r="10" stroke="#6D28D9" strokeWidth="4.5" />
      <circle cx="14" cy="14" r="3.5" fill="#0F172A" />
    </svg>
  );
}

function LoginModal({ onClose, onSuccess }: { onClose: () => void; onSuccess: () => void }) {
  const [email, setEmail] = useState("admin@cityops.local");
  const [password, setPassword] = useState("admin-dev-password");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const res = await apiFetch<{ access_token: string; role: string; email: string }>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      setAuth(res.access_token, res.role, res.email);
      onSuccess();
      onClose();
    } catch (err) {
      setError(String(err));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[2000] flex items-center justify-center bg-light-secondary/40 p-4">
      <div className="bg-light-surface border border-light-outline-variant rounded-2xl shadow-floating w-full max-w-md overflow-hidden">
        <div className="h-1 w-full bg-gradient-to-r from-brand-peach via-brand-sky to-light-primary" />
        <div className="p-6 space-y-5">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <div className="p-2 rounded-xl bg-light-primary-container text-light-primary">
                <KeyRound className="w-4 h-4" />
              </div>
              <div>
                <h3 className="font-headline font-semibold text-base text-light-on-surface">
                  Sign in to CityOps AI
                </h3>
                <p className="text-[11px] text-light-on-surface-variant">
                  JWT role-based access for reviews, import &amp; admin
                </p>
              </div>
            </div>
            <button
              onClick={onClose}
              className="p-1.5 rounded-full hover:bg-light-surface-container text-light-on-surface-variant"
              aria-label="Close sign in dialog"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          <div className="space-y-1.5">
            <div className="text-[11px] font-semibold text-light-on-surface-variant">
              Quick-fill demo role
            </div>
            <div className="grid grid-cols-2 gap-2">
              {DEMO_ACCOUNTS.map((acc) => (
                <button
                  key={acc.email}
                  type="button"
                  onClick={() => {
                    setEmail(acc.email);
                    setPassword(acc.password);
                  }}
                  className={`text-left px-3 py-2 rounded-xl border text-xs transition duration-150 hover:opacity-90 ${acc.style}`}
                >
                  <div className="font-semibold">{acc.role}</div>
                  <div className="text-[10px] opacity-80 truncate font-mono">{acc.email}</div>
                </button>
              ))}
            </div>
          </div>

          <form onSubmit={submit} className="space-y-3">
            <div>
              <label className="block text-[11px] font-semibold text-light-on-surface-variant mb-1">
                Email
              </label>
              <input
                className="input-field w-full"
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-light-on-surface-variant mb-1">
                Password
              </label>
              <input
                className="input-field w-full"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
            </div>
            {error && (
              <div className="text-xs text-p1-text bg-p1-bg border border-p1-border rounded-lg px-3 py-2">
                {error}
              </div>
            )}
            <button type="submit" disabled={loading} className="btn-primary w-full py-2.5 text-xs">
              {loading ? "Signing in..." : "Sign in (JWT)"}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}

function AppShell() {
  const location = useLocation();
  const [showLogin, setShowLogin] = useState(false);
  const [navOpen, setNavOpen] = useState(false);
  const [auth, setAuthState] = useState(() => ({
    signedIn: Boolean(getToken()),
    ...getAuthMeta(),
  }));

  const refreshAuth = () => {
    setAuthState({
      signedIn: Boolean(getToken()),
      ...getAuthMeta(),
    });
  };

  useEffect(() => {
    const onExpired = () => {
      refreshAuth();
      setShowLogin(true);
    };
    window.addEventListener("cityops:auth-expired", onExpired);
    return () => window.removeEventListener("cityops:auth-expired", onExpired);
  }, []);

  const logout = () => {
    localStorage.removeItem("cityops_token");
    localStorage.removeItem("cityops_role");
    localStorage.removeItem("cityops_email");
    refreshAuth();
  };

  const activeNav = NAV.find((n) => location.pathname.startsWith(n.to));

  // Render full-screen editorial landing / sign-in overview on "/"
  if (location.pathname === "/") {
    return <SignInOverviewPage onAuthChange={refreshAuth} />;
  }

  return (
    <div className="min-h-screen flex flex-col lg:flex-row bg-light-background text-light-on-background">
      {/* Mobile Drawer Backdrop */}
      {navOpen && (
        <div
          className="fixed inset-0 bg-light-secondary/40 z-[1400] lg:hidden"
          onClick={() => setNavOpen(false)}
          aria-hidden="true"
        />
      )}

      {/* Persistent Left Sidebar Navigation */}
      <aside
        className={`fixed inset-y-0 left-0 z-[1500] w-64 bg-light-surface border-r border-light-outline-variant flex flex-col justify-between transform transition-transform duration-200 lg:translate-x-0 lg:sticky lg:top-0 lg:h-screen lg:shrink-0 ${
          navOpen ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="flex flex-col min-h-0">
          <div className="h-1 w-full bg-gradient-to-r from-brand-peach via-brand-sky to-light-primary shrink-0" />
          <div className="px-6 py-5 border-b border-light-outline-variant flex items-center justify-between">
            <Link to="/" onClick={() => setNavOpen(false)} className="flex items-center gap-2.5">
              <BrandMark />
              <div>
                <span className="font-headline font-semibold text-base text-light-on-surface block leading-none">
                  CityOps AI
                </span>
                <span className="text-[11px] font-medium text-light-on-surface-variant flex items-center gap-1 mt-1">
                  <span className="w-1.5 h-1.5 rounded-full bg-success" />
                  Civic Command Demo
                </span>
              </div>
            </Link>
            <button
              type="button"
              onClick={() => setNavOpen(false)}
              className="lg:hidden rounded-full p-1 text-light-on-surface-variant hover:bg-light-surface-container"
              aria-label="Close navigation"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          <nav aria-label="Primary navigation" className="p-4 flex flex-col gap-1 overflow-y-auto">
            {NAV.map((n) => {
              const Icon = n.icon;
              const active =
                n.to === "/" ? location.pathname === "/" : location.pathname.startsWith(n.to);
              return (
                <Link
                  key={n.to}
                  to={n.to}
                  onClick={() => setNavOpen(false)}
                  aria-current={active ? "page" : undefined}
                  className={`flex items-center gap-2.5 px-4 py-2.5 rounded-full text-[13px] font-semibold transition-colors duration-150 ${
                    active
                      ? "bg-light-secondary text-light-on-secondary"
                      : "text-light-on-surface-variant hover:bg-light-surface-container hover:text-light-on-surface"
                  }`}
                >
                  <Icon className="w-4 h-4 shrink-0" />
                  <span>{n.label}</span>
                </Link>
              );
            })}
          </nav>
        </div>

        {/* Bottom Auth / Session Panel */}
        <div className="p-4 border-t border-light-outline-variant bg-light-surface-container-low space-y-2.5">
          {auth.signedIn ? (
            <>
              <div className="flex items-center gap-2.5 px-2">
                <div className="w-8 h-8 rounded-full bg-light-primary-container text-light-primary flex items-center justify-center font-headline font-semibold text-xs shrink-0">
                  {auth.role.slice(0, 2).toUpperCase()}
                </div>
                <div className="min-w-0">
                  <div className="text-xs font-semibold text-light-on-surface truncate">
                    {auth.role}
                  </div>
                  <div className="text-[11px] font-mono text-light-on-surface-variant truncate">
                    {auth.email}
                  </div>
                </div>
              </div>
              <button onClick={logout} className="btn-ghost w-full justify-center">
                <LogOut className="w-3.5 h-3.5" />
                Sign out
              </button>
            </>
          ) : (
            <button onClick={() => setShowLogin(true)} className="btn-primary w-full justify-center">
              <KeyRound className="w-3.5 h-3.5" />
              Sign in (JWT)
            </button>
          )}
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Sticky Mobile / Compact Top Bar */}
        <header className="lg:hidden sticky top-0 z-[1300] h-14 bg-light-surface border-b border-light-outline-variant px-4 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={() => setNavOpen(true)}
              className="p-2 rounded-full hover:bg-light-surface-container text-light-on-surface"
              aria-label="Open navigation"
            >
              <Menu className="w-4 h-4" />
            </button>
            <BrandMark />
            <span className="font-headline font-semibold text-sm text-light-on-surface">
              {activeNav?.label || "CityOps AI"}
            </span>
          </div>
          {!auth.signedIn ? (
            <button onClick={() => setShowLogin(true)} className="btn-primary px-3 py-1.5 text-[11px]">
              Sign in
            </button>
          ) : (
            <span className="px-2.5 py-1 rounded-full bg-success-bg text-success text-[11px] font-semibold border border-emerald-200">
              {auth.role}
            </span>
          )}
        </header>

        <main className="flex-1 p-4 md:p-6 max-w-[1440px] w-full mx-auto">
          <Routes>
            <Route path="/live-ops" element={<LiveOperationsPage />} />
            <Route path="/reviews" element={<ReviewQueuePage onAuthChange={refreshAuth} />} />
            <Route path="/incidents/:id" element={<IncidentDetailPage />} />
            <Route path="/departments" element={<DepartmentViewPage />} />
            <Route path="/briefings" element={<DailyBriefingPage />} />
            <Route path="/analytics" element={<AnalyticsPage />} />
            <Route path="/evaluation" element={<EvaluationPage />} />
            <Route path="/admin" element={<AdminPage onAuthChange={refreshAuth} />} />
            <Route path="/import" element={<DataImportPage />} />
          </Routes>
        </main>
      </div>

      {showLogin && <LoginModal onClose={() => setShowLogin(false)} onSuccess={refreshAuth} />}
    </div>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AppShell />
    </BrowserRouter>
  );
}
