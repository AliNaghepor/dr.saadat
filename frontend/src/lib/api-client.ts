import type { ApiErrorEnvelope, ApiRequestOptions, Appointment, AppointmentCreateInput, AuthenticatedUser, Doctor, LoginResponse, PaginatedResponse, Patient, PatientCreateInput } from "../types/api";

const API_BASE_URL = (import.meta.env?.VITE_API_BASE_URL ?? "").replace(/\/$/, "");
let csrfToken: string | null = null;

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: ApiErrorEnvelope["error"]["details"];
  constructor(status: number, payload: ApiErrorEnvelope["error"]) {
    super(payload.message); this.name = "ApiError"; this.status = status; this.code = payload.code;
    this.details = payload.details ?? [];
  }
}

async function ensureCsrfToken(): Promise<string> {
  if (csrfToken) return csrfToken;
  const response = await fetch(`${API_BASE_URL}/api/v1/auth/csrf/`, { credentials: "include", headers: { Accept: "application/json" } });
  if (!response.ok) throw new Error("دریافت توکن امنیتی از سرور ناموفق بود.");
  const payload = await response.json() as { csrf_token: string };
  csrfToken = payload.csrf_token;
  if (!csrfToken) throw new Error("توکن امنیتی در پاسخ سرور وجود ندارد.");
  return csrfToken;
}

export async function apiRequest<T>(path: string, options: ApiRequestOptions = {}): Promise<T> {
  const method = (options.method ?? "GET").toUpperCase();
  const headers = new Headers(options.headers);
  headers.set("Accept", "application/json");
  if (options.body !== undefined) headers.set("Content-Type", "application/json");
  if (!["GET", "HEAD", "OPTIONS", "TRACE"].includes(method)) headers.set("X-CSRFToken", await ensureCsrfToken());
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options, method, headers, credentials: "include",
    body: options.body === undefined ? undefined : JSON.stringify(options.body)
  });
  if (response.status === 204) return undefined as T;
  const contentType = response.headers.get("content-type") ?? "";
  const payload: unknown = contentType.includes("application/json") ? await response.json() : null;
  if (!response.ok) {
    const envelope = payload as ApiErrorEnvelope | null;
    if (response.status === 403) csrfToken = null;
    if (envelope?.error) throw new ApiError(response.status, envelope.error);
    throw new Error(`درخواست با خطای HTTP ${response.status} مواجه شد.`);
  }
  return payload as T;
}

function queryString(params: object): string {
  const query = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => { if ((typeof value === "string" && value !== "") || typeof value === "number") query.set(key, String(value)); });
  const value = query.toString(); return value ? `?${value}` : "";
}

export const api = {
  csrf: () => ensureCsrfToken(),
  login: async (username: string, password: string) => {
    const result = await apiRequest<LoginResponse>("/api/v1/auth/login/", { method: "POST", body: { username, password } });
    csrfToken = result.csrf_token; return result;
  },
  logout: async () => { try { await apiRequest<void>("/api/v1/auth/logout/", { method: "POST" }); } finally { csrfToken = null; } },
  me: () => apiRequest<AuthenticatedUser>("/api/v1/auth/me/"),
  permissions: () => apiRequest<{ permissions: string[] }>("/api/v1/auth/permissions/"),
  patients: (params: { q?: string; page?: number; page_size?: number } = {}) =>
    apiRequest<PaginatedResponse<Patient>>(`/api/v1/patients/${queryString(params)}`),
  patient: (id: string) => apiRequest<Patient>(`/api/v1/patients/${id}/`),
  createPatient: (input: PatientCreateInput) =>
    apiRequest<{ id: string; file_number: string }>("/api/v1/patients/", { method: "POST", body: input }),
  doctors: (params: { page?: number; page_size?: number } = {}) =>
    apiRequest<PaginatedResponse<Doctor>>(`/api/v1/doctors/${queryString(params)}`),
  appointments: (params: { date?: string; doctor_id?: string; patient_id?: string; page?: number; page_size?: number } = {}) =>
    apiRequest<PaginatedResponse<Appointment>>(`/api/v1/appointments/${queryString(params)}`),
  createAppointment: (input: AppointmentCreateInput) =>
    apiRequest<Appointment>("/api/v1/appointments/", { method: "POST", body: input })
};
