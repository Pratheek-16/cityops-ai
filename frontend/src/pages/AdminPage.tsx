import { useEffect, useState } from "react";
import { BookOpen, CheckCircle2, Eye, EyeOff, KeyRound, Shield, UploadCloud } from "lucide-react";
import { apiFetch, getAuthMeta, getToken, setAuth } from "../api";

interface PolicyItem {
  policy_id: string;
  title: string;
  department: string;
  section: string;
  language: string;
  version: string;
}

interface PendingUserItem {
  email: string;
  full_name: string;
  role: string;
  department: string | null;
  created_at: string | null;
}

const SHOW_DEMO_HINT = import.meta.env.VITE_SHOW_DEMO_HINT === "true";

const ROLE_DESCRIPTIONS = [
  { role: "Admin", perms: "Full access, policy upload, import, reviews" },
  { role: "Operator", perms: "Approve/edit reviews, generate briefings" },
  { role: "Department Officer", perms: "Department queues & SLA view" },
  { role: "Viewer", perms: "Read-only dashboard access" },
];

export function AdminPage({ onAuthChange }: { onAuthChange?: () => void }) {
  const [authInfo, setAuthInfo] = useState({ signedIn: Boolean(getToken()), ...getAuthMeta() });
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPass, setShowPass] = useState(false);
  const [policies, setPolicies] = useState<PolicyItem[]>([]);
  const [pendingUsers, setPendingUsers] = useState<PendingUserItem[]>([]);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  const [newPolicy, setNewPolicy] = useState({
    policy_id: "",
    title: "",
    department: "water_sanitation",
    section: "",
    effective_date: "2026-01-01",
    version: "1.0",
    language: "en",
    content: "",
  });

  const loadPolicies = () => {
    apiFetch<PolicyItem[]>("/policies").then(setPolicies).catch(() => {});
  };

  const loadPendingUsers = () => {
    apiFetch<PendingUserItem[]>("/admin/users/pending").then(setPendingUsers).catch(() => setPendingUsers([]));
  };

  useEffect(() => {
    loadPolicies();
    loadPendingUsers();
  }, []);

  const decidePendingUser = async (targetEmail: string, action: "approve" | "reject") => {
    setErr("");
    setMsg("");
    try {
      await apiFetch(`/admin/users/${encodeURIComponent(targetEmail)}/${action}`, {
        method: "POST",
      });
      setMsg(`${action === "approve" ? "Approved" : "Rejected"} signup for ${targetEmail}`);
      loadPendingUsers();
    } catch (e2) {
      setErr(String(e2));
    }
  };

  const login = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr("");
    setMsg("");
    try {
      const res = await apiFetch<{ access_token: string; role: string; email: string }>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      setAuth(res.access_token, res.role, res.email);
      setAuthInfo({ signedIn: true, role: res.role, email: res.email });
      setMsg(`Signed in as ${res.email} (${res.role})`);
      onAuthChange?.();
    } catch (e2) {
      setErr(String(e2));
    }
  };

  const uploadPolicy = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr("");
    setMsg("");
    try {
      const res = await apiFetch<{ status: string; policy_count: number }>("/policies", {
        method: "POST",
        body: JSON.stringify(newPolicy),
      });
      setMsg(`Policy saved (${res.status}). Total indexed: ${res.policy_count}`);
      setNewPolicy({ ...newPolicy, policy_id: "", title: "", section: "", content: "" });
      loadPolicies();
    } catch (e2) {
      setErr(String(e2));
    }
  };

  return (
    <div className="space-y-5">
      <div>
        <h1 className="font-headline text-2xl font-semibold text-light-on-surface">
          Admin &amp; access control
        </h1>
        <p className="text-xs text-light-on-surface-variant mt-0.5">
          Authenticate with JWT, inspect RBAC roles, and upload or re-index municipal policy documents.
        </p>
      </div>

      {msg && (
        <div className="text-xs text-success bg-success-bg border border-emerald-200 rounded-xl px-4 py-2.5 flex items-center gap-2 font-medium">
          <CheckCircle2 className="w-4 h-4" />
          {msg}
        </div>
      )}
      {err && (
        <div className="text-xs text-p1-text bg-p1-bg border border-p1-border rounded-xl px-4 py-2.5 font-medium">
          {err}
        </div>
      )}

      <div className="grid lg:grid-cols-2 gap-4">
        {/* Login Panel */}
        <div className="civic-card p-5 space-y-4">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-xl bg-light-primary-container text-light-primary">
              <KeyRound className="w-4 h-4" />
            </div>
            <div>
              <div className="font-semibold text-sm text-light-on-surface">JWT authentication</div>
              <div className="text-[11px] text-light-on-surface-variant">
                {authInfo.signedIn ? (
                  <span className="text-success font-medium">
                    Active: {authInfo.email} ({authInfo.role})
                  </span>
                ) : (
                  "Not signed in (Viewer read-only)"
                )}
              </div>
            </div>
          </div>

          <form onSubmit={login} className="space-y-3">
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
              <div className="relative">
                <input
                  className="input-field w-full pr-9"
                  type={showPass ? "text" : "password"}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                />
                <button
                  type="button"
                  onClick={() => setShowPass((v) => !v)}
                  className="absolute right-2.5 top-2 text-light-outline hover:text-light-on-surface"
                >
                  {showPass ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </div>
            <button type="submit" className="btn-primary w-full py-2.5">
              Sign in (JWT)
            </button>
          </form>
        </div>

        {/* RBAC Roles Overview */}
        <div className="civic-card p-5 space-y-3">
          <div className="flex items-center gap-2">
            <Shield className="w-4 h-4 text-light-primary" />
            <div className="font-semibold text-sm text-light-on-surface">Staff RBAC roles</div>
          </div>
          <div className="space-y-2">
            {ROLE_DESCRIPTIONS.map((u) => (
              <div
                key={u.role}
                className="civic-well p-3 flex items-center justify-between gap-2 text-xs bg-light-surface"
              >
                <div>
                  <div className="font-semibold text-light-on-surface">{u.role}</div>
                  <div className="text-[11px] text-light-on-surface-variant">{u.perms}</div>
                </div>
              </div>
            ))}
          </div>
          {SHOW_DEMO_HINT && (
            <div className="text-[11px] text-light-on-surface-variant bg-light-surface-container rounded-xl px-3 py-2">
              Demo users are provisioned only when <code className="font-mono">ENABLE_DEMO_USERS=true</code>.
              Credentials are never embedded in the frontend.
            </div>
          )}
        </div>
      </div>

      {/* Pending Account Approvals (Admin only) */}
      {pendingUsers.length > 0 && (
        <div className="civic-card p-5 space-y-3 text-xs border border-p2-border bg-p2-bg/30">
          <div className="flex items-center gap-2">
            <Shield className="w-4 h-4 text-p2-text" />
            <div className="font-semibold text-sm text-light-on-surface">
              Pending account approval requests ({pendingUsers.length})
            </div>
          </div>
          <div className="grid md:grid-cols-2 gap-2.5">
            {pendingUsers.map((u) => (
              <div
                key={u.email}
                className="civic-well p-3 flex items-center justify-between gap-3 bg-light-surface"
              >
                <div className="space-y-0.5 min-w-0">
                  <div className="font-semibold text-light-on-surface truncate">
                    {u.full_name}
                  </div>
                  <div className="text-[11px] font-mono text-light-on-surface-variant truncate">
                    {u.email}
                  </div>
                  <div className="text-[11px] text-light-primary font-medium">
                    {u.role}
                    {u.department ? ` • ${u.department}` : ""}
                  </div>
                </div>
                <div className="flex items-center gap-1.5 shrink-0">
                  <button
                    type="button"
                    onClick={() => decidePendingUser(u.email, "approve")}
                    className="btn-primary px-3 py-1 text-[11px]"
                  >
                    Approve
                  </button>
                  <button
                    type="button"
                    onClick={() => decidePendingUser(u.email, "reject")}
                    className="btn-ghost px-3 py-1 text-[11px] text-p1-text"
                  >
                    Reject
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Policy Upload */}
      <form onSubmit={uploadPolicy} className="civic-card p-5 space-y-3 text-xs">
        <div className="flex items-center gap-2">
          <UploadCloud className="w-4 h-4 text-success" />
          <div className="font-semibold text-sm text-light-on-surface">
            Upload &amp; re-index municipal policy{" "}
            <span className="text-xs font-normal text-light-on-surface-variant">(Admin only)</span>
          </div>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-4 gap-2.5">
          <input
            className="input-field"
            placeholder="Policy ID (e.g. POL-RDS-02)"
            value={newPolicy.policy_id}
            onChange={(e) => setNewPolicy({ ...newPolicy, policy_id: e.target.value })}
            required
          />
          <input
            className="input-field"
            placeholder="Title"
            value={newPolicy.title}
            onChange={(e) => setNewPolicy({ ...newPolicy, title: e.target.value })}
            required
          />
          <select
            className="input-field"
            value={newPolicy.department}
            onChange={(e) => setNewPolicy({ ...newPolicy, department: e.target.value })}
          >
            {[
              "water_sanitation",
              "roads_transport",
              "fire_emergency",
              "electrical_power",
              "solid_waste",
            ].map((d) => (
              <option key={d} value={d}>
                {d}
              </option>
            ))}
          </select>
          <input
            className="input-field"
            placeholder="Section (e.g. Section 2.1)"
            value={newPolicy.section}
            onChange={(e) => setNewPolicy({ ...newPolicy, section: e.target.value })}
            required
          />
        </div>
        <textarea
          className="input-field w-full h-24"
          placeholder="Policy content..."
          value={newPolicy.content}
          onChange={(e) => setNewPolicy({ ...newPolicy, content: e.target.value })}
          required
        />
        <button className="btn-dark">Upload &amp; re-index policy</button>
      </form>

      {/* Indexed Policies */}
      <div className="civic-card p-5 space-y-3 text-xs">
        <div className="flex items-center gap-2">
          <BookOpen className="w-4 h-4 text-info" />
          <div className="font-semibold text-sm text-light-on-surface">
            Indexed municipal policies ({policies.length})
          </div>
        </div>
        <div className="grid md:grid-cols-2 gap-2.5">
          {policies.map((p) => (
            <div key={p.policy_id} className="civic-well p-3 flex justify-between gap-2 bg-light-surface">
              <div className="space-y-0.5">
                <div className="font-semibold text-light-on-surface">
                  {p.policy_id} — {p.title}
                </div>
                <div className="text-[11px] text-light-on-surface-variant">{p.section}</div>
              </div>
              <div className="flex flex-col items-end gap-1 shrink-0">
                <span className="px-2 py-0.5 rounded-full bg-light-surface-container text-light-on-surface text-[10px] font-medium">
                  {p.department}
                </span>
                <span className="text-[10px] text-info font-mono uppercase">
                  {p.language} • v{p.version}
                </span>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
