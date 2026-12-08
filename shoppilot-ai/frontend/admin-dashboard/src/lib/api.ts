/**
 * Backend API client (transport only — no business logic in Next.js).
 * Attaches the CSRF header for mutations; cookies flow automatically.
 */

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(message: string, status: number, code = "api_error") {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

export interface ApiErrorBody {
  error: { code: string; message: string; details?: { flags?: string[] } | null };
}

function getCookie(name: string): string | null {
  const match = document.cookie.match(new RegExp(`(?:^|; )${name}=([^;]*)`));
  return match ? decodeURIComponent(match[1]) : null;
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const method = (init?.method ?? "GET").toUpperCase();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...((init?.headers as Record<string, string>) ?? {}),
  };
  if (method !== "GET" && method !== "HEAD") {
    const csrf = getCookie("shoppilot_csrf");
    if (csrf) headers["X-CSRF-Token"] = csrf;
  }
  const response = await fetch(`${API_URL}${apiPath(path)}`, {
    ...init,
    headers,
    credentials: "include",
  });
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    let code = "api_error";
    try {
      const body = (await response.json()) as ApiErrorBody;
      if (body?.error?.message) message = body.error.message;
      if (body?.error?.code) code = body.error.code;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(message, response.status, code);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export function upload<T>(path: string, file: File): Promise<T> {
  const form = new FormData();
  form.append("file", file);
  const csrf = getCookie("shoppilot_csrf");
  return request<T>(path, {
    method: "PUT",
    body: form,
    headers: csrf ? { "X-CSRF-Token": csrf } : {},
  });
}

/** Turn a backend-relative asset path (e.g. a tenant logo URL) into a fetchable URL. */
export function absoluteUrl(path: string): string {
  if (path.startsWith("http://") || path.startsWith("https://")) return path;
  return `${API_URL}${path.startsWith("/") ? "" : "/"}${path}`;
}

function apiPath(path: string): string {
  // Callers use API-relative paths ("/auth/login"); "/api/..." paths are
  // already fully qualified (e.g. the public health endpoint).
  return path.startsWith("/api/") ? path : `/api/v1${path}`;
}

export interface UserOut {
  id: string;
  email: string;
  full_name?: string;
  is_active: boolean;
  is_platform_admin: boolean;
  tenant_id: string | null;
  roles: string[];
  last_login_at: string | null;
}

export interface HealthOut {
  status: string;
  version: string;
}

export interface TenantOut {
  id: string;
  name: string;
  slug: string;
  is_active: boolean;
  logo_url: string | null;
}

export const api = {
  tenant: (tenantId: string) => request<TenantOut>(`/tenants/${tenantId}`),
  health: () => request<HealthOut>("/api/health"),
  login: (email: string, password: string) =>
    request<UserOut>("/auth/login", { method: "POST", body: JSON.stringify({ email, password }) }),
  logout: () => request<void>("/auth/logout", { method: "POST" }),
  me: () => request<UserOut>("/auth/me"),
  changePassword: (current_password: string, new_password: string) =>
    request<void>("/auth/password", {
      method: "POST",
      body: JSON.stringify({ current_password, new_password }),
    }),
};
