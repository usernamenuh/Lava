import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import {
  AlertCircle,
  ArrowUpRight,
  CheckCircle2,
  ClipboardCheck,
  ClipboardList,
  Clock,
  Inbox,
  Search,
  Send,
  Trash2,
} from "lucide-react";
import { api } from "../../api/client";
import type { CitizenReport } from "../../api/contracts";
import { number } from "../../api/presentation";
import { queries } from "../../api/queries";
import { DataTable } from "../../components/DataTable";
import {
  Badge,
  Button,
  DetailList,
  Drawer,
  EmptyState,
  MetricCard,
  PageHeader,
  Panel,
  QueryBoundary,
  Refresh,
  Timestamp,
  type Tone,
} from "../../components/ui";

const STATUS_OPTIONS: Array<{
  value: CitizenReport["status"];
  label: string;
  tone: Tone;
}> = [
  { value: "new", label: "Baru masuk", tone: "warn" },
  { value: "in_progress", label: "Sedang ditindaklanjuti", tone: "neutral" },
  { value: "resolved", label: "Selesai ditindaklanjuti", tone: "good" },
  { value: "rejected", label: "Ditolak / tidak valid", tone: "muted" },
];

const PRIORITY_OPTIONS: Array<{
  value: CitizenReport["priority"];
  label: string;
  tone: Tone;
}> = [
  { value: "low", label: "Rendah", tone: "muted" },
  { value: "normal", label: "Normal", tone: "neutral" },
  { value: "high", label: "Tinggi", tone: "warn" },
  { value: "critical", label: "Darurat", tone: "bad" },
];

const CATEGORY_OPTIONS = [
  { value: "volcano", label: "Aktivitas Gunung Api" },
  { value: "landslide", label: "Gerakan Tanah / Longsor" },
  { value: "earthquake", label: "Gempa Bumi" },
  { value: "tsunami", label: "Tsunami / Gelombang Pasang" },
  { value: "other", label: "Kejadian Geologi Lainnya" },
];

const INPUT_LABELS: Record<string, string> = {
  text: "Pesan Teks WhatsApp",
  voice: "Voice Note WhatsApp",
  location: "Share Location WhatsApp",
};

function statusTone(status: CitizenReport["status"]): Tone {
  return STATUS_OPTIONS.find((opt) => opt.value === status)?.tone ?? "neutral";
}

function priorityTone(priority: CitizenReport["priority"]): Tone {
  return (
    PRIORITY_OPTIONS.find((opt) => opt.value === priority)?.tone ?? "neutral"
  );
}

export default function Reports() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const reportsQuery = useQuery(queries.reports);

  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);

  // Follow-up form state inside Drawer
  const [editStatus, setEditStatus] = useState<CitizenReport["status"]>("new");
  const [editPriority, setEditPriority] =
    useState<CitizenReport["priority"]>("normal");
  const [adminNotes, setAdminNotes] = useState("");
  const [notifyReporter, setNotifyReporter] = useState(false);
  const [feedback, setFeedback] = useState<{
    kind: "ok" | "err";
    text: string;
  } | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const items = reportsQuery.data?.items ?? [];
  const counts = reportsQuery.data?.counts ?? {
    total: 0,
    new: 0,
    in_progress: 0,
    resolved: 0,
    rejected: 0,
  };

  const selected = useMemo(
    () => items.find((item) => item.id === selectedId),
    [items, selectedId],
  );

  // Sync form fields whenever a different report is opened in the Drawer
  useEffect(() => {
    if (!selected) return;
    setEditStatus(selected.status);
    setEditPriority(selected.priority);
    setAdminNotes(selected.admin_notes ?? "");
    setNotifyReporter(false);
    setConfirmDelete(false);
    setFeedback(null);
  }, [selected?.id]);

  const updateMutation = useMutation({
    mutationFn: (payload: {
      id: string;
      status: CitizenReport["status"];
      priority: CitizenReport["priority"];
      admin_notes: string;
      notify_reporter: boolean;
    }) =>
      api.updateReport(payload.id, {
        status: payload.status,
        priority: payload.priority,
        admin_notes: payload.admin_notes,
        notify_reporter: payload.notify_reporter,
      }),
    onSuccess: (res) => {
      void queryClient.invalidateQueries({ queryKey: ["lava", "reports"] });
      void queryClient.invalidateQueries({ queryKey: ["lava", "overview"] });
      if (notifyReporter) {
        if (res.whatsapp_notified) {
          setFeedback({
            kind: "ok",
            text: "Tindak lanjut tersimpan dan pembaruan telah dikirim ke WhatsApp pelapor.",
          });
        } else {
          setFeedback({
            kind: "err",
            text:
              "Tindak lanjut tersimpan di database, namun notifikasi WhatsApp gagal: " +
              (res.whatsapp_error || "Gateway belum terhubung."),
          });
        }
      } else {
        setFeedback({
          kind: "ok",
          text: "Status dan catatan tindak lanjut berhasil disimpan.",
        });
      }
      setNotifyReporter(false);
    },
    onError: (err) => {
      setFeedback({
        kind: "err",
        text:
          err instanceof Error
            ? err.message
            : "Gagal menyimpan tindak lanjut pengaduan.",
      });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api.deleteReport(id),
    onSuccess: () => {
      setSelectedId(null);
      setConfirmDelete(false);
      void queryClient.invalidateQueries({ queryKey: ["lava", "reports"] });
      void queryClient.invalidateQueries({ queryKey: ["lava", "overview"] });
    },
    onError: (err) => {
      setFeedback({
        kind: "err",
        text:
          err instanceof Error
            ? err.message
            : "Gagal menghapus pengaduan masyarakat.",
      });
    },
  });

  const filtered = useMemo(() => {
    const q = search.trim().toLocaleLowerCase("id");
    return items.filter((item) => {
      if (statusFilter && item.status !== statusFilter) return false;
      if (categoryFilter && item.category !== categoryFilter) return false;
      if (!q) return true;
      return [
        item.reference_code,
        item.title,
        item.area,
        item.regency,
        item.province,
        item.category_label,
        item.reporter_name,
        item.phone_masked,
        item.description,
      ]
        .filter(Boolean)
        .join(" ")
        .toLocaleLowerCase("id")
        .includes(q);
    });
  }, [items, search, statusFilter, categoryFilter]);

  const openDrawer = (
    report: CitizenReport,
    el: HTMLButtonElement | null,
  ) => {
    triggerRef.current = el;
    setSelectedId(report.id);
  };

  const columns = useMemo<ColumnDef<CitizenReport>[]>(
    () => [
      {
        accessorKey: "title",
        header: "Pengaduan",
        cell: ({ row }) => (
          <div>
            <button
              type="button"
              className="table-action"
              onClick={(event) => openDrawer(row.original, event.currentTarget)}
            >
              {row.original.title}
            </button>
            <div className="mono-cell" style={{ color: "var(--muted)", marginTop: 2 }}>
              {row.original.reference_code} ·{" "}
              {row.original.reporter_name || row.original.phone_masked}
            </div>
          </div>
        ),
      },
      {
        accessorKey: "category_label",
        header: "Jenis bencana",
        cell: ({ row }) => <Badge>{row.original.category_label}</Badge>,
      },
      {
        accessorKey: "area",
        header: "Wilayah",
      },
      {
        accessorKey: "priority",
        header: "Prioritas",
        cell: ({ row }) => (
          <Badge tone={priorityTone(row.original.priority)}>
            {row.original.priority_label}
          </Badge>
        ),
      },
      {
        accessorKey: "status",
        header: "Status",
        cell: ({ row }) => (
          <Badge tone={statusTone(row.original.status)}>
            {row.original.status_label}
          </Badge>
        ),
      },
      {
        accessorKey: "created_at",
        header: "Waktu masuk",
        cell: ({ row }) => <Timestamp value={row.original.created_at} />,
      },
      {
        id: "actions",
        header: "Aksi",
        cell: ({ row }) => (
          <Button
            variant="ghost"
            onClick={(event) => openDrawer(row.original, event.currentTarget)}
          >
            Tindak lanjuti
          </Button>
        ),
      },
    ],
    [],
  );

  const handleSaveFollowUp = (event: React.FormEvent) => {
    event.preventDefault();
    if (!selected) return;
    setFeedback(null);
    updateMutation.mutate({
      id: selected.id,
      status: editStatus,
      priority: editPriority,
      admin_notes: adminNotes,
      notify_reporter: notifyReporter,
    });
  };

  const jumpToAlertSim = (report: CitizenReport) => {
    const params = new URLSearchParams();
    if (report.latitude != null && report.longitude != null) {
      params.set("lat", String(report.latitude));
      params.set("lng", String(report.longitude));
    }
    if (report.regency) params.set("region", report.regency);
    if (report.province) params.set("province", report.province);
    params.set("label", report.area);
    navigate(`/notifications?${params.toString()}`);
  };

  return (
    <>
      <PageHeader
        title="Pengaduan masyarakat"
        description="Tinjau dan tindak lanjuti laporan kejadian bencana yang dikirim pengguna melalui perintah /laporan di WhatsApp LAVA."
        icon={<ClipboardList size={20} />}
      >
        <Refresh
          fetching={reportsQuery.isFetching}
          onClick={() => {
            void reportsQuery.refetch();
          }}
        />
      </PageHeader>

      <QueryBoundary query={reportsQuery}>
        {() => (
          <>
            <div
              className="metric-grid ai-quota-metrics"
              style={{ marginBottom: 16 }}
            >
              <MetricCard
                icon={<ClipboardList size={18} />}
                label="Total pengaduan"
                value={number(counts.total)}
                hint="Masuk dari /laporan WhatsApp"
                accent="neutral"
              />
              <MetricCard
                icon={<Clock size={18} />}
                label="Baru masuk"
                value={number(counts.new)}
                hint="Menunggu peninjauan admin"
                accent={counts.new > 0 ? "lava" : "neutral"}
              />
              <MetricCard
                icon={<ClipboardCheck size={18} />}
                label="Sedang ditindaklanjuti"
                value={number(counts.in_progress)}
                hint="Dalam verifikasi / penanganan"
                accent="neutral"
              />
              <MetricCard
                icon={<CheckCircle2 size={18} />}
                label="Selesai"
                value={number(counts.resolved)}
                hint="Sudah selesai ditindaklanjuti"
                accent="good"
              />
            </div>

            <Panel
              title="Daftar pengaduan masuk"
              description="Klik judul pengaduan atau tombol Tindak lanjuti untuk memperbarui status, mencatat penanganan, dan mengabari pelapor via WhatsApp."
              action={
                counts.new > 0 ? (
                  <Badge tone="warn">{counts.new} menunggu tindak lanjut</Badge>
                ) : (
                  <Badge tone="good">Semua tertinjau</Badge>
                )
              }
            >
              <div className="filter-bar">
                <label className="search-field">
                  <Search size={16} aria-hidden="true" />
                  <input
                    type="search"
                    aria-label="Cari pengaduan"
                    placeholder="Cari tiket, judul, lokasi, pelapor, atau isi laporan"
                    value={search}
                    onChange={(event) => setSearch(event.target.value)}
                  />
                </label>
                <label className="field">
                  <span className="sr-only">Status tindak lanjut</span>
                  <select
                    aria-label="Filter status pengaduan"
                    value={statusFilter}
                    onChange={(event) => setStatusFilter(event.target.value)}
                  >
                    <option value="">Semua status</option>
                    {STATUS_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="field">
                  <span className="sr-only">Jenis bencana</span>
                  <select
                    aria-label="Filter jenis bencana"
                    value={categoryFilter}
                    onChange={(event) => setCategoryFilter(event.target.value)}
                  >
                    <option value="">Semua jenis bencana</option>
                    {CATEGORY_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </label>
              </div>

              {filtered.length > 0 ? (
                <DataTable
                  data={filtered}
                  columns={columns}
                  label="Daftar pengaduan masyarakat"
                />
              ) : (
                <EmptyState
                  icon={<Inbox size={25} />}
                  title={
                    items.length === 0
                      ? "Belum ada pengaduan masuk"
                      : "Tidak ada pengaduan yang sesuai filter"
                  }
                  description={
                    items.length === 0
                      ? "Pengguna dapat mengirim laporan melalui WhatsApp LAVA dengan mengetik perintah /laporan."
                      : "Coba ubah kata kunci pencarian atau filter status/jenis bencana."
                  }
                />
              )}
            </Panel>
          </>
        )}
      </QueryBoundary>

      <Drawer
        open={Boolean(selected)}
        onOpenChange={(open) => {
          if (!open) setSelectedId(null);
        }}
        title={selected?.title ?? "Detail pengaduan"}
        description={
          selected
            ? `Tiket ${selected.reference_code} · Pengaduan masyarakat via WhatsApp /laporan`
            : "Tindak lanjut pengaduan masyarakat."
        }
        restoreFocus={() => triggerRef.current?.focus()}
      >
        {selected && (
          <>
            <DetailList
              items={[
                {
                  label: "Nomor tiket",
                  value: (
                    <span className="mono-cell">{selected.reference_code}</span>
                  ),
                },
                {
                  label: "Status saat ini",
                  value: (
                    <Badge tone={statusTone(selected.status)}>
                      {selected.status_label}
                    </Badge>
                  ),
                },
                {
                  label: "Prioritas",
                  value: (
                    <Badge tone={priorityTone(selected.priority)}>
                      {selected.priority_label}
                    </Badge>
                  ),
                },
                { label: "Jenis bencana", value: selected.category_label },
                {
                  label: "Pelapor",
                  value: selected.reporter_name
                    ? `${selected.reporter_name} (${selected.phone_masked})`
                    : selected.phone_masked,
                },
                { label: "Lokasi kejadian", value: selected.area },
                ...(selected.latitude != null && selected.longitude != null
                  ? [
                      {
                        label: "Koordinat",
                        value: (
                          <a
                            className="text-link"
                            href={`https://www.google.com/maps?q=${selected.latitude},${selected.longitude}`}
                            target="_blank"
                            rel="noopener noreferrer"
                          >
                            {selected.latitude.toFixed(5)},{" "}
                            {selected.longitude.toFixed(5)}{" "}
                            <ArrowUpRight size={14} />
                          </a>
                        ),
                      },
                    ]
                  : []),
                {
                  label: "Kanal laporan",
                  value:
                    INPUT_LABELS[selected.input_type] ?? selected.input_type,
                },
                {
                  label: "Waktu masuk",
                  value: <Timestamp value={selected.created_at} />,
                },
                ...(selected.handled_by
                  ? [
                      {
                        label: "Ditangani oleh",
                        value: (
                          <>
                            {selected.handled_by}
                            {selected.handled_at && (
                              <>
                                {" · "}
                                <Timestamp value={selected.handled_at} />
                              </>
                            )}
                          </>
                        ),
                      },
                    ]
                  : []),
                ...(selected.notified_reporter_at
                  ? [
                      {
                        label: "Dikabari via WA",
                        value: (
                          <Timestamp value={selected.notified_reporter_at} />
                        ),
                      },
                    ]
                  : []),
              ]}
            />

            <h3>Isi pengaduan</h3>
            <p style={{ marginBottom: 18 }}>{selected.description}</p>

            <h3>Tindak lanjut admin</h3>
            <form className="alert-sim-form" onSubmit={handleSaveFollowUp}>
              <div className="alert-form-row">
                <label className="field">
                  <span>Status tindak lanjut</span>
                  <select
                    aria-label="Status tindak lanjut"
                    value={editStatus}
                    onChange={(event) =>
                      setEditStatus(
                        event.target.value as CitizenReport["status"],
                      )
                    }
                  >
                    {STATUS_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </label>

                <label className="field">
                  <span>Prioritas</span>
                  <select
                    aria-label="Prioritas pengaduan"
                    value={editPriority}
                    onChange={(event) =>
                      setEditPriority(
                        event.target.value as CitizenReport["priority"],
                      )
                    }
                  >
                    {PRIORITY_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </label>
              </div>

              <label className="field">
                <span>Catatan tindak lanjut</span>
                <textarea
                  rows={4}
                  placeholder="Tulis tindakan yang dilakukan (mis. diteruskan ke BPBD/Pos Pengamatan, verifikasi lapangan selesai, dll.)"
                  value={adminNotes}
                  onChange={(event) => setAdminNotes(event.target.value)}
                />
              </label>

              <div className="sim-checkboxes">
                <label className="check-item">
                  <input
                    type="checkbox"
                    checked={notifyReporter}
                    onChange={(event) =>
                      setNotifyReporter(event.target.checked)
                    }
                  />
                  <span>
                    Kirim pembaruan status & catatan tindak lanjut ke WhatsApp
                    pelapor
                  </span>
                </label>
              </div>

              {feedback && (
                <div
                  className={
                    feedback.kind === "ok" ? "sim-result-box" : "form-alert"
                  }
                  role={feedback.kind === "ok" ? "status" : "alert"}
                >
                  <div className="sim-result-head">
                    {feedback.kind === "ok" ? (
                      <CheckCircle2 size={15} />
                    ) : (
                      <AlertCircle size={15} />
                    )}
                    <span>{feedback.text}</span>
                  </div>
                </div>
              )}

              <div className="sim-submit-row">
                <Button
                  type="submit"
                  variant="primary"
                  disabled={updateMutation.isPending}
                >
                  <ClipboardCheck size={15} />
                  {updateMutation.isPending
                    ? "Menyimpan..."
                    : "Simpan tindak lanjut"}
                </Button>

                {selected.latitude != null && selected.longitude != null && (
                  <Button
                    variant="secondary"
                    onClick={() => jumpToAlertSim(selected)}
                  >
                    <Send size={14} /> Buat peringatan wilayah
                  </Button>
                )}
              </div>

              <div
                style={{
                  marginTop: 8,
                  paddingTop: 12,
                  borderTop: "1px solid var(--line)",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: 8,
                }}
              >
                {confirmDelete ? (
                  <>
                    <span style={{ fontSize: 12, color: "#991b1b" }}>
                      Hapus pengaduan ini permanen?
                    </span>
                    <div style={{ display: "flex", gap: 6 }}>
                      <Button
                        variant="ghost"
                        onClick={() => setConfirmDelete(false)}
                      >
                        Batal
                      </Button>
                      <Button
                        variant="primary"
                        disabled={deleteMutation.isPending}
                        onClick={() => deleteMutation.mutate(selected.id)}
                      >
                        {deleteMutation.isPending ? "Menghapus..." : "Ya, hapus"}
                      </Button>
                    </div>
                  </>
                ) : (
                  <Button
                    variant="ghost"
                    onClick={() => setConfirmDelete(true)}
                  >
                    <Trash2 size={14} /> Hapus pengaduan
                  </Button>
                )}
              </div>
            </form>
          </>
        )}
      </Drawer>
    </>
  );
}
