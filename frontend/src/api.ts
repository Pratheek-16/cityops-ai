const API_BASE = import.meta.env.VITE_API_BASE || "http://localhost:8000";

export function getToken(): string | null {
  return localStorage.getItem("cityops_token");
}

export function setAuth(token: string, role: string, email: string): void {
  localStorage.setItem("cityops_token", token);
  localStorage.setItem("cityops_role", role);
  localStorage.setItem("cityops_email", email);
}

export function getAuthMeta(): { role: string; email: string } {
  return {
    role: localStorage.getItem("cityops_role") || "Viewer",
    email: localStorage.getItem("cityops_email") || "anonymous",
  };
}

export function clearAuth(): void {
  localStorage.removeItem("cityops_token");
  localStorage.removeItem("cityops_role");
  localStorage.removeItem("cityops_email");
}

export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getToken();
  const isFormData = typeof FormData !== "undefined" && init.body instanceof FormData;
  const headers: Record<string, string> = {
    ...(!isFormData ? { "Content-Type": "application/json" } : {}),
    ...(init.headers as Record<string, string> | undefined),
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  const resp = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (resp.status === 401 && path !== "/auth/login") {
    clearAuth();
    window.dispatchEvent(new Event("cityops:auth-expired"));
    throw new Error("Session expired — please click Sign In again.");
  }
  if (!resp.ok) {
    throw new Error(`API ${resp.status}: ${await resp.text()}`);
  }
  return resp.json() as Promise<T>;
}

export async function fetchWebSocketTicket(audience: "staff" | "citizen" = "staff"): Promise<string> {
  const res = await apiFetch<{ ticket: string }>("/auth/ws-ticket", {
    method: "POST",
    body: JSON.stringify({ audience }),
  });
  return res.ticket;
}

export function buildWebSocketUrl(ticket: string): string {
  const base = API_BASE.startsWith("http")
    ? API_BASE
    : `${window.location.origin}${API_BASE.startsWith("/") ? "" : "/"}${API_BASE}`;
  const wsBase = base.replace(/^http/, "ws").replace(/\/+$/, "");
  return `${wsBase}/ws/live?ticket=${encodeURIComponent(ticket)}`;
}

export const WS_URL = API_BASE.replace(/^http/, "ws") + "/ws/live";
export const API_ROOT = API_BASE;
