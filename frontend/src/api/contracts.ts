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
    pending_location_consents: count.optional(),
    voice_alert_subscribers: count.optional(),
    total_disaster_alerts: count.optional(),
    total_alert_deliveries: count.optional(),
    total_citizen_reports: count.optional(),
    pending_citizen_reports: count.optional(),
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
  latitude: amount,
  longitude: amount,
});

export const subscriberSchema = z.object({
  id: z.string(),
  phone_masked: z.string(),
  display_name: text,
  latitude: z.number().finite(),
  longitude: z.number().finite(),
  locality_name: text,
  regency: text,
  province: text,
  consent_given: z.boolean(),
  consent_given_at: text,
  alert_active: z.boolean(),
  alert_radius_km: z.number().finite().positive().default(50),
  preferred_language: text,
  voice_alert_enabled: z.boolean().default(false),
  updated_at: text,
});

export const pendingConsentSchema = z.object({
  session_id: z.string(),
  phone_masked: z.string(),
  display_name: text,
  locality_name: text,
  regency: text,
  province: text,
  preferred_language: text,
  updated_at: text,
});

export const subscribersSchema = z.object({
  status: text,
  total: count,
  pending_consent_count: count.optional().default(0),
  items: z.array(subscriberSchema),
  pending_consent: z.array(pendingConsentSchema).optional().default([]),
});

export const deleteSubscriberSchema = z.object({
  status: z.string(),
  deleted_id: z.string(),
});

export const triggerAlertResponseSchema = z.object({
  status: z.string(),
  alert_id: z.string(),
  external_event_id: text,
  title: text,
  duplicate: z.boolean().optional(),
  matched_users: count,
  delivered: count,
  failed: count,
  deliveries: z
    .array(
      z.object({
        phone_masked: text,
        phone_number: text,
        locality: text,
        distance_km: z.number().finite().nullish(),
        match_reason: text,
        language: text,
        voice_sent: z.boolean().optional(),
        status: z.string(),
        error: text,
      }),
    )
    .default([]),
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
  latitude: z.number().finite().nullish(),
  longitude: z.number().finite().nullish(),
  radius_km: z.number().finite().nullish(),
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
  magma_auth: z
    .object({
      configured: z.boolean().optional(),
      has_token: z.boolean().optional(),
      obtained_at: text,
      expires_at: text,
      last_login_status: text,
    })
    .optional(),
});

export const gatewaySchema = z.object({
  ok: z.boolean(),
  state: z.string().nullish(),
  data: z
    .object({ instance: z.object({ state: text }).optional(), state: text })
    .nullish(),
});

const aiRateLimitSchema = z.object({
  limit_requests: z.number().int().nonnegative().nullish(),
  remaining_requests: z.number().int().nonnegative().nullish(),
  reset_requests: text,
  limit_tokens: z.number().int().nonnegative().nullish(),
  remaining_tokens: z.number().int().nonnegative().nullish(),
  reset_tokens: text,
});

export const aiProviderSchema = z.object({
  provider: z.string(),
  label: z.string(),
  configured: z.boolean(),
  key_source: z.enum(["database", "env", "none"]),
  key_hint: text,
  is_primary: z.boolean(),
  is_enabled: z.boolean(),
  model: z.string(),
  fallback_model: text,
  suggested_models: z.array(z.string()).default([]),
  limit_status: z.enum([
    "healthy",
    "near_limit",
    "limit_reached",
    "auth_error",
    "disabled",
    "unconfigured",
  ]),
  limit_note: text,
  last_status: text,
  last_error: text,
  last_latency_ms: z.number().int().nonnegative().nullish(),
  last_used_at: text,
  last_tested_at: text,
  updated_by: text,
  updated_at: text,
  usage_today: z.object({
    requests: count,
    success: count,
    rate_limited: count,
    errors: count,
    prompt_tokens: count,
    completion_tokens: count,
    total_tokens: count,
    avg_latency_ms: z.number().int().nonnegative().nullish(),
  }),
  usage_total: z.object({
    requests: count,
    total_tokens: count,
  }),
  rate_limit: aiRateLimitSchema,
});

export const aiUsageLogSchema = z.object({
  id: z.string(),
  provider: z.string(),
  model: z.string(),
  operation: z.string(),
  status: z.string(),
  http_status: z.number().int().nullish(),
  prompt_tokens: count,
  completion_tokens: count,
  total_tokens: count,
  latency_ms: z.number().int().nonnegative().nullish(),
  error_message: text,
  created_at: text,
});

export const aiProvidersDashboardSchema = z.object({
  generated_at: text,
  primary_provider: z.string(),
  fallback_order: z.array(z.string()),
  summary: z.object({
    requests_today: count,
    tokens_today: count,
    rate_limited_today: count,
    errors_today: count,
    requests_total: count,
    tokens_total: count,
  }),
  providers: z.array(aiProviderSchema),
  recent_logs: z.array(aiUsageLogSchema),
});

export const aiProviderTestResponseSchema = z.object({
  status: z.string(),
  result: z.object({
    ok: z.boolean(),
    provider: text,
    model: text,
    status: text,
    http_status: z.number().int().nullish(),
    latency_ms: z.number().int().nonnegative().nullish(),
    total_tokens: z.number().int().nonnegative().nullish(),
    message: text,
    rate_limit: aiRateLimitSchema.optional(),
  }),
  dashboard: aiProvidersDashboardSchema,
});

export const aiProviderUpdateResponseSchema = z.object({
  status: z.string(),
  validation: aiProviderTestResponseSchema.shape.result.nullish(),
  dashboard: aiProvidersDashboardSchema,
});

export const citizenReportSchema = z.object({
  id: z.string(),
  reference_code: z.string(),
  phone_masked: z.string(),
  reporter_name: text,
  category: z.string(),
  category_label: z.string(),
  title: z.string(),
  area: z.string(),
  regency: text,
  province: text,
  latitude: z.number().finite().nullish(),
  longitude: z.number().finite().nullish(),
  description: z.string(),
  input_type: z.string().default("text"),
  language: text,
  status: z.enum(["new", "in_progress", "resolved", "rejected"]),
  status_label: z.string(),
  priority: z.enum(["low", "normal", "high", "critical"]),
  priority_label: z.string(),
  admin_notes: text,
  handled_by: text,
  handled_at: text,
  notified_reporter_at: text,
  created_at: text,
  updated_at: text,
});

export const citizenReportsSchema = z.object({
  status: text,
  total: count,
  counts: z.object({
    total: count,
    new: count,
    in_progress: count,
    resolved: count,
    rejected: count,
  }),
  items: z.array(citizenReportSchema),
});

export const updateCitizenReportResponseSchema = z.object({
  status: z.string(),
  whatsapp_notified: z.boolean().default(false),
  whatsapp_error: text,
  item: citizenReportSchema,
});

export const deleteCitizenReportSchema = z.object({
  status: z.string(),
  deleted_id: z.string(),
});

export type Admin = z.infer<typeof adminSchema>;
export type Overview = z.infer<typeof overviewSchema>;
export type Volcano = z.infer<typeof volcanoSchema>;
export type Subscriber = z.infer<typeof subscriberSchema>;
export type PendingConsent = z.infer<typeof pendingConsentSchema>;
export type Subscribers = z.infer<typeof subscribersSchema>;
export type TriggerAlertResponse = z.infer<typeof triggerAlertResponseSchema>;
export type DisasterEvent = z.infer<typeof eventSchema>;
export type Disaster = z.infer<typeof disasterSchema>;
export type Alert = z.infer<typeof alertSchema>;
export type Alerts = z.infer<typeof alertsSchema>;
export type Gateway = z.infer<typeof gatewaySchema>;
export type AiProvider = z.infer<typeof aiProviderSchema>;
export type AiUsageLog = z.infer<typeof aiUsageLogSchema>;
export type AiProvidersDashboard = z.infer<typeof aiProvidersDashboardSchema>;
export type AiProviderTestResponse = z.infer<
  typeof aiProviderTestResponseSchema
>;
export type CitizenReport = z.infer<typeof citizenReportSchema>;
export type CitizenReports = z.infer<typeof citizenReportsSchema>;
export type UpdateCitizenReportResponse = z.infer<
  typeof updateCitizenReportResponseSchema
>;
