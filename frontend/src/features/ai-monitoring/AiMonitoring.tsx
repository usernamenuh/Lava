import { useRef, useState } from "react";
import { useMutation, useQueries, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  AlertTriangle,
  ChartNoAxesCombined,
  Cpu,
  Eye,
  EyeOff,
  KeyRound,
  LoaderCircle,
  MessageCircle,
  MessagesSquare,
  PlugZap,
  RotateCcw,
  Settings2,
  ShieldCheck,
} from "lucide-react";
import { api } from "../../api/client";
import type { AiProvider, AiUsageLog } from "../../api/contracts";
import { queries } from "../../api/queries";
import { number, unavailable } from "../../api/presentation";
import {
  Badge,
  Button,
  DetailList,
  Drawer,
  EmptyState,
  ErrorState,
  GlassCard,
  MetricCard,
  PageHeader,
  Panel,
  QueryBoundary,
  Refresh,
  Timestamp,
} from "../../components/ui";
import {
  distribution,
  inputName,
  intentName,
  languageName,
} from "./distribution";

function Distribution({
  data,
  label,
}: {
  data: ReturnType<typeof distribution>;
  label: string;
}) {
  if (!data.length) return <EmptyState title="Belum ada agregat tercatat" />;
  const max = Math.max(1, ...data.map((row) => row.count));
  return (
    <>
      <div className="distribution" aria-label={label}>
        {data.slice(0, 8).map(({ key, name, count }) => (
          <div key={key}>
            <span>{name}</span>
            <span className="distribution-track" aria-hidden="true">
              <span style={{ width: `${(count / max) * 100}%` }} />
            </span>
            <span className="distribution-count">{number(count)}</span>
          </div>
        ))}
      </div>
      <details className="distribution-table">
        <summary>Lihat tabel lengkap</summary>
        <div
          className="table-scroll"
          data-lenis-prevent
          role="region"
          tabIndex={0}
          aria-label={label + " dalam tabel"}
        >
          <table>
            <thead>
              <tr>
                <th scope="col">Kategori</th>
                <th scope="col">Jumlah</th>
              </tr>
            </thead>
            <tbody>
              {data.map((row) => (
                <tr key={row.key}>
                  <td>{row.name}</td>
                  <td>{number(row.count)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </>
  );
}

const limitBadgeMeta: Record<
  AiProvider["limit_status"],
  { tone: "good" | "warn" | "bad" | "muted"; label: string }
> = {
  healthy: { tone: "good", label: "Aman" },
  near_limit: { tone: "warn", label: "Mendekati limit" },
  limit_reached: { tone: "bad", label: "Limit tercapai" },
  auth_error: { tone: "bad", label: "Key ditolak" },
  disabled: { tone: "muted", label: "Nonaktif" },
  unconfigured: { tone: "muted", label: "Belum diatur" },
};

const operationLabels: Record<string, string> = {
  chat: "Chat LLM",
  whisper_stt: "Voice Note STT",
  connection_test: "Uji koneksi",
};

const logStatusMeta: Record<
  string,
  { tone: "good" | "warn" | "bad" | "muted"; label: string }
> = {
  success: { tone: "good", label: "Berhasil" },
  rate_limited: { tone: "warn", label: "Rate limit (429)" },
  auth_error: { tone: "bad", label: "Auth gagal" },
  error: { tone: "bad", label: "Error" },
};

function QuotaMeter({
  label,
  remaining,
  limit,
  reset,
}: {
  label: string;
  remaining?: number | null;
  limit?: number | null;
  reset?: string | null;
}) {
  if (limit == null || remaining == null || limit <= 0) return null;
  const pct = Math.max(0, Math.min(100, Math.round((remaining / limit) * 100)));
  const tone = pct <= 0 ? "bad" : pct <= 20 ? "warn" : "good";
  return (
    <div className="quota-meter">
      <div className="quota-head">
        <span>{label}</span>
        <strong>
          {number(remaining)} / {number(limit)} ({pct}%)
        </strong>
      </div>
      <div
        className="quota-bar"
        role="progressbar"
        aria-label={label}
        aria-valuenow={pct}
        aria-valuemin={0}
        aria-valuemax={100}
      >
        <span className={`quota-fill quota-${tone}`} style={{ width: `${pct}%` }} />
      </div>
      {reset && <small className="quota-reset">Reset kuota: {reset}</small>}
    </div>
  );
}

function ProviderConfigDrawer({
  provider,
  open,
  onClose,
  restoreFocus,
  onSaved,
}: {
  provider?: AiProvider;
  open: boolean;
  onClose: () => void;
  restoreFocus: () => void;
  onSaved: (message: string) => void;
}) {
  const queryClient = useQueryClient();
  const [apiKey, setApiKey] = useState("");
  const [showKey, setShowKey] = useState(false);
  const [model, setModel] = useState(provider?.model ?? "");
  const [fallbackModel, setFallbackModel] = useState(
    provider?.fallback_model ?? "",
  );
  const [isPrimary, setIsPrimary] = useState(provider?.is_primary ?? false);
  const [isEnabled, setIsEnabled] = useState(provider?.is_enabled ?? true);
  const [validateBeforeSave, setValidateBeforeSave] = useState(true);
  const [formError, setFormError] = useState<unknown>();

  const saveMutation = useMutation({
    mutationFn: (payload: Parameters<typeof api.updateAiProvider>[1]) =>
      api.updateAiProvider(provider!.provider, payload),
    onSuccess: (res) => {
      queryClient.setQueryData(queries.aiProviders.queryKey, res.dashboard);
      void queryClient.invalidateQueries({ queryKey: queries.overview.queryKey });
      void queryClient.invalidateQueries({ queryKey: queries.health.queryKey });
      setApiKey("");
      setFormError(undefined);
      onSaved(
        res.validation?.message ||
          `Konfigurasi ${provider?.label ?? "provider"} berhasil disimpan.`,
      );
      onClose();
    },
    onError: (err) => setFormError(err),
  });

  if (!provider) return null;

  return (
    <Drawer
      open={open}
      onOpenChange={(next) => {
        if (!next) onClose();
      }}
      title={`Pengaturan ${provider.label}`}
      description="API key baru dienkripsi di database server (write-only) dan tidak pernah dikirim ulang ke browser."
      restoreFocus={restoreFocus}
    >
      <DetailList
        items={[
          {
            label: "API key saat ini",
            value: provider.key_hint
              ? `${provider.key_hint} (${provider.key_source === "database" ? "Database" : ".env"})`
              : "Belum dipasang",
          },
          {
            label: "Status kuota",
            value: (
              <Badge tone={limitBadgeMeta[provider.limit_status].tone}>
                {limitBadgeMeta[provider.limit_status].label}
              </Badge>
            ),
          },
          ...(provider.updated_by
            ? [{ label: "Terakhir diubah oleh", value: provider.updated_by }]
            : []),
        ]}
      />

      <form
        className="ai-config-form"
        onSubmit={(event) => {
          event.preventDefault();
          setFormError(undefined);
          saveMutation.mutate({
            api_key: apiKey.trim() || undefined,
            model: model.trim() || undefined,
            fallback_model:
              provider.provider === "groq"
                ? fallbackModel.trim() || undefined
                : undefined,
            is_primary: isPrimary,
            is_enabled: isEnabled,
            validate_before_save: validateBeforeSave,
          });
        }}
      >
        <div className="field">
          <label htmlFor="ai-new-key">API key / token baru (opsional)</label>
          <div className="password-field">
            <input
              id="ai-new-key"
              type={showKey ? "text" : "password"}
              autoComplete="new-password"
              placeholder="Kosongkan jika tidak mengganti key"
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
            />
            <Button
              variant="icon"
              aria-label={showKey ? "Sembunyikan API key" : "Tampilkan API key"}
              aria-pressed={showKey}
              onClick={() => setShowKey(!showKey)}
            >
              {showKey ? <EyeOff size={17} /> : <Eye size={17} />}
            </Button>
          </div>
          <small className="field-hint">
            Tempel token baru di sini jika key lama hampir limit atau ingin
            rotasi key tanpa restart server.
          </small>
        </div>

        <div className="field">
          <label htmlFor="ai-model-name">Model aktif</label>
          <input
            id="ai-model-name"
            type="text"
            value={model}
            onChange={(e) => setModel(e.target.value)}
            placeholder="Contoh: qwen/qwen3.8-27b"
          />
          {provider.suggested_models.length > 0 && (
            <div className="model-presets" role="group" aria-label="Pilihan model">
              {provider.suggested_models.map((preset) => (
                <button
                  key={preset}
                  type="button"
                  className="preset-chip"
                  onClick={() => setModel(preset)}
                >
                  {preset}
                </button>
              ))}
            </div>
          )}
        </div>

        {provider.provider === "groq" && (
          <div className="field">
            <label htmlFor="ai-fallback-model">Model cadangan Groq</label>
            <input
              id="ai-fallback-model"
              type="text"
              value={fallbackModel}
              onChange={(e) => setFallbackModel(e.target.value)}
              placeholder="Contoh: openai/gpt-oss-120b"
            />
          </div>
        )}

        <label className="checkbox-field">
          <input
            type="checkbox"
            checked={isPrimary}
            onChange={(e) => setIsPrimary(e.target.checked)}
          />
          <span>Jadikan provider utama untuk jawaban LAVA</span>
        </label>

        <label className="checkbox-field">
          <input
            type="checkbox"
            checked={isEnabled}
            onChange={(e) => setIsEnabled(e.target.checked)}
          />
          <span>Aktifkan provider ini dalam rantai fallback</span>
        </label>

        <label className="checkbox-field">
          <input
            type="checkbox"
            checked={validateBeforeSave}
            onChange={(e) => setValidateBeforeSave(e.target.checked)}
          />
          <span>Validasi koneksi API key baru sebelum disimpan</span>
        </label>

        {Boolean(formError) && <ErrorState error={formError} />}

        <div className="drawer-form-actions">
          <Button
            type="submit"
            variant="primary"
            disabled={saveMutation.isPending}
          >
            {saveMutation.isPending ? (
              <>
                Menyimpan <LoaderCircle size={15} className="spin" />
              </>
            ) : (
              <>
                <ShieldCheck size={15} /> Simpan konfigurasi
              </>
            )}
          </Button>

          {provider.key_source === "database" && (
            <Button
              type="button"
              disabled={saveMutation.isPending}
              onClick={() => {
                setFormError(undefined);
                saveMutation.mutate({
                  clear_saved_key: true,
                  validate_before_save: false,
                });
              }}
            >
              <RotateCcw size={15} /> Kembali ke .env
            </Button>
          )}
        </div>
      </form>
    </Drawer>
  );
}

function RecentAiLogsTable({ logs }: { logs: AiUsageLog[] }) {
  if (!logs.length) {
    return (
      <EmptyState
        title="Belum ada riwayat panggilan AI"
        description="Klik Uji koneksi pada salah satu provider atau kirim pesan ke WhatsApp LAVA untuk mulai mencatat pemakaian token dan sisa limit."
      />
    );
  }
  return (
    <div
      className="table-scroll"
      data-lenis-prevent
      role="region"
      tabIndex={0}
      aria-label="Riwayat panggilan AI terbaru"
    >
      <table>
        <thead>
          <tr>
            <th scope="col">Waktu</th>
            <th scope="col">Provider</th>
            <th scope="col">Model</th>
            <th scope="col">Operasi</th>
            <th scope="col">Status</th>
            <th scope="col">Token</th>
            <th scope="col">Latensi</th>
          </tr>
        </thead>
        <tbody>
          {logs.map((log) => {
            const meta = logStatusMeta[log.status] ?? {
              tone: "muted" as const,
              label: log.status,
            };
            return (
              <tr key={log.id}>
                <td>
                  <Timestamp value={log.created_at} />
                </td>
                <td>{log.provider.toUpperCase()}</td>
                <td className="mono-cell">{log.model}</td>
                <td>{operationLabels[log.operation] ?? log.operation}</td>
                <td>
                  <Badge tone={meta.tone}>{meta.label}</Badge>
                </td>
                <td>{number(log.total_tokens)}</td>
                <td>
                  {log.latency_ms != null ? `${number(log.latency_ms)} ms` : "—"}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export default function AiMonitoring() {
  const queryClient = useQueryClient();
  const [overview, aiProviders] = useQueries({
    queries: [queries.overview, queries.aiProviders],
  });
  const [editing, setEditing] = useState<AiProvider>();
  const [testingProvider, setTestingProvider] = useState<string>();
  const [feedback, setFeedback] = useState<{
    tone: "good" | "bad";
    text: string;
  }>();
  const triggerRef = useRef<HTMLElement | null>(null);

  const testMutation = useMutation({
    mutationFn: (provider: string) => api.testAiProvider(provider, {}),
    onMutate: (provider) => {
      setTestingProvider(provider);
      setFeedback(undefined);
    },
    onSuccess: (res) => {
      queryClient.setQueryData(queries.aiProviders.queryKey, res.dashboard);
      setFeedback({
        tone: res.result.ok ? "good" : "bad",
        text:
          res.result.message ||
          (res.result.ok ? "Koneksi berhasil." : "Koneksi gagal."),
      });
    },
    onError: (err) => {
      setFeedback({
        tone: "bad",
        text: err instanceof Error ? err.message : "Gagal menguji koneksi AI.",
      });
    },
    onSettled: () => setTestingProvider(undefined),
  });

  const fetching = overview.isFetching || aiProviders.isFetching;

  return (
    <>
      <PageHeader
        title="Performa AI"
        icon={<ChartNoAxesCombined size={20} />}
        description="Pantau pemakaian API key, sisa kuota rate limit, ganti token/model, serta agregat percakapan LAVA."
      >
        <Refresh
          fetching={fetching}
          onClick={() => {
            void Promise.all([overview.refetch(), aiProviders.refetch()]);
          }}
        />
      </PageHeader>

      <div className="page-stack">
        {feedback && (
          <div
            role={feedback.tone === "bad" ? "alert" : "status"}
            className={feedback.tone === "bad" ? "error-state" : "notice"}
          >
            {feedback.tone === "bad" ? (
              <AlertTriangle size={16} />
            ) : (
              <ShieldCheck size={16} />
            )}
            <span>{feedback.text}</span>
          </div>
        )}

        <QueryBoundary query={aiProviders}>
          {(ai) => {
            const primaryInfo = ai.providers.find((p) => p.is_primary);
            return (
              <>
                <div
                  className="metric-grid ai-quota-metrics"
                  aria-label="Ringkasan kuota API AI"
                >
                  <MetricCard
                    icon={<Activity size={17} />}
                    label="Request AI hari ini"
                    value={number(ai.summary.requests_today)}
                    hint={`Total tercatat: ${number(ai.summary.requests_total)}`}
                    accent="lava"
                  />
                  <MetricCard
                    icon={<Cpu size={17} />}
                    label="Token hari ini"
                    value={number(ai.summary.tokens_today)}
                    hint={`Total tercatat: ${number(ai.summary.tokens_total)}`}
                  />
                  <MetricCard
                    icon={<AlertTriangle size={17} />}
                    label="Kena limit (429)"
                    value={number(ai.summary.rate_limited_today)}
                    hint={
                      ai.summary.rate_limited_today > 0
                        ? "Pertimbangkan ganti / tambah API key"
                        : "Belum ada rate limit hari ini"
                    }
                    accent={ai.summary.rate_limited_today > 0 ? "bad" : "good"}
                  />
                  <MetricCard
                    icon={<KeyRound size={17} />}
                    label="Provider utama"
                    value={primaryInfo?.label ?? ai.primary_provider}
                    hint={primaryInfo?.model ?? unavailable}
                  />
                </div>

                <Panel
                  title="Monitoring API key & batas kuota AI"
                  description={`Urutan fallback aktif: ${ai.fallback_order.join(" → ")}. Klik Uji koneksi untuk membaca sisa kuota terbaru langsung dari header server provider.`}
                  action={<Timestamp value={ai.generated_at} />}
                >
                  <div className="ai-provider-grid">
                    {ai.providers.map((provider) => {
                      const badge = limitBadgeMeta[provider.limit_status];
                      const isTesting = testingProvider === provider.provider;
                      return (
                        <GlassCard
                          className="ai-provider-card"
                          key={provider.provider}
                        >
                          <div className="provider-card-head">
                            <div>
                              <h3>{provider.label}</h3>
                              <p className="provider-model">{provider.model}</p>
                            </div>
                            <div className="provider-badges">
                              {provider.is_primary && (
                                <Badge tone="neutral">Utama</Badge>
                              )}
                              <Badge tone={badge.tone}>{badge.label}</Badge>
                            </div>
                          </div>

                          <dl className="provider-meta">
                            <div>
                              <dt>API Key</dt>
                              <dd className="mono-cell">
                                {provider.key_hint
                                  ? `${provider.key_hint} (${provider.key_source === "database" ? "DB" : ".env"})`
                                  : "Belum dipasang"}
                              </dd>
                            </div>
                            <div>
                              <dt>Dipakai hari ini</dt>
                              <dd>
                                {number(provider.usage_today.requests)} req ·{" "}
                                {number(provider.usage_today.total_tokens)} tok
                              </dd>
                            </div>
                            <div>
                              <dt>Total riwayat</dt>
                              <dd>
                                {number(provider.usage_total.requests)} req ·{" "}
                                {number(provider.usage_total.total_tokens)} tok
                              </dd>
                            </div>
                            <div>
                              <dt>Latensi terakhir</dt>
                              <dd>
                                {provider.last_latency_ms != null
                                  ? `${number(provider.last_latency_ms)} ms`
                                  : unavailable}
                              </dd>
                            </div>
                          </dl>

                          <QuotaMeter
                            label="Sisa kuota request"
                            remaining={provider.rate_limit.remaining_requests}
                            limit={provider.rate_limit.limit_requests}
                            reset={provider.rate_limit.reset_requests}
                          />
                          <QuotaMeter
                            label="Sisa kuota token"
                            remaining={provider.rate_limit.remaining_tokens}
                            limit={provider.rate_limit.limit_tokens}
                            reset={provider.rate_limit.reset_tokens}
                          />

                          {(provider.limit_note || provider.last_error) && (
                            <p
                              className={
                                provider.limit_status === "limit_reached" ||
                                provider.limit_status === "auth_error"
                                  ? "provider-note provider-note-bad"
                                  : provider.limit_status === "near_limit"
                                    ? "provider-note provider-note-warn"
                                    : "provider-note"
                              }
                            >
                              {provider.last_error || provider.limit_note}
                            </p>
                          )}

                          <div className="provider-actions">
                            <Button
                              disabled={!provider.configured || isTesting}
                              onClick={() =>
                                testMutation.mutate(provider.provider)
                              }
                            >
                              {isTesting ? (
                                <>
                                  Menguji{" "}
                                  <LoaderCircle size={14} className="spin" />
                                </>
                              ) : (
                                <>
                                  <PlugZap size={14} /> Uji koneksi
                                </>
                              )}
                            </Button>
                            <Button
                              variant={
                                provider.configured ? "secondary" : "primary"
                              }
                              onClick={(event) => {
                                triggerRef.current = event.currentTarget;
                                setEditing(provider);
                              }}
                            >
                              <Settings2 size={14} />{" "}
                              {provider.configured
                                ? "Atur / Ganti Key"
                                : "Tambah Key"}
                            </Button>
                          </div>
                        </GlassCard>
                      );
                    })}
                  </div>
                </Panel>

                <Panel
                  title="Riwayat panggilan AI terbaru"
                  description="15 panggilan terakhir (Chat LLM, transkripsi Voice Note, dan uji koneksi)."
                >
                  <RecentAiLogsTable logs={ai.recent_logs} />
                </Panel>
              </>
            );
          }}
        </QueryBoundary>

        <QueryBoundary query={overview}>
          {({ kpi, generated_at }) => (
            <>
              <div className="dash-columns">
                <MetricCard
                  label="Pesan tercatat"
                  value={number(kpi.total_messages)}
                  icon={<MessagesSquare size={17} />}
                  accent="lava"
                  hint="Total tercatat"
                />
                <MetricCard
                  label="Pesan dari pengguna"
                  value={number(kpi.total_user_messages)}
                  icon={<MessageCircle size={17} />}
                  hint="Total tercatat"
                />
              </div>
              <div className="ai-grid">
                <Panel
                  title="Penggunaan bahasa"
                  description="Agregat pesan pengguna menurut bahasa terdeteksi."
                >
                  <Distribution
                    data={distribution(kpi.by_language, languageName)}
                    label="Distribusi bahasa"
                  />
                </Panel>
                <Panel
                  title="Jenis input"
                  description="Agregat pesan pengguna menurut jenis input."
                >
                  <Distribution
                    data={distribution(kpi.by_input_type, inputName)}
                    label="Distribusi jenis input"
                  />
                </Panel>
                <Panel
                  title="Intent respons"
                  description="Agregat intent yang tercatat pada respons asisten."
                  action={<Timestamp value={generated_at} />}
                >
                  <Distribution
                    data={distribution(kpi.by_intent, intentName)}
                    label="Distribusi intent"
                  />
                </Panel>
              </div>
            </>
          )}
        </QueryBoundary>
      </div>

      <ProviderConfigDrawer
        key={editing?.provider ?? "closed"}
        provider={editing}
        open={Boolean(editing)}
        onClose={() => setEditing(undefined)}
        restoreFocus={() => triggerRef.current?.focus()}
        onSaved={(text) => setFeedback({ tone: "good", text })}
      />
    </>
  );
}
