import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowLeft,
  Bell,
  CheckCheck,
  ChevronDown,
  ChevronUp,
  Copy,
  Download,
  Loader2,
  LogOut,
  MapPin,
  PlusCircle,
  ShieldCheck,
  Trash2,
  User,
} from "lucide-react";
import { apiFetch, getAuthMeta, getToken } from "../api";
import {
  citizenFetch,
  clearCitizenAuth,
  getCitizenMeta,
  getCitizenToken,
  setCitizenAuth,
} from "../citizenApi";

type Tab = "submit" | "complaints" | "notifications" | "profile";

interface CitizenProfile {
  id: string;
  login_id: string;
  display_name: string | null;
  preferred_language: string;
  created_at: string | null;
}

interface TimelineEvent {
  stage: string;
  event_type: string;
  note: string | null;
  created_at: string | null;
}

interface CitizenComplaintItem {
  id: string;
  tracking_code: string;
  status: string;
  incident_status?: string | null;
  stage: string;
  department: string | null;
  eta_at: string | null;
  resolution_note: string | null;
  ticket_id: string | null;
  created_at: string;
  text?: string;
  latitude?: number;
  longitude?: number;
  language_hint?: string | null;
  timeline?: TimelineEvent[];
}

interface CitizenNotificationItem {
  id: string;
  type: string;
  params: Record<string, unknown> | null;
  ticket_id: string | null;
  incident_id: string | null;
  read_at: string | null;
  created_at: string;
}

function stageBadgeClasses(stage: string): string {
  const s = stage.toLowerCase();
  if (s === "resolved" || s === "closed") {
    return "bg-emerald-50 text-emerald-700 border-emerald-200";
  }
  if (s === "in progress" || s === "assigned" || s === "dispatched") {
    return "bg-sky-50 text-sky-700 border-sky-200";
  }
  if (s === "under review" || s === "reopened") {
    return "bg-amber-50 text-amber-700 border-amber-200";
  }
  return "bg-violet-50 text-violet-700 border-violet-200";
}

function notificationMessage(n: CitizenNotificationItem): string {
  const p = n.params || {};
  const code = typeof p.tracking_code === "string" ? p.tracking_code : "";
  const stage = typeof p.stage === "string" ? p.stage : "";
  const dept = typeof p.department === "string" ? p.department.replace(/_/g, " ") : "";
  const note = typeof p.note === "string" ? p.note : "";
  if (n.type === "received") {
    return `Your complaint ${code} has been received and queued for triage.`;
  }
  if (n.type === "processed") {
    return dept
      ? `Complaint ${code} has been routed to ${dept}.`
      : `Complaint ${code} has been processed and assigned a ticket.`;
  }
  if (stage) {
    return note
      ? `Complaint ${code} updated to ${stage}: ${note}`
      : `Complaint ${code} updated to ${stage}.`;
  }
  return `Update on complaint ${code || n.type}.`;
}

export function CitizenPortalPage({ embedded = false }: { embedded?: boolean }) {
  const [signedIn, setSignedIn] = useState(() => Boolean(getCitizenToken()));
  const [bridging, setBridging] = useState(false);
  const [authMode, setAuthMode] = useState<"login" | "register" | "reset">("login");
  const [tab, setTab] = useState<Tab>("submit");
  const [resetCode, setResetCode] = useState("");
  const [authMsg, setAuthMsg] = useState("");

  // Per-complaint action state
  const [commentText, setCommentText] = useState<Record<string, string>>({});
  const [actionMsg, setActionMsg] = useState<Record<string, string>>({});

  // Change password state
  const [curPw, setCurPw] = useState("");
  const [newPw, setNewPw] = useState("");
  const [pwMsg, setPwMsg] = useState("");

  // Auth form state
  const [loginId, setLoginId] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [prefLang, setPrefLang] = useState("en");
  const [authLoading, setAuthLoading] = useState(false);
  const [authError, setAuthError] = useState("");

  // Recovery codes shown once right after register
  const [recoveryCodes, setRecoveryCodes] = useState<string[] | null>(null);
  const [savedConfirmed, setSavedConfirmed] = useState(false);
  const [copiedCodes, setCopiedCodes] = useState(false);

  // Complaint submission state
  const [text, setText] = useState("");
  const [latitude, setLatitude] = useState("17.7100");
  const [longitude, setLongitude] = useState("83.3100");
  const [languageHint, setLanguageHint] = useState("en");
  const [locLoading, setLocLoading] = useState(false);
  const [submitLoading, setSubmitLoading] = useState(false);
  const [submitError, setSubmitError] = useState("");
  const [lastSubmitted, setLastSubmitted] = useState<{
    id: string;
    tracking_code: string;
  } | null>(null);

  // Data state
  const [complaints, setComplaints] = useState<CitizenComplaintItem[]>([]);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [expandedDetail, setExpandedDetail] = useState<Record<string, CitizenComplaintItem>>({});
  const [notifications, setNotifications] = useState<CitizenNotificationItem[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [profile, setProfile] = useState<CitizenProfile | null>(null);
  const [dataLoading, setDataLoading] = useState(false);
  const [dataError, setDataError] = useState("");

  // Delete account state
  const [deletePassword, setDeletePassword] = useState("");
  const [deleteError, setDeleteError] = useState("");
  const [deleteLoading, setDeleteLoading] = useState(false);

  const loadUnread = useCallback(async () => {
    if (!getCitizenToken()) return;
    try {
      const res = await citizenFetch<{ unread_count: number }>("/citizen/notifications/unread-count");
      setUnreadCount(res.unread_count);
    } catch {
      // handled by auth-expired event if 401
    }
  }, []);

  const loadComplaints = useCallback(async () => {
    setDataLoading(true);
    setDataError("");
    try {
      const rows = await citizenFetch<CitizenComplaintItem[]>("/citizen/complaints");
      setComplaints(rows);
    } catch (err) {
      setDataError(err instanceof Error ? err.message : String(err));
    } finally {
      setDataLoading(false);
    }
  }, []);

  const loadNotifications = useCallback(async () => {
    setDataLoading(true);
    setDataError("");
    try {
      const rows = await citizenFetch<CitizenNotificationItem[]>("/citizen/notifications?limit=100");
      setNotifications(rows);
      setUnreadCount(rows.filter((n) => !n.read_at).length);
    } catch (err) {
      setDataError(err instanceof Error ? err.message : String(err));
    } finally {
      setDataLoading(false);
    }
  }, []);

  const loadProfile = useCallback(async () => {
    try {
      const me = await citizenFetch<CitizenProfile>("/citizen/me");
      setProfile(me);
    } catch (err) {
      setDataError(err instanceof Error ? err.message : String(err));
    }
  }, []);

  // Auto-bridge signed-in Viewer/staff session into their complaint portal (no second login)
  useEffect(() => {
    const staffToken = getToken();
    const staffEmail = getAuthMeta().email;
    const currentCitizen = getCitizenMeta().loginId;
    if (staffToken && (!getCitizenToken() || (staffEmail && currentCitizen !== staffEmail))) {
      setBridging(true);
      apiFetch<{ access_token: string; login_id: string; display_name?: string | null }>(
        "/auth/portal-bridge",
        { method: "POST" },
      )
        .then((res) => {
          setCitizenAuth(res.access_token, res.login_id, res.display_name);
          setSignedIn(true);
        })
        .catch(() => {})
        .finally(() => setBridging(false));
    }
  }, []);

  useEffect(() => {
    const onExpired = () => {
      setSignedIn(false);
      setComplaints([]);
      setNotifications([]);
      setUnreadCount(0);
      setProfile(null);
    };
    window.addEventListener("cityops:citizen-auth-expired", onExpired);
    return () => window.removeEventListener("cityops:citizen-auth-expired", onExpired);
  }, []);

  useEffect(() => {
    if (!signedIn || recoveryCodes) return;
    void loadUnread();
    if (tab === "complaints") void loadComplaints();
    if (tab === "notifications") void loadNotifications();
    if (tab === "profile") void loadProfile();
  }, [signedIn, recoveryCodes, tab, loadUnread, loadComplaints, loadNotifications, loadProfile]);

  useEffect(() => {
    if (!signedIn || recoveryCodes) return;
    const id = window.setInterval(() => {
      void loadUnread();
    }, 15000);
    return () => window.clearInterval(id);
  }, [signedIn, recoveryCodes, loadUnread]);

  const handleAuth = async (e: React.FormEvent) => {
    e.preventDefault();
    setAuthError("");
    setAuthMsg("");
    setAuthLoading(true);
    try {
      if (authMode === "reset") {
        const res = await citizenFetch<{ recovery_codes: string[] }>("/citizen/password-reset", {
          method: "POST",
          body: JSON.stringify({
            login_id: loginId.trim(),
            recovery_code: resetCode.trim(),
            new_password: password,
          }),
        });
        setAuthMsg("Password reset successful! Please save your new recovery codes and sign in.");
        setRecoveryCodes(res.recovery_codes || []);
        setSavedConfirmed(false);
        setAuthMode("login");
        setResetCode("");
      } else if (authMode === "register") {
        const res = await citizenFetch<{
          access_token: string;
          login_id: string;
          recovery_codes: string[];
        }>("/citizen/register", {
          method: "POST",
          body: JSON.stringify({
            login_id: loginId.trim(),
            password,
            display_name: displayName.trim() || undefined,
            preferred_language: prefLang,
          }),
        });
        setCitizenAuth(res.access_token, res.login_id, displayName.trim() || null);
        setRecoveryCodes(res.recovery_codes || []);
        setSavedConfirmed(false);
        setSignedIn(true);
      } else {
        const res = await citizenFetch<{
          access_token: string;
          login_id: string;
        }>("/citizen/login", {
          method: "POST",
          body: JSON.stringify({
            login_id: loginId.trim(),
            password,
          }),
        });
        setCitizenAuth(res.access_token, res.login_id);
        setSignedIn(true);
      }
      setPassword("");
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : String(err));
    } finally {
      setAuthLoading(false);
    }
  };

  const complaintAction = async (
    id: string,
    kind: "confirm" | "reopen" | "comment" | "withdraw",
  ) => {
    setActionMsg((m) => ({ ...m, [id]: "" }));
    try {
      if (kind === "confirm") {
        await citizenFetch(`/citizen/complaints/${id}/confirm`, {
          method: "POST",
          body: JSON.stringify({ resolved: true }),
        });
        setActionMsg((m) => ({ ...m, [id]: "Confirmed resolved." }));
      } else if (kind === "reopen") {
        await citizenFetch(`/citizen/complaints/${id}/confirm`, {
          method: "POST",
          body: JSON.stringify({ resolved: false, comment: commentText[id] || "Not resolved yet" }),
        });
        setActionMsg((m) => ({ ...m, [id]: "Complaint reopened." }));
      } else if (kind === "comment") {
        const txt = (commentText[id] || "").trim();
        if (!txt) return;
        await citizenFetch(`/citizen/complaints/${id}/comments`, {
          method: "POST",
          body: JSON.stringify({ text: txt }),
        });
        setCommentText((prev) => ({ ...prev, [id]: "" }));
        setActionMsg((m) => ({ ...m, [id]: "Comment added." }));
      } else {
        await citizenFetch(`/citizen/complaints/${id}/withdraw`, { method: "POST" });
        setActionMsg((m) => ({ ...m, [id]: "Complaint withdrawn." }));
      }
      await loadComplaints();
      const detail = await citizenFetch<CitizenComplaintItem>(`/citizen/complaints/${id}`);
      setExpandedDetail((prev) => ({ ...prev, [id]: detail }));
    } catch (err) {
      setActionMsg((m) => ({ ...m, [id]: err instanceof Error ? err.message : String(err) }));
    }
  };

  const handleChangePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setPwMsg("");
    try {
      const res = await citizenFetch<{ access_token: string }>("/citizen/change-password", {
        method: "POST",
        body: JSON.stringify({ current_password: curPw, new_password: newPw }),
      });
      setCitizenAuth(res.access_token, getCitizenMeta().loginId);
      setCurPw("");
      setNewPw("");
      setPwMsg("Password updated successfully.");
    } catch (err) {
      setPwMsg(err instanceof Error ? err.message : String(err));
    }
  };

  const handleLogout = () => {
    clearCitizenAuth();
    setSignedIn(false);
    setRecoveryCodes(null);
    setComplaints([]);
    setNotifications([]);
    setUnreadCount(0);
    setProfile(null);
    setLastSubmitted(null);
  };

  const useMyLocation = () => {
    if (!navigator.geolocation) {
      setSubmitError("Geolocation is not supported by your browser.");
      return;
    }
    setLocLoading(true);
    setSubmitError("");
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setLatitude(pos.coords.latitude.toFixed(5));
        setLongitude(pos.coords.longitude.toFixed(5));
        setLocLoading(false);
      },
      () => {
        setSubmitError("Could not read your location. Please enter coordinates manually.");
        setLocLoading(false);
      },
      { timeout: 8000 },
    );
  };

  const handleSubmitComplaint = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitError("");
    setLastSubmitted(null);
    setSubmitLoading(true);
    try {
      const res = await citizenFetch<{
        id: string;
        tracking_code: string;
        status: string;
      }>("/citizen/complaints", {
        method: "POST",
        body: JSON.stringify({
          text: text.trim(),
          latitude: Number(latitude),
          longitude: Number(longitude),
          language_hint: languageHint,
        }),
      });
      setLastSubmitted({ id: res.id, tracking_code: res.tracking_code });
      setText("");
      void loadUnread();
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : String(err));
    } finally {
      setSubmitLoading(false);
    }
  };

  const toggleExpand = async (id: string) => {
    if (expandedId === id) {
      setExpandedId(null);
      return;
    }
    setExpandedId(id);
    if (!expandedDetail[id]) {
      try {
        const detail = await citizenFetch<CitizenComplaintItem>(`/citizen/complaints/${id}`);
        setExpandedDetail((prev) => ({ ...prev, [id]: detail }));
      } catch {
        // leave summary visible
      }
    }
  };

  const markRead = async (id: string) => {
    await citizenFetch(`/citizen/notifications/${id}/read`, { method: "POST" });
    setNotifications((prev) =>
      prev.map((n) => (n.id === id ? { ...n, read_at: new Date().toISOString() } : n)),
    );
    setUnreadCount((c) => Math.max(0, c - 1));
  };

  const markAllRead = async () => {
    await citizenFetch("/citizen/notifications/read-all", { method: "POST" });
    const now = new Date().toISOString();
    setNotifications((prev) => prev.map((n) => ({ ...n, read_at: n.read_at || now })));
    setUnreadCount(0);
  };

  const handleExport = async () => {
    const data = await citizenFetch<unknown>("/citizen/me/export");
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "cityops-my-data.json";
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleDeleteAccount = async (e: React.FormEvent) => {
    e.preventDefault();
    setDeleteError("");
    setDeleteLoading(true);
    try {
      await citizenFetch("/citizen/me", {
        method: "DELETE",
        body: JSON.stringify({ password: deletePassword }),
      });
      setDeletePassword("");
      handleLogout();
    } catch (err) {
      setDeleteError(err instanceof Error ? err.message : String(err));
    } finally {
      setDeleteLoading(false);
    }
  };

  const copyRecoveryCodes = async () => {
    if (!recoveryCodes) return;
    await navigator.clipboard.writeText(recoveryCodes.join("\n"));
    setCopiedCodes(true);
    window.setTimeout(() => setCopiedCodes(false), 2000);
  };

  const meta = getCitizenMeta();

  return (
    <div className={embedded ? "space-y-5" : "min-h-screen bg-light-background text-light-on-background"}>
      {/* Top Bar (standalone /portal only; inside sidebar layout we use the app sidebar) */}
      {!embedded && (
        <header className="bg-light-surface border-b border-light-outline-variant sticky top-0 z-20">
          <div className="max-w-5xl mx-auto px-4 py-3 flex items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <Link
                to="/"
                className="p-2 rounded-full hover:bg-light-surface-container text-light-on-surface-variant"
                aria-label="Back to home"
              >
                <ArrowLeft className="w-4 h-4" />
              </Link>
              <svg className="w-6 h-6 shrink-0" viewBox="0 0 28 28" fill="none" aria-hidden="true">
                <circle cx="14" cy="14" r="10" stroke="#6D28D9" strokeWidth="4.5" />
                <circle cx="14" cy="14" r="3.5" fill="#0F172A" />
              </svg>
              <div>
                <span className="font-headline font-semibold text-base text-light-on-surface block leading-none">
                  Citizen Portal
                </span>
                <span className="text-[11px] text-light-on-surface-variant">
                  Submit &amp; track municipal complaints
                </span>
              </div>
            </div>

            {signedIn && !recoveryCodes && (
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setTab("notifications")}
                  className="relative p-2 rounded-full hover:bg-light-surface-container text-light-on-surface"
                  aria-label="Notifications"
                >
                  <Bell className="w-4 h-4" />
                  {unreadCount > 0 && (
                    <span className="absolute -top-0.5 -right-0.5 min-w-[18px] h-[18px] px-1 rounded-full bg-light-primary text-white text-[10px] font-bold flex items-center justify-center">
                      {unreadCount}
                    </span>
                  )}
                </button>
                <span className="hidden sm:inline text-xs font-mono text-light-on-surface-variant">
                  {meta.loginId}
                </span>
                <button type="button" onClick={handleLogout} className="btn-ghost px-3 py-1.5 text-xs">
                  <LogOut className="w-3.5 h-3.5" />
                  Sign out
                </button>
              </div>
            )}
          </div>
        </header>
      )}

      {embedded && (
        <div>
          <h1 className="font-headline text-2xl font-semibold text-light-on-surface">
            My Complaints &amp; Notifications
          </h1>
          <p className="text-xs text-light-on-surface-variant mt-0.5">
            Raise a complaint directly, track live progress, and read your in-app updates.
          </p>
        </div>
      )}

      <main className={embedded ? "" : "max-w-5xl mx-auto px-4 py-6"}>
        {bridging ? (
          <div className="bg-light-surface border border-light-outline-variant rounded-2xl p-8 text-center text-xs text-light-on-surface-variant">
            Connecting your account...
          </div>
        ) : recoveryCodes ? (
          <div className="max-w-lg mx-auto bg-light-surface border border-light-outline-variant rounded-2xl p-6 shadow-sm space-y-4">
            <div className="flex items-center gap-2.5 text-light-primary">
              <ShieldCheck className="w-5 h-5" />
              <h2 className="font-headline font-semibold text-lg text-light-on-surface">
                Save your recovery codes
              </h2>
            </div>
            <p className="text-xs text-light-on-surface-variant">
              These 8 one-time codes are shown only once. Store them somewhere safe in case you lose
              access to your password.
            </p>
            <div className="grid grid-cols-2 gap-2 bg-light-surface-container rounded-xl p-4 font-mono text-xs text-light-on-surface">
              {recoveryCodes.map((code) => (
                <div key={code} className="px-2 py-1 rounded bg-light-surface border border-light-outline-variant text-center">
                  {code}
                </div>
              ))}
            </div>
            <button type="button" onClick={copyRecoveryCodes} className="btn-ghost w-full justify-center text-xs">
              <Copy className="w-3.5 h-3.5" />
              {copiedCodes ? "Copied!" : "Copy all codes"}
            </button>
            <label className="flex items-start gap-2 text-xs text-light-on-surface cursor-pointer">
              <input
                type="checkbox"
                checked={savedConfirmed}
                onChange={(e) => setSavedConfirmed(e.target.checked)}
                className="mt-0.5"
              />
              I have saved my recovery codes and understand they will not be shown again.
            </label>
            <button
              type="button"
              disabled={!savedConfirmed}
              onClick={() => setRecoveryCodes(null)}
              className="btn-primary w-full justify-center py-2.5 text-xs disabled:opacity-50"
            >
              Continue to Citizen Portal
            </button>
          </div>
        ) : !signedIn ? (
          /* Sign In / Register */
          <div className="max-w-md mx-auto bg-light-surface border border-light-outline-variant rounded-2xl overflow-hidden shadow-sm">
            <div className="h-1 w-full bg-gradient-to-r from-brand-peach via-brand-sky to-light-primary" />
            <div className="p-6 space-y-5">
              <div className="flex rounded-full bg-light-surface-container p-1">
                <button
                  type="button"
                  onClick={() => {
                    setAuthMode("login");
                    setAuthError("");
                  }}
                  className={`flex-1 py-1.5 rounded-full text-xs font-semibold transition ${
                    authMode === "login"
                      ? "bg-light-secondary text-light-on-secondary"
                      : "text-light-on-surface-variant"
                  }`}
                >
                  Sign In
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setAuthMode("register");
                    setAuthError("");
                  }}
                  className={`flex-1 py-1.5 rounded-full text-xs font-semibold transition ${
                    authMode === "register"
                      ? "bg-light-secondary text-light-on-secondary"
                      : "text-light-on-surface-variant"
                  }`}
                >
                  Create Account
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setAuthMode("reset");
                    setAuthError("");
                  }}
                  className={`flex-1 py-1.5 rounded-full text-xs font-semibold transition ${
                    authMode === "reset"
                      ? "bg-light-secondary text-light-on-secondary"
                      : "text-light-on-surface-variant"
                  }`}
                >
                  Reset
                </button>
              </div>

              {authMsg && (
                <div className="text-xs text-emerald-800 bg-emerald-50 border border-emerald-200 rounded-lg px-3 py-2">
                  {authMsg}
                </div>
              )}

              <form onSubmit={handleAuth} className="space-y-3">
                <div>
                  <label className="block text-[11px] font-semibold text-light-on-surface-variant mb-1">
                    Email or Phone
                  </label>
                  <input
                    className="input-field w-full"
                    type="text"
                    placeholder="you@example.com"
                    value={loginId}
                    onChange={(e) => setLoginId(e.target.value)}
                    required
                  />
                </div>
                {authMode === "reset" && (
                  <div>
                    <label className="block text-[11px] font-semibold text-light-on-surface-variant mb-1">
                      One-time Recovery Code
                    </label>
                    <input
                      className="input-field w-full font-mono text-xs"
                      type="text"
                      placeholder="ABCD-1234"
                      value={resetCode}
                      onChange={(e) => setResetCode(e.target.value)}
                      required
                    />
                  </div>
                )}
                {authMode === "register" && (
                  <>
                    <div>
                      <label className="block text-[11px] font-semibold text-light-on-surface-variant mb-1">
                        Display Name (optional)
                      </label>
                      <input
                        className="input-field w-full"
                        type="text"
                        placeholder="Your name"
                        value={displayName}
                        onChange={(e) => setDisplayName(e.target.value)}
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] font-semibold text-light-on-surface-variant mb-1">
                        Preferred Language
                      </label>
                      <select
                        className="input-field w-full"
                        value={prefLang}
                        onChange={(e) => setPrefLang(e.target.value)}
                      >
                        <option value="en">English</option>
                        <option value="te">Telugu (తెలుగు)</option>
                        <option value="hi">Hindi (हिन्दी)</option>
                      </select>
                    </div>
                  </>
                )}
                <div>
                  <label className="block text-[11px] font-semibold text-light-on-surface-variant mb-1">
                    Password {authMode === "register" ? "(min 12 characters)" : ""}
                  </label>
                  <input
                    className="input-field w-full"
                    type="password"
                    minLength={authMode === "register" ? 12 : undefined}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    required
                  />
                </div>
                {authError && (
                  <div className="text-xs text-p1-text bg-p1-bg border border-p1-border rounded-lg px-3 py-2">
                    {authError}
                  </div>
                )}
                <button
                  type="submit"
                  disabled={authLoading}
                  className="btn-primary w-full justify-center py-2.5 text-xs"
                >
                  {authLoading ? "Please wait..." : authMode === "register" ? "Create Citizen Account" : "Sign In"}
                </button>
              </form>
              <p className="text-[11px] text-light-on-surface-variant text-center">
                Separate from municipal staff accounts. Staff can{" "}
                <Link to="/live-ops" className="underline text-light-primary font-medium">
                  open the operations console
                </Link>
                .
              </p>
            </div>
          </div>
        ) : (
          /* Signed-In Citizen Portal */
          <div className="space-y-5">
            {/* Tab Navigation */}
            <nav className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => setTab("submit")}
                className={`inline-flex items-center gap-1.5 px-4 py-2 rounded-full text-xs font-semibold transition ${
                  tab === "submit"
                    ? "bg-light-secondary text-light-on-secondary"
                    : "bg-light-surface border border-light-outline-variant text-light-on-surface-variant hover:text-light-on-surface"
                }`}
              >
                <PlusCircle className="w-3.5 h-3.5" />
                Raise Complaint
              </button>
              <button
                type="button"
                onClick={() => setTab("complaints")}
                className={`inline-flex items-center gap-1.5 px-4 py-2 rounded-full text-xs font-semibold transition ${
                  tab === "complaints"
                    ? "bg-light-secondary text-light-on-secondary"
                    : "bg-light-surface border border-light-outline-variant text-light-on-surface-variant hover:text-light-on-surface"
                }`}
              >
                <MapPin className="w-3.5 h-3.5" />
                My Complaints
              </button>
              <button
                type="button"
                onClick={() => setTab("notifications")}
                className={`inline-flex items-center gap-1.5 px-4 py-2 rounded-full text-xs font-semibold transition ${
                  tab === "notifications"
                    ? "bg-light-secondary text-light-on-secondary"
                    : "bg-light-surface border border-light-outline-variant text-light-on-surface-variant hover:text-light-on-surface"
                }`}
              >
                <Bell className="w-3.5 h-3.5" />
                Notifications
                {unreadCount > 0 && (
                  <span className="ml-1 px-1.5 py-0.5 rounded-full bg-light-primary text-white text-[10px]">
                    {unreadCount}
                  </span>
                )}
              </button>
              <button
                type="button"
                onClick={() => setTab("profile")}
                className={`inline-flex items-center gap-1.5 px-4 py-2 rounded-full text-xs font-semibold transition ${
                  tab === "profile"
                    ? "bg-light-secondary text-light-on-secondary"
                    : "bg-light-surface border border-light-outline-variant text-light-on-surface-variant hover:text-light-on-surface"
                }`}
              >
                <User className="w-3.5 h-3.5" />
                Profile &amp; Privacy
              </button>
            </nav>

            {/* Raise Complaint */}
            {tab === "submit" && (
              <section className="bg-light-surface border border-light-outline-variant rounded-2xl p-6 space-y-4">
                <div>
                  <h2 className="font-headline font-semibold text-lg text-light-on-surface">
                    Report a civic issue
                  </h2>
                  <p className="text-xs text-light-on-surface-variant">
                    Write in English, Telugu, Hindi, or mixed text. You&apos;ll receive a tracking
                    code immediately and in-app updates as staff respond.
                  </p>
                </div>

                {lastSubmitted && (
                  <div className="bg-emerald-50 border border-emerald-200 rounded-xl p-4 flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <div className="text-xs font-semibold text-emerald-800">
                        Complaint submitted successfully!
                      </div>
                      <div className="text-xs text-emerald-700 mt-0.5">
                        Tracking code:{" "}
                        <span className="font-mono font-bold text-sm">
                          {lastSubmitted.tracking_code}
                        </span>
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => setTab("complaints")}
                      className="rounded-full bg-emerald-700 text-white px-3.5 py-1.5 text-xs font-semibold hover:bg-emerald-800"
                    >
                      Track status
                    </button>
                  </div>
                )}

                <form onSubmit={handleSubmitComplaint} className="space-y-4">
                  <div>
                    <label className="block text-[11px] font-semibold text-light-on-surface-variant mb-1">
                      Describe the issue (10–2000 characters)
                    </label>
                    <textarea
                      className="input-field w-full min-h-[110px]"
                      minLength={10}
                      maxLength={2000}
                      placeholder="Example: Broken water pipe flooding the lane outside the main gate..."
                      value={text}
                      onChange={(e) => setText(e.target.value)}
                      required
                    />
                  </div>
                  <div className="grid sm:grid-cols-3 gap-3">
                    <div>
                      <label className="block text-[11px] font-semibold text-light-on-surface-variant mb-1">
                        Latitude
                      </label>
                      <input
                        className="input-field w-full font-mono text-xs"
                        type="number"
                        step="any"
                        value={latitude}
                        onChange={(e) => setLatitude(e.target.value)}
                        required
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] font-semibold text-light-on-surface-variant mb-1">
                        Longitude
                      </label>
                      <input
                        className="input-field w-full font-mono text-xs"
                        type="number"
                        step="any"
                        value={longitude}
                        onChange={(e) => setLongitude(e.target.value)}
                        required
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] font-semibold text-light-on-surface-variant mb-1">
                        Language
                      </label>
                      <select
                        className="input-field w-full"
                        value={languageHint}
                        onChange={(e) => setLanguageHint(e.target.value)}
                      >
                        <option value="en">English</option>
                        <option value="te">Telugu (తెలుగు)</option>
                        <option value="hi">Hindi (हिन्दी)</option>
                      </select>
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-3">
                    <button
                      type="button"
                      onClick={useMyLocation}
                      disabled={locLoading}
                      className="btn-ghost text-xs"
                    >
                      <MapPin className="w-3.5 h-3.5" />
                      {locLoading ? "Locating..." : "Use my location"}
                    </button>
                    <button
                      type="submit"
                      disabled={submitLoading}
                      className="btn-primary px-5 py-2 text-xs"
                    >
                      {submitLoading ? (
                        <>
                          <Loader2 className="w-3.5 h-3.5 animate-spin" />
                          Submitting...
                        </>
                      ) : (
                        "Submit Complaint"
                      )}
                    </button>
                  </div>
                  {submitError && (
                    <div className="text-xs text-p1-text bg-p1-bg border border-p1-border rounded-lg px-3 py-2">
                      {submitError}
                    </div>
                  )}
                </form>
              </section>
            )}

            {/* My Complaints */}
            {tab === "complaints" && (
              <section className="space-y-3">
                <div className="flex items-center justify-between">
                  <h2 className="font-headline font-semibold text-lg text-light-on-surface">
                    My Complaints &amp; Tracking
                  </h2>
                  <button
                    type="button"
                    onClick={() => void loadComplaints()}
                    className="btn-ghost text-xs"
                  >
                    Refresh
                  </button>
                </div>
                {dataError && (
                  <div className="text-xs text-p1-text bg-p1-bg border border-p1-border rounded-lg px-3 py-2">
                    {dataError}
                  </div>
                )}
                {dataLoading ? (
                  <div className="bg-light-surface border border-light-outline-variant rounded-2xl p-8 text-center text-xs text-light-on-surface-variant">
                    Loading complaints...
                  </div>
                ) : complaints.length === 0 ? (
                  <div className="bg-light-surface border border-light-outline-variant rounded-2xl p-8 text-center space-y-2">
                    <p className="text-sm font-medium text-light-on-surface">
                      No complaints submitted yet.
                    </p>
                    <button
                      type="button"
                      onClick={() => setTab("submit")}
                      className="btn-primary text-xs"
                    >
                      Raise your first complaint
                    </button>
                  </div>
                ) : (
                  complaints.map((c) => {
                    const isOpen = expandedId === c.id;
                    const detail = expandedDetail[c.id];
                    return (
                      <div
                        key={c.id}
                        className="bg-light-surface border border-light-outline-variant rounded-2xl overflow-hidden"
                      >
                        <button
                          type="button"
                          onClick={() => void toggleExpand(c.id)}
                          className="w-full p-4 flex flex-wrap items-center justify-between gap-3 text-left hover:bg-light-surface-container-low"
                        >
                          <div className="space-y-1">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="font-mono text-xs font-bold text-light-on-surface">
                                {c.tracking_code}
                              </span>
                              <span
                                className={`px-2 py-0.5 rounded-full text-[11px] font-semibold border ${stageBadgeClasses(
                                  c.stage,
                                )}`}
                              >
                                {c.stage}
                              </span>
                              {c.department && (
                                <span className="text-[11px] text-light-on-surface-variant capitalize">
                                  {c.department.replace(/_/g, " ")}
                                </span>
                              )}
                            </div>
                            <div className="text-[11px] text-light-on-surface-variant">
                              Submitted {new Date(c.created_at).toLocaleString()}
                              {c.eta_at ? ` • ETA ${new Date(c.eta_at).toLocaleString()}` : ""}
                            </div>
                          </div>
                          {isOpen ? (
                            <ChevronUp className="w-4 h-4 text-light-on-surface-variant" />
                          ) : (
                            <ChevronDown className="w-4 h-4 text-light-on-surface-variant" />
                          )}
                        </button>
                        {isOpen && (
                          <div className="px-4 pb-4 pt-2 border-t border-light-outline-variant space-y-3 text-xs">
                            {detail?.text && (
                              <p className="text-light-on-surface bg-light-surface-container-low rounded-xl p-3">
                                {detail.text}
                              </p>
                            )}
                            {c.resolution_note && (
                              <div className="bg-emerald-50 border border-emerald-200 text-emerald-800 rounded-xl p-3">
                                <span className="font-semibold">Resolution note:</span>{" "}
                                {c.resolution_note}
                              </div>
                            )}
                            <div>
                              <div className="font-semibold text-[11px] uppercase tracking-wider text-light-on-surface-variant mb-2">
                                Status Timeline
                              </div>
                              {detail?.timeline && detail.timeline.length > 0 ? (
                                <ol className="space-y-2 border-l-2 border-light-outline-variant pl-3">
                                  {detail.timeline.map((ev, idx) => (
                                    <li key={idx} className="space-y-0.5">
                                      <div className="font-semibold text-light-on-surface">
                                        {ev.stage}
                                        {ev.created_at && (
                                          <span className="font-normal text-light-on-surface-variant ml-2">
                                            {new Date(ev.created_at).toLocaleString()}
                                          </span>
                                        )}
                                      </div>
                                      {ev.note && (
                                        <div className="text-light-on-surface-variant">{ev.note}</div>
                                      )}
                                    </li>
                                  ))}
                                </ol>
                              ) : (
                                <p className="text-light-on-surface-variant">
                                  Current stage: <strong>{c.stage}</strong>. Further updates will
                                  appear here as municipal staff process your complaint.
                                </p>
                              )}
                            </div>

                            {/* Citizen follow-up actions */}
                            <div className="pt-2 border-t border-light-outline-variant space-y-2">
                              <div className="flex flex-wrap gap-2">
                                <input
                                  className="input-field text-xs py-1.5 flex-1 min-w-[180px]"
                                  placeholder="Add a note or follow-up comment..."
                                  value={commentText[c.id] || ""}
                                  onChange={(e) =>
                                    setCommentText((prev) => ({ ...prev, [c.id]: e.target.value }))
                                  }
                                />
                                <button
                                  type="button"
                                  onClick={() => void complaintAction(c.id, "comment")}
                                  className="btn-ghost text-xs"
                                >
                                  Comment
                                </button>
                                {c.incident_status === "resolved" && (
                                  <>
                                    <button
                                      type="button"
                                      onClick={() => void complaintAction(c.id, "confirm")}
                                      className="rounded-full bg-emerald-600 text-white px-3 py-1.5 text-xs font-semibold hover:bg-emerald-700"
                                    >
                                      Confirm resolved
                                    </button>
                                    <button
                                      type="button"
                                      onClick={() => void complaintAction(c.id, "reopen")}
                                      className="rounded-full bg-amber-50 border border-amber-300 text-amber-800 px-3 py-1.5 text-xs font-semibold hover:bg-amber-100"
                                    >
                                      Still not resolved
                                    </button>
                                  </>
                                )}
                                {(!c.incident_status ||
                                  ["open", "new", "in_review"].includes(c.incident_status)) && (
                                  <button
                                    type="button"
                                    onClick={() => void complaintAction(c.id, "withdraw")}
                                    className="rounded-full bg-red-50 border border-red-200 text-red-700 px-3 py-1.5 text-xs font-semibold hover:bg-red-100"
                                  >
                                    Withdraw
                                  </button>
                                )}
                              </div>
                              {actionMsg[c.id] && (
                                <div className="text-[11px] font-medium text-light-primary">
                                  {actionMsg[c.id]}
                                </div>
                              )}
                            </div>
                          </div>
                        )}
                      </div>
                    );
                  })
                )}
              </section>
            )}

            {/* In-App Notifications */}
            {tab === "notifications" && (
              <section className="space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <h2 className="font-headline font-semibold text-lg text-light-on-surface">
                    In-App Notifications
                  </h2>
                  <button
                    type="button"
                    onClick={() => void markAllRead()}
                    disabled={unreadCount === 0}
                    className="btn-ghost text-xs disabled:opacity-50"
                  >
                    <CheckCheck className="w-3.5 h-3.5" />
                    Mark all read
                  </button>
                </div>
                {notifications.length === 0 ? (
                  <div className="bg-light-surface border border-light-outline-variant rounded-2xl p-8 text-center text-xs text-light-on-surface-variant">
                    No notifications yet.
                  </div>
                ) : (
                  <div className="bg-light-surface border border-light-outline-variant rounded-2xl divide-y divide-light-outline-variant">
                    {notifications.map((n) => (
                      <div
                        key={n.id}
                        className={`p-4 flex items-start justify-between gap-3 ${
                          n.read_at ? "opacity-75" : "bg-light-primary-container/20"
                        }`}
                      >
                        <div className="space-y-0.5 text-xs">
                          <div className="font-medium text-light-on-surface">
                            {notificationMessage(n)}
                          </div>
                          <div className="text-[11px] text-light-on-surface-variant">
                            {new Date(n.created_at).toLocaleString()}
                          </div>
                        </div>
                        {!n.read_at && (
                          <button
                            type="button"
                            onClick={() => void markRead(n.id)}
                            className="shrink-0 text-[11px] font-semibold text-light-primary hover:underline"
                          >
                            Mark read
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </section>
            )}

            {/* Profile & Privacy */}
            {tab === "profile" && (
              <section className="grid md:grid-cols-2 gap-4">
                <div className="bg-light-surface border border-light-outline-variant rounded-2xl p-5 space-y-3">
                  <h2 className="font-headline font-semibold text-base text-light-on-surface">
                    Account Details
                  </h2>
                  <div className="text-xs space-y-1.5 text-light-on-surface-variant">
                    <div>
                      <span className="font-semibold text-light-on-surface">Login ID:</span>{" "}
                      <span className="font-mono">{profile?.login_id || meta.loginId}</span>
                    </div>
                    <div>
                      <span className="font-semibold text-light-on-surface">Display Name:</span>{" "}
                      {profile?.display_name || "—"}
                    </div>
                    <div>
                      <span className="font-semibold text-light-on-surface">Preferred Language:</span>{" "}
                      {profile?.preferred_language || "en"}
                    </div>
                  </div>
                  <button type="button" onClick={() => void handleExport()} className="btn-ghost text-xs">
                    <Download className="w-3.5 h-3.5" />
                    Export My Data (JSON)
                  </button>
                  <form onSubmit={handleChangePassword} className="pt-3 border-t border-light-outline-variant space-y-2">
                    <div className="text-xs font-semibold text-light-on-surface">Change password</div>
                    <input
                      type="password"
                      className="input-field w-full text-xs"
                      placeholder="Current password"
                      value={curPw}
                      onChange={(e) => setCurPw(e.target.value)}
                      required
                    />
                    <input
                      type="password"
                      minLength={10}
                      className="input-field w-full text-xs"
                      placeholder="New password (min 10)"
                      value={newPw}
                      onChange={(e) => setNewPw(e.target.value)}
                      required
                    />
                    <button type="submit" className="btn-primary text-xs px-4 py-1.5">
                      Update password
                    </button>
                    {pwMsg && <div className="text-[11px] text-light-primary">{pwMsg}</div>}
                  </form>
                </div>

                <div className="bg-light-surface border border-p1-border rounded-2xl p-5 space-y-3">
                  <h2 className="font-headline font-semibold text-base text-p1-text flex items-center gap-1.5">
                    <Trash2 className="w-4 h-4" />
                    Delete Account
                  </h2>
                  <p className="text-xs text-light-on-surface-variant">
                    This permanently deletes your citizen account, notifications, and personal
                    complaint links. Enter your password to confirm.
                  </p>
                  <form onSubmit={handleDeleteAccount} className="space-y-2.5">
                    <input
                      type="password"
                      className="input-field w-full"
                      placeholder="Confirm password"
                      value={deletePassword}
                      onChange={(e) => setDeletePassword(e.target.value)}
                      required
                    />
                    {deleteError && <div className="text-xs text-p1-text">{deleteError}</div>}
                    <button
                      type="submit"
                      disabled={deleteLoading}
                      className="rounded-full bg-red-600 text-white px-4 py-2 text-xs font-semibold hover:bg-red-700 disabled:opacity-50"
                    >
                      {deleteLoading ? "Deleting..." : "Permanently Delete Account"}
                    </button>
                  </form>
                </div>
              </section>
            )}
          </div>
        )}
      </main>
    </div>
  );
}
