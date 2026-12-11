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

const WIB_OFFSET_MS = 7 * 60 * 60 * 1000;
const DAY_MS = 24 * 60 * 60 * 1000;

function wibDayKey(date: Date): string {
  return new Date(date.valueOf() + WIB_OFFSET_MS).toISOString().slice(0, 10);
}

function wibDayLabel(key: string): string {
  const [y, m, d] = key.split("-").map(Number);
  const utcNoon = new Date(Date.UTC(y, m - 1, d, 5, 0, 0));
  return new Intl.DateTimeFormat("id-ID", {
    timeZone: "Asia/Jakarta",
    day: "numeric",
    month: "short",
  }).format(utcNoon);
}

export type DailyDeliveryActivity = {
  day: string;
  alerts: number;
  sent: number;
  failed: number;
};

/**
 * Build a continuous multi-day (WIB) time-series of real (non-simulation)
 * detected alerts and WhatsApp gateway delivery attempts.
 * Always spans at least `windowDays` trailing days (default 7) so the chart
 * renders previous days alongside today instead of a single wide bar.
 */
export function deliveryActivityByDay(
  items: Alert[],
  windowDays = 7,
  referenceDate: Date = new Date(),
): DailyDeliveryActivity[] {
  const buckets = new Map<
    string,
    { alerts: number; sent: number; failed: number }
  >();
  let hasAnyActivity = false;

  const ensure = (key: string) => {
    const existing = buckets.get(key);
    if (existing) return existing;
    const fresh = { alerts: 0, sent: 0, failed: 0 };
    buckets.set(key, fresh);
    return fresh;
  };

  for (const alert of items) {
    if (alert.is_simulation !== false) continue;

    if (alert.created_at) {
      const createdDate = parseServerTime(alert.created_at);
      if (isValid(createdDate)) {
        ensure(wibDayKey(createdDate)).alerts += 1;
        hasAnyActivity = true;
      }
    }

    for (const delivery of alert.deliveries ?? []) {
      if (
        (delivery.status !== "sent" && delivery.status !== "failed") ||
        !delivery.sent_at
      )
        continue;
      const sentDate = parseServerTime(delivery.sent_at);
      if (!isValid(sentDate)) continue;
      ensure(wibDayKey(sentDate))[delivery.status] += 1;
      hasAnyActivity = true;
    }
  }

  if (!hasAnyActivity) return [];

  const todayKey = wibDayKey(referenceDate);
  const existingKeys = [...buckets.keys()].sort();
  const maxKey =
    existingKeys.length && existingKeys[existingKeys.length - 1] > todayKey
      ? existingKeys[existingKeys.length - 1]
      : todayKey;

  const [maxY, maxM, maxD] = maxKey.split("-").map(Number);
  const endUtc = Date.UTC(maxY, maxM - 1, maxD);
  const windowStartUtc = endUtc - (Math.max(1, windowDays) - 1) * DAY_MS;

  let startUtc = windowStartUtc;
  if (existingKeys.length) {
    const [minY, minM, minD] = existingKeys[0].split("-").map(Number);
    const earliestUtc = Date.UTC(minY, minM - 1, minD);
    // Include earlier data up to 14 days back if present in the fetched window
    const maxSpanStart = endUtc - 13 * DAY_MS;
    if (earliestUtc < startUtc) {
      startUtc = Math.max(earliestUtc, maxSpanStart);
    }
  }

  const series: DailyDeliveryActivity[] = [];
  for (let ts = startUtc; ts <= endUtc; ts += DAY_MS) {
    const key = new Date(ts).toISOString().slice(0, 10);
    const row = buckets.get(key) ?? { alerts: 0, sent: 0, failed: 0 };
    series.push({
      day: wibDayLabel(key),
      alerts: row.alerts,
      sent: row.sent,
      failed: row.failed,
    });
  }
  return series;
}
