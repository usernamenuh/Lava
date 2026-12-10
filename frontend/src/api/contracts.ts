import { z } from "zod";

const count = z.number().finite().int().nonnegative();
const counts = z.record(z.string(), count);
const text = z.string().nullish();
const details = z.union([z.string(), z.array(z.string())]).nullish();
const amount = z.union([z.number().finite(), z.string()]).nullish();

export const adminSchema = z.object({
  id: z.string().min(1),
  email: z.email(),
  name: text,
  role: z.string(),
});

export const loginSchema = z.object({
  access_token: z.string().min(1),
  token_type: z.literal("bearer"),
  user: adminSchema,
});

export const meSchema = z.object({ user: adminSchema });

export const overviewSchema = z.object({
  generated_at: text,
  kpi: z.object({
    total_whatsapp_users: count.optional(),
    active_location_subscribers: count.optional(),
    total_disaster_alerts: count.optional(),
    total_messages: count.optional(),
    total_user_messages: count.optional(),
    by_language: counts.optional(),
    by_input_type: counts.optional(),
    by_intent: counts.optional(),
  }),
});

export const volcanoSchema = z.object({
  code: text,
  name: text,
  status_level: z.number().int().min(1).max(4).nullish(),
  province: text,
  regency: text,
});

const eventSchema = z.object({
  id: amount,
  code_ga: text,
  nama_gunung_api: text,
  gunung_api: text,
  judul: text,
  lokasi: text,
  datetime: text,
  local_datetime: text,
  time_zone: text,
  timezone: text,
  tingkat_aktivitas: text,
  magnitude: amount,
  source: text,
  source_url: text,
  rekomendasi: details,
  deskripsi: z.union([z.string(), z.object({ visual: text })]).nullish(),
});

export const disasterSchema = z.object({
  fetched_at: text,
  volcanoes: z
    .object({
      total_monitored: count.optional(),
      by_level: z
        .object({
          normal: count.optional(),
          waspada: count.optional(),
          siaga: count.optional(),
          awas: count.optional(),
        })
        .optional(),
      elevated: z.array(volcanoSchema).optional(),
    })
    .optional(),
  latest_eruptions: z.array(eventSchema).optional(),
  latest_earthquake: eventSchema.nullish(),
  recent_earthquakes: z.array(eventSchema).optional(),
  latest_ground_movement: eventSchema.nullish(),
  recent_ground_movements: z.array(eventSchema).optional(),
});

const deliverySchema = z.object({
  status: z.string(),
  language_used: text,
  sent_at: text,
  voice_sent: z.boolean().optional(),
});

export const alertSchema = z.object({
  id: z.string(),
  title: text,
  summary: text,
  recommendation: text,
  severity: text,
  source: text,
  disaster_type: text,
  created_at: text,
  affected_regency: text,
  affected_province: text,
  volcano_name: text,
  is_simulation: z.boolean().optional(),
  delivery_stats: z
    .object({
      total: count.optional(),
      sent: count.optional(),
      failed: count.optional(),
      dry_run: count.optional(),
      voice_sent: count.optional(),
    })
    .optional(),
  deliveries: z.array(deliverySchema).optional(),
});

export const alertsSchema = z.object({
  items: z.array(alertSchema),
  total: count.optional(),
});

export const healthSchema = z.object({
  status: z.string(),
  alert_monitor_enabled: z.boolean().optional(),
});

export const gatewaySchema = z.object({
  ok: z.boolean(),
  state: z.string().nullish(),
  data: z
    .object({ instance: z.object({ state: text }).optional(), state: text })
    .nullish(),
});

export type Admin = z.infer<typeof adminSchema>;
export type Overview = z.infer<typeof overviewSchema>;
export type Volcano = z.infer<typeof volcanoSchema>;
export type DisasterEvent = z.infer<typeof eventSchema>;
export type Disaster = z.infer<typeof disasterSchema>;
export type Alert = z.infer<typeof alertSchema>;
export type Alerts = z.infer<typeof alertsSchema>;
export type Gateway = z.infer<typeof gatewaySchema>;
