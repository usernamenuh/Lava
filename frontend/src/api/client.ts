import axios, { AxiosError } from "axios";
import type { ZodType } from "zod";
import {
  alertsSchema,
  disasterSchema,
  gatewaySchema,
  healthSchema,
  loginSchema,
  meSchema,
  overviewSchema,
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
  opts: { signal?: AbortSignal; body?: unknown; protected?: boolean } = {},
) {
  const token = opts.protected ? accessToken : undefined;
  try {
    const { data } = await http.request<unknown>({
      url: path,
      method: opts.body === undefined ? "GET" : "POST",
      data: opts.body,
      signal: opts.signal,
      headers: token ? { Authorization: `Bearer ${token}` } : undefined,
    });
    const parsed = schema.safeParse(data);
    if (!parsed.success) throw new ApiError("invalid", messages.invalid);
    return parsed.data;
  } catch (error) {
    if (!(error instanceof AxiosError) || axios.isCancel(error)) throw error;
    const status = error.response?.status;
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
                  : status === 422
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
      loginFailure ? "Email atau kata sandi salah." : messages[kind],
    );
  }
}

export const endpoints = {
  login: "/api/v1/auth/login",
  me: "/api/v1/auth/me",
  overview: "/api/v1/admin/overview",
  disaster: "/api/v1/admin/disasters/summary",
  alerts: "/api/v1/admin/alerts",
  gateway: "/api/v1/admin/whatsapp/status",
  health: "/health",
} as const;

export const api = {
  login: (body: { email: string; password: string }, signal?: AbortSignal) =>
    request(endpoints.login, loginSchema, { body, signal }),
  me: (signal?: AbortSignal) =>
    request(endpoints.me, meSchema, { signal, protected: true }),
  overview: (signal?: AbortSignal) =>
    request(endpoints.overview, overviewSchema, { signal, protected: true }),
  disaster: (signal?: AbortSignal) =>
    request(endpoints.disaster, disasterSchema, { signal, protected: true }),
  alerts: (signal?: AbortSignal) =>
    request(endpoints.alerts, alertsSchema, { signal, protected: true }),
  gateway: (signal?: AbortSignal) =>
    request(endpoints.gateway, gatewaySchema, { signal, protected: true }),
  health: (signal?: AbortSignal) =>
    request(endpoints.health, healthSchema, { signal }),
};
