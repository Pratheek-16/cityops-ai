const API_BASE = import.meta.env.VITE_API_BASE || "/api";

const TOKEN_KEY = "cityops_citizen_token";
const LOGIN_KEY = "cityops_citizen_login";
const NAME_KEY = "cityops_citizen_name";

export function getCitizenToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setCitizenAuth(token: string, loginId: string, displayName?: string | null) {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(LOGIN_KEY, loginId);
  if (displayName) {
    localStorage.setItem(NAME_KEY, displayName);
  } else {
    localStorage.removeItem(NAME_KEY);
  }
}

export function clearCitizenAuth() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(LOGIN_KEY);
  localStorage.removeItem(NAME_KEY);
}

export function getCitizenMeta() {
  return {
    loginId: localStorage.getItem(LOGIN_KEY) || "",
    displayName: localStorage.getItem(NAME_KEY) || "",
  };
}

export async function citizenFetch<T = unknown>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const token = getCitizenToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...((options.headers as Record<string, string>) || {}),
  };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }
  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (res.status === 401 && path !== "/citizen/login" && path !== "/citizen/register") {
    clearCitizenAuth();
    window.dispatchEvent(new CustomEvent("cityops:citizen-auth-expired"));
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || "Session expired. Please sign in again.");
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || `Request failed (${res.status})`);
  }
  return res.json() as Promise<T>;
}
