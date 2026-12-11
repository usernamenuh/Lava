import { isValid, parseISO } from "date-fns";
import type { Alert, DisasterEvent, Gateway } from "./contracts";

export const unavailable = "Belum tersedia";
const dateFormat = new Intl.DateTimeFormat("id-ID", {
  timeZone: "Asia/Jakarta",
  dateStyle: "medium",
  timeStyle: "short",
});
const numberFormat = new Intl.NumberFormat("id-ID");

export const number = (value?: number | null) =>
  value == null ? "—" : numberFormat.format(value);

export function parseServerTime(value: string) {
  const iso = value.replace(" ", "T");
  return parseISO(/(?:Z|[+-]\d{2}:?\d{2})$/i.test(iso) ? iso : `${iso}Z`);
}

export function timestamp(value?: string | number | null) {
  if (!value) return unavailable;
  const date =
    typeof value === "number" ? new Date(value) : parseServerTime(value);
  return isValid(date) ? `${dateFormat.format(date)} WIB` : unavailable;
}

export function eventTime(event: DisasterEvent) {
  if (event.local_datetime)
    return [event.local_datetime, event.time_zone || event.timezone]
      .filter(Boolean)
      .join(" ");
  return event.datetime || unavailable;
}

export function sourceLink(value?: string | null) {
  if (!value) return undefined;
  try {
    const url = new URL(value);
    if (url.protocol === "https:" || url.protocol === "http:") return url.href;
  } catch {
    return undefined;
  }
  return undefined;
}

export function gatewayState(data?: Gateway) {
  if (!data) return { tone: "muted" as const, label: unavailable };
  const state = data.state ?? data.data?.instance?.state ?? data.data?.state;
  if (!data.ok) return { tone: "bad" as const, label: "Tidak terjangkau" };
  if (state === "open" || state === "connected")
    return { tone: "good" as const, label: "Terhubung" };
  if (state === "connecting")
    return { tone: "warn" as const, label: "Menghubungkan" };
  if (state === "close" || state === "closed" || state === "disconnected")
    return { tone: "bad" as const, label: "Terputus" };
  return { tone: "muted" as const, label: unavailable };
}

export function magmaState(
  auth?: { configured?: boolean; has_token?: boolean; last_login_status?: string | null },
  isError?: boolean,
) {
  if (isError) return { tone: "bad" as const, label: "Tidak terjangkau" };
  if (!auth) return { tone: "muted" as const, label: unavailable };
  if (auth.has_token) return { tone: "good" as const, label: "Terhubung" };
  if (auth.configured) {
    if (auth.last_login_status?.startsWith("failed"))
      return { tone: "bad" as const, label: "Gagal autentikasi" };
    return { tone: "warn" as const, label: "Menunggu token" };
  }
  return { tone: "muted" as const, label: "Belum dikonfigurasi" };
}

export const levels = [
  { id: 1, roman: "I", label: "Normal", key: "normal" },
  { id: 2, roman: "II", label: "Waspada", key: "waspada" },
  { id: 3, roman: "III", label: "Siaga", key: "siaga" },
  { id: 4, roman: "IV", label: "Awas", key: "awas" },
] as const;

export const alertTypes: Record<string, string> = {
  volcano_eruption: "Erupsi gunung api",
  volcano_status: "Perubahan status",
  earthquake: "Gempa bumi",
  ground_movement: "Gerakan tanah",
  manual: "Peringatan manual",
};

export const alertTitle = (alert: Alert) =>
  alert.title || alert.volcano_name || "Peringatan";
export const alertRegion = (alert: Alert) =>
  [alert.affected_regency, alert.affected_province]
    .filter(Boolean)
    .join(", ") || unavailable;
export const alertType = (alert: Alert) =>
  alertTypes[alert.disaster_type ?? ""] ?? alert.disaster_type ?? unavailable;

export function deliveryTotals(items: Alert[]) {
  if (items.some((item) => item.is_simulation === undefined)) return undefined;
  const real = items.filter((item) => item.is_simulation === false);
  if (
    real.some(
      (item) =>
        item.delivery_stats?.sent === undefined ||
        item.delivery_stats.failed === undefined,
    )
  )
    return undefined;
  return {
    sent: real.reduce(
      (total, item) => total + (item.delivery_stats?.sent ?? 0),
      0,
    ),
    failed: real.reduce(
      (total, item) => total + (item.delivery_stats?.failed ?? 0),
      0,
    ),
  };
}

export function deliveryByDay(items: Alert[]) {
  const days = new Map<string, { day: string; sent: number; failed: number }>();
  for (const alert of items) {
    if (alert.is_simulation !== false) continue;
    for (const delivery of alert.deliveries ?? []) {
      if (
        (delivery.status !== "sent" && delivery.status !== "failed") ||
        !delivery.sent_at
      )
        continue;
      const date = parseServerTime(delivery.sent_at);
      if (!isValid(date)) continue;
      const key = new Date(date.valueOf() + 7 * 60 * 60 * 1000)
        .toISOString()
        .slice(0, 10);
      const entry = days.get(key) ?? {
        day: new Intl.DateTimeFormat("id-ID", {
          timeZone: "Asia/Jakarta",
          day: "numeric",
          month: "short",
        }).format(date),
        sent: 0,
        failed: 0,
      };
      entry[delivery.status] += 1;
      days.set(key, entry);
    }
  }
  return [...days.entries()]
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([, entry]) => entry);
}
