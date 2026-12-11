import axios, { AxiosError } from "axios";
import type { ZodType } from "zod";
import {
  aiProvidersDashboardSchema,
  aiProviderTestResponseSchema,
  aiProviderUpdateResponseSchema,
  alertsSchema,
  citizenReportsSchema,
  deleteCitizenReportSchema,
  deleteSubscriberSchema,
  disasterSchema,
  gatewaySchema,
  healthSchema,
  loginSchema,
  meSchema,
  overviewSchema,
  subscribersSchema,
  triggerAlertResponseSchema,
  updateCitizenReportResponseSchema,
} from "./contracts";

export type ApiFailure =
  | "offline"
  | "timeout"
  | "forbidden"
  | "unauthorized"
  | "rate_limited"
  | "invalid"
  | "network"
  | "server";

export class ApiError extends Error {
  readonly kind: ApiFailure;

  constructor(kind: ApiFailure, message: string) {
    super(message);
    this.name = "ApiError";
    this.kind = kind;
  }
}

export const messages: Record<ApiFailure, string> = {
  offline: "Perangkat sedang offline.",
  timeout: "Backend membutuhkan waktu terlalu lama untuk merespons.",
  forbidden: "Akun ini tidak memiliki akses admin.",
  unauthorized: "Sesi berakhir. Silakan masuk kembali.",
  rate_limited:
    "Terlalu banyak percobaan. Tunggu sebentar sebelum mencoba lagi.",
  invalid: "Format data dari backend belum dapat dibaca.",
  network: "Backend LAVA belum dapat dijangkau.",
  server: "Backend belum dapat memproses permintaan.",
};

let accessToken: string | undefined;
let onSessionError: ((kind: "unauthorized" | "forbidden") => void) | undefined;

export function setApiSession(
  token: string | undefined,
  onError?: typeof onSessionError,
) {
  accessToken = token;
  onSessionError = onError;
}

export const http = axios.create({
  baseURL: "/",
  timeout: 12_000,
  headers: { Accept: "application/json" },
});

async function request<T>(
  path: string,
  schema: ZodType<T>,
  opts: {
    signal?: AbortSignal;
    body?: unknown;
    method?: "GET" | "POST" | "PUT" | "DELETE";
    protected?: boolean;
    timeout?: number;
  } = {},
) {
  const token = opts.protected ? accessToken : undefined;
  try {
    const { data } = await http.request<unknown>({
      url: path,
      method: opts.method ?? (opts.body === undefined ? "GET" : "POST"),
      data: opts.body,
      signal: opts.signal,
      timeout: opts.timeout,
      headers: token ? { Authorization: `Bearer ${token}` } : undefined,
    });
    const parsed = schema.safeParse(data);
    if (!parsed.success) throw new ApiError("invalid", messages.invalid);
    return parsed.data;
  } catch (error) {
    if (!(error instanceof AxiosError) || axios.isCancel(error)) throw error;
    const status = error.response?.status;
    const serverDetail =
      typeof (error.response?.data as { detail?: unknown } | undefined)
        ?.detail === "string"
        ? (error.response?.data as { detail: string }).detail
        : undefined;
    const kind =
      status === 401
        ? "unauthorized"
        : status === 403
          ? "forbidden"
          : status === 429
            ? "rate_limited"
            : error.code === "ECONNABORTED" || error.code === "ETIMEDOUT"
              ? "timeout"
              : typeof navigator !== "undefined" && !navigator.onLine
                ? "offline"
                : status === 502 || status === 503 || !error.response
                  ? "network"
                  : status === 400 || status === 422
                    ? "invalid"
                    : "server";
    if (
      token &&
      token === accessToken &&
      (kind === "unauthorized" || kind === "forbidden")
    )
      onSessionError?.(kind);
    const loginFailure =
      path.endsWith("/auth/login") && kind === "unauthorized";
    throw new ApiError(
      kind,
      loginFailure
        ? "Email atau kata sandi salah."
        : status === 400 && serverDetail
          ? serverDetail
          : messages[kind],
    );
  }
}

export const endpoints = {
  login: "/api/v1/auth/login",
  me: "/api/v1/auth/me",
  overview: "/api/v1/admin/overview",
  disaster: "/api/v1/admin/disasters/summary",
  subscribers: "/api/v1/admin/subscribers",
  alerts: "/api/v1/admin/alerts",
  triggerAlert: "/api/v1/admin/alerts/trigger",
  gateway: "/api/v1/admin/whatsapp/status",
  aiProviders: "/api/v1/admin/ai/providers",
  reports: "/api/v1/admin/reports",
  health: "/health",
} as const;

export type TriggerAlertPayload = {
  disaster_type: string;
  title: string;
  severity: string;
  summary: string;
  recommendation?: string;
  latitude?: number;
  longitude?: number;
  radius_km: number;
  affected_regency?: string;
  affected_province?: string;
  volcano_code?: string;
  volcano_name?: string;
  source?: string;
  is_simulation: boolean;
  broadcast_all: boolean;
  dry_run: boolean;
};

export const api = {
  login: (body: { email: string; password: string }, signal?: AbortSignal) =>
    request(endpoints.login, loginSchema, { body, signal }),
  me: (signal?: AbortSignal) =>
    request(endpoints.me, meSchema, { signal, protected: true }),
  overview: (signal?: AbortSignal) =>
    request(endpoints.overview, overviewSchema, { signal, protected: true }),
  disaster: (signal?: AbortSignal) =>
    request(endpoints.disaster, disasterSchema, { signal, protected: true }),
  subscribers: (signal?: AbortSignal) =>
    request(endpoints.subscribers, subscribersSchema, {
      signal,
      protected: true,
    }),
  deleteSubscriber: (id: string) =>
    request(
      `${endpoints.subscribers}/${encodeURIComponent(id)}`,
      deleteSubscriberSchema,
      { method: "DELETE", protected: true },
    ),
  alerts: (signal?: AbortSignal) =>
    request(endpoints.alerts, alertsSchema, { signal, protected: true }),
  triggerAlert: (body: TriggerAlertPayload) =>
    request(endpoints.triggerAlert, triggerAlertResponseSchema, {
      method: "POST",
      body,
      protected: true,
      timeout: 30_000,
    }),
  gateway: (signal?: AbortSignal) =>
    request(endpoints.gateway, gatewaySchema, { signal, protected: true }),
  aiProviders: (signal?: AbortSignal) =>
    request(endpoints.aiProviders, aiProvidersDashboardSchema, {
      signal,
      protected: true,
    }),
  updateAiProvider: (
    provider: string,
    body: {
      api_key?: string;
      clear_saved_key?: boolean;
      model?: string;
      fallback_model?: string;
      is_primary?: boolean;
      is_enabled?: boolean;
      validate_before_save?: boolean;
    },
  ) =>
    request(
      `${endpoints.aiProviders}/${encodeURIComponent(provider)}`,
      aiProviderUpdateResponseSchema,
      { method: "PUT", body, protected: true, timeout: 20_000 },
    ),
  testAiProvider: (
    provider: string,
    body: { api_key?: string; model?: string } = {},
  ) =>
    request(
      `${endpoints.aiProviders}/${encodeURIComponent(provider)}/test`,
      aiProviderTestResponseSchema,
      { method: "POST", body, protected: true, timeout: 20_000 },
    ),
  reports: (signal?: AbortSignal) =>
    request(endpoints.reports, citizenReportsSchema, {
      signal,
      protected: true,
    }),
  updateReport: (
    id: string,
    body: {
      status?: "new" | "in_progress" | "resolved" | "rejected";
      priority?: "low" | "normal" | "high" | "critical";
      admin_notes?: string;
      notify_reporter?: boolean;
    },
  ) =>
    request(
      `${endpoints.reports}/${encodeURIComponent(id)}`,
      updateCitizenReportResponseSchema,
      { method: "PUT", body, protected: true, timeout: 20_000 },
    ),
  deleteReport: (id: string) =>
    request(
      `${endpoints.reports}/${encodeURIComponent(id)}`,
      deleteCitizenReportSchema,
      { method: "DELETE", protected: true },
    ),
  health: (signal?: AbortSignal) =>
    request(endpoints.health, healthSchema, { signal }),
};
