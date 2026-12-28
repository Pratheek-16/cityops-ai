import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowRight, CheckCircle2, KeyRound, UserPlus } from "lucide-react";
import { apiFetch, setAuth } from "../api";

const SHOW_DEMO_HINT = import.meta.env.VITE_SHOW_DEMO_HINT === "true";

const SIGNUP_ROLES = ["Viewer", "Operator", "Department Officer", "Admin"] as const;
const DEPARTMENTS = [
  "water_sanitation",
  "roads_transport",
  "fire_emergency",
  "electrical_power",
  "solid_waste",
] as const;

export function SignInOverviewPage({ onAuthChange }: { onAuthChange?: () => void }) {
  const navigate = useNavigate();
  const [mode, setMode] = useState<"signin" | "signup">("signin");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<(typeof SIGNUP_ROLES)[number]>("Viewer");
  const [department, setDepartment] = useState<(typeof DEPARTMENTS)[number]>("water_sanitation");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [info, setInfo] = useState("");

  const handleSignIn = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setInfo("");
    setLoading(true);
    try {
      const res = await apiFetch<{ access_token: string; role: string; email: string }>(
        "/auth/login",
        {
          method: "POST",
          body: JSON.stringify({ email, password }),
        }
      );
      setAuth(res.access_token, res.role, res.email);
      onAuthChange?.();
      navigate("/live-ops");
    } catch (err) {
      setError(String(err));
    } finally {
      setLoading(false);
    }
  };

  const handleSignUp = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setInfo("");
    setLoading(true);
    try {
      const res = await apiFetch<{
        status: "active" | "pending_approval";
        access_token?: string;
        role: string;
        email: string;
        full_name: string;
        message?: string;
      }>("/auth/signup", {
        method: "POST",
        body: JSON.stringify({
          full_name: fullName,
          email,
          password,
          role,
          department: role === "Department Officer" ? department : undefined,
        }),
      });
      if (res.status === "active" && res.access_token) {
        setAuth(res.access_token, res.role, res.email);
        onAuthChange?.();
        navigate("/live-ops");
      } else {
        setInfo(
          res.message ||
            `Account requested for ${res.full_name} (${res.role}). Waiting for Admin approval.`
        );
        setPassword("");
      }
    } catch (err) {
      setError(String(err));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen lg:h-screen lg:overflow-hidden flex flex-col justify-between bg-light-surface text-light-on-surface">
      {/* Top Announcement Strip */}
      <div className="bg-light-secondary text-light-on-secondary px-4 py-1 flex flex-wrap items-center justify-center gap-2 text-center text-[11px] shrink-0">
        <span className="rounded-full bg-brand-peach text-light-on-surface px-2 py-0.5 font-semibold text-[10px] tracking-wide">
          DEMO
        </span>
        <p className="text-slate-200">
          Visakhapatnam demo geography • OpenStreetMap tiles • Sample sensors &amp; internal queues
        </p>
        <Link
          to="/live-ops"
          className="font-semibold underline hover:opacity-80 inline-flex items-center gap-1"
        >
          Enter Live Ops <ArrowRight className="w-3 h-3" />
        </Link>
      </div>

      {/* Editorial Top Navigation */}
      <header className="w-full max-w-[1280px] mx-auto px-4 lg:px-8 py-3 flex items-center justify-between gap-4 shrink-0">
        <Link to="/" className="flex items-center gap-2.5">
          <svg className="w-6 h-6 shrink-0" viewBox="0 0 28 28" fill="none" aria-hidden="true">
            <circle cx="14" cy="14" r="10" stroke="#6D28D9" strokeWidth="4.5" />
            <circle cx="14" cy="14" r="3.5" fill="#0F172A" />
          </svg>
          <span className="font-headline font-semibold text-lg text-light-on-surface">
            CityOps AI
          </span>
        </Link>

        <nav aria-label="Primary navigation" className="hidden md:flex items-center gap-6 text-[13px] font-medium">
          <Link to="/live-ops" className="text-light-on-surface-variant hover:text-light-on-surface transition">
            Live Ops
          </Link>
          <Link to="/reviews" className="text-light-on-surface-variant hover:text-light-on-surface transition">
            Review Queue
          </Link>
          <Link to="/departments" className="text-light-on-surface-variant hover:text-light-on-surface transition">
            Departments
          </Link>
          <Link to="/briefings" className="text-light-on-surface-variant hover:text-light-on-surface transition">
            Briefings
          </Link>
          <Link to="/analytics" className="text-light-on-surface-variant hover:text-light-on-surface transition">
            Analytics
          </Link>
        </nav>

        <div className="flex items-center gap-2">
          <Link
            to="/portal"
            className="rounded-full bg-light-primary-container text-light-primary px-4 py-1.5 text-xs font-semibold hover:opacity-90 transition"
          >
            Citizen Portal
          </Link>
          <Link
            to="/admin"
            className="rounded-full bg-light-surface-container text-light-on-surface px-4 py-1.5 text-xs font-semibold hover:bg-light-surface-container-high transition"
          >
            Sign in
          </Link>
          <Link
            to="/live-ops"
            className="rounded-full bg-light-secondary text-light-on-secondary px-4 py-1.5 text-xs font-semibold hover:bg-light-primary transition"
          >
            Open Demo
          </Link>
        </div>
      </header>

      {/* Main Centered Hero */}
      <main className="flex-1 flex flex-col items-center justify-between min-h-0">
        <section className="w-full max-w-[1280px] mx-auto px-4 lg:px-8 pt-4 pb-2 text-center flex flex-col items-center gap-2.5 shrink-0">
          <div className="inline-flex items-center gap-1.5">
            <svg className="w-3.5 h-3.5 shrink-0" viewBox="0 0 28 28" fill="none" aria-hidden="true">
              <circle cx="14" cy="14" r="10" stroke="#6D28D9" strokeWidth="4.5" />
            </svg>
            <span className="text-[10px] font-semibold text-light-on-surface-variant tracking-wider uppercase">
              AI Powered Civic Triage
            </span>
          </div>

          <h1 className="font-headline text-2xl sm:text-3xl md:text-4xl font-semibold text-light-on-surface tracking-tight leading-[1.1] max-w-xl">
            Turn city complaints into coordinated action
          </h1>

          <p className="text-xs sm:text-[13px] text-light-on-surface-variant max-w-lg leading-relaxed">
            Normalize multilingual reports, group heuristic duplicates, cite municipal policy evidence, and route flagged cases to human review.
          </p>

          {/* Sign In / Create Account Switcher */}
          <div className="inline-flex rounded-full bg-light-surface-container p-1 border border-light-outline-variant">
            <button
              type="button"
              onClick={() => {
                setMode("signin");
                setError("");
                setInfo("");
              }}
              className={`px-4 py-1 rounded-full text-xs font-semibold transition inline-flex items-center gap-1.5 ${
                mode === "signin"
                  ? "bg-light-secondary text-light-on-secondary shadow-sm"
                  : "text-light-on-surface-variant hover:text-light-on-surface"
              }`}
            >
              <KeyRound className="w-3.5 h-3.5" />
              Sign In
            </button>
            <button
              type="button"
              onClick={() => {
                setMode("signup");
                setError("");
                setInfo("");
              }}
              className={`px-4 py-1 rounded-full text-xs font-semibold transition inline-flex items-center gap-1.5 ${
                mode === "signup"
                  ? "bg-light-secondary text-light-on-secondary shadow-sm"
                  : "text-light-on-surface-variant hover:text-light-on-surface"
              }`}
            >
              <UserPlus className="w-3.5 h-3.5" />
              Create Account
            </button>
          </div>

          {mode === "signin" ? (
            <form
              onSubmit={handleSignIn}
              className="w-full max-w-xl mt-1 rounded-full bg-light-surface border border-light-outline-variant p-1 flex flex-wrap sm:flex-nowrap items-center gap-2 shadow-sm"
            >
              <KeyRound className="w-4 h-4 text-light-outline ml-3 shrink-0" />
              <input
                type="email"
                placeholder="Email (Viewer, Operator, Officer, Admin)"
                aria-label="Email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                className="flex-1 min-w-[140px] border-0 bg-transparent text-xs text-light-on-surface focus:outline-none focus:ring-0 py-1.5"
              />
              <input
                type="password"
                placeholder="Password"
                aria-label="Password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                className="flex-1 min-w-[120px] border-0 bg-transparent text-xs text-light-on-surface focus:outline-none focus:ring-0 py-1.5"
              />
              <button
                type="submit"
                disabled={loading}
                className="rounded-full bg-light-primary text-light-on-primary px-4 py-2 text-xs font-semibold hover:bg-light-secondary transition shrink-0 disabled:opacity-60"
              >
                {loading ? "Signing in..." : "Sign In"}
              </button>
            </form>
          ) : (
            <form
              onSubmit={handleSignUp}
              className="w-full max-w-2xl mt-1 rounded-2xl bg-light-surface border border-light-outline-variant p-3 shadow-sm flex flex-col gap-2"
            >
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2">
                <input
                  type="text"
                  placeholder="Full Name"
                  aria-label="Full Name"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  required
                  className="input-field text-xs py-1.5"
                />
                <input
                  type="email"
                  placeholder="Email address"
                  aria-label="Email address"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                  className="input-field text-xs py-1.5"
                />
                <input
                  type="password"
                  placeholder="Password (min 12 chars)"
                  aria-label="Password (min 12 chars)"
                  minLength={12}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  className="input-field text-xs py-1.5"
                />
                <select
                  aria-label="Account role"
                  value={role}
                  onChange={(e) => setRole(e.target.value as (typeof SIGNUP_ROLES)[number])}
                  className="input-field text-xs py-1.5"
                >
                  {SIGNUP_ROLES.map((r) => (
                    <option key={r} value={r}>
                      {r === "Viewer" ? "Viewer (Instant access)" : `${r} (Admin approval)`}
                    </option>
                  ))}
                </select>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  {role === "Department Officer" && (
                    <select
                      aria-label="Department"
                      value={department}
                      onChange={(e) =>
                        setDepartment(e.target.value as (typeof DEPARTMENTS)[number])
                      }
                      className="input-field text-xs py-1"
                    >
                      {DEPARTMENTS.map((d) => (
                        <option key={d} value={d}>
                          {d}
                        </option>
                      ))}
                    </select>
                  )}
                  <span className="text-[11px] text-light-on-surface-variant">
                    {role === "Viewer"
                      ? "Viewers can sign in immediately after creating an account."
                      : "Other roles require Admin approval before sign-in."}
                  </span>
                </div>
                <button
                  type="submit"
                  disabled={loading}
                  className="rounded-full bg-light-primary text-light-on-primary px-4 py-1.5 text-xs font-semibold hover:bg-light-secondary transition shrink-0 disabled:opacity-60"
                >
                  {loading
                    ? "Creating..."
                    : role === "Viewer"
                      ? "Create Viewer Account"
                      : `Request ${role} Account`}
                </button>
              </div>
            </form>
          )}

          {SHOW_DEMO_HINT && (
            <p className="text-[11px] text-light-on-surface-variant">
              Demo accounts enabled on the server via <code className="font-mono">ENABLE_DEMO_USERS=true</code>.
            </p>
          )}

          {info && (
            <div className="text-xs text-success bg-success-bg border border-emerald-200 rounded-full px-4 py-1 inline-flex items-center gap-1.5">
              <CheckCircle2 className="w-3.5 h-3.5" />
              {info}
            </div>
          )}

          {error && (
            <div className="text-xs text-p1-text bg-p1-bg border border-p1-border rounded-full px-4 py-1">
              {error}
            </div>
          )}
        </section>

        {/* Flowing Peach & Sky Ribbon Graphic */}
        <div className="w-full overflow-hidden my-1 flex-1 min-h-[110px] max-h-[190px] flex items-center">
          <img
            src="/hero-ribbon.png"
            alt="Flowing peach and sky blue ribbon"
            className="w-full h-full object-cover object-center select-none pointer-events-none"
          />
        </div>

        <p className="text-[11px] text-light-on-surface-variant text-center px-4 mb-3 shrink-0">
          Visakhapatnam demo geography using OpenStreetMap tiles, heuristic matching, and internal department queues.
        </p>

        {/* Editorial Bottom Section */}
        <section className="w-full max-w-[1040px] mx-auto px-4 lg:px-8 pb-5 shrink-0">
          <div className="border-t border-light-outline-variant pt-4 flex flex-col gap-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="inline-flex items-center gap-1.5">
                <svg className="w-3.5 h-3.5 shrink-0" viewBox="0 0 28 28" fill="none" aria-hidden="true">
                  <circle cx="14" cy="14" r="10" stroke="#6D28D9" strokeWidth="4.5" />
                </svg>
                <span className="text-[10px] font-semibold text-light-on-surface-variant tracking-wider uppercase">
                  Operational Review
                </span>
              </div>
              <Link
                to="/live-ops"
                className="rounded-full bg-light-surface-container text-light-on-surface px-3.5 py-1 text-[11px] font-semibold hover:bg-light-surface-container-high transition"
              >
                View Live Ops
              </Link>
            </div>

            <div className="grid md:grid-cols-3 gap-4 items-center">
              <blockquote className="md:col-span-2 font-headline text-base sm:text-lg font-semibold text-light-on-surface leading-snug">
                &ldquo;CityOps AI turns multilingual complaints across web, WhatsApp, phone, and reviews into policy-cited tickets in seconds.&rdquo;
              </blockquote>
              <div className="flex gap-8 md:justify-end">
                <div>
                  <div className="font-headline text-xl font-semibold text-light-on-surface font-mono tabular-nums">
                    4
                  </div>
                  <div className="text-[10px] text-light-on-surface-variant">Languages triaged</div>
                </div>
                <div>
                  <div className="font-headline text-xl font-semibold text-light-on-surface font-mono tabular-nums">
                    100%
                  </div>
                  <div className="text-[10px] text-light-on-surface-variant">Policy-cited routing</div>
                </div>
              </div>
            </div>
          </div>
        </section>
      </main>
    </div>
  );
}
