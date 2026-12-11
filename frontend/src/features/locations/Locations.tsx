import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQueries, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import {
  Clock,
  MapPin,
  Mic,
  Radio,
  Search,
  Send,
  Trash2,
  UsersRound,
} from "lucide-react";
import { api } from "../../api/client";
import type { PendingConsent, Subscriber } from "../../api/contracts";
import { number, unavailable } from "../../api/presentation";
import { queries } from "../../api/queries";
import { DataTable } from "../../components/DataTable";
import { LeafletHazardMap } from "../../components/LeafletHazardMap";
import {
  Badge,
  Button,
  EmptyState,
  MetricCard,
  PageHeader,
  Panel,
  QueryBoundary,
  Refresh,
  Timestamp,
} from "../../components/ui";

const LANG_LABELS: Record<string, string> = {
  auto: "Otomatis",
  id: "Indonesia",
  jv: "Jawa",
  su: "Sunda",
  ban: "Bali",
  min: "Minang",
  mad: "Madura",
  bug: "Bugis",
  bbc: "Batak",
  ace: "Aceh",
  bjn: "Banjar",
  mak: "Makassar",
  bew: "Betawi",
  pal: "Palembang",
  sas: "Sasak",
};

function langLabel(code?: string | null) {
  if (!code) return "Indonesia";
  return LANG_LABELS[code.toLowerCase()] ?? code.toUpperCase();
}

export default function Locations() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [subscribersQuery, disastersQuery] = useQueries({
    queries: [queries.subscribers, queries.disasters],
  });
  const [search, setSearch] = useState("");
  const [focusPoint, setFocusPoint] = useState<{
    lat: number;
    lng: number;
    zoom?: number;
  } | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api.deleteSubscriber(id),
    onSuccess: () => {
      setDeleteError(null);
      void queryClient.invalidateQueries({ queryKey: ["lava", "subscribers"] });
      void queryClient.invalidateQueries({ queryKey: ["lava", "overview"] });
    },
    onError: (err) => {
      setDeleteError(
        err instanceof Error ? err.message : "Gagal menghapus lokasi pengguna.",
      );
    },
  });

  const subscribers = subscribersQuery.data?.items ?? [];
  const pendingConsents = subscribersQuery.data?.pending_consent ?? [];
  const elevatedVolcanoes = disastersQuery.data?.volcanoes?.elevated ?? [];

  const activeSubscribers = useMemo(
    () => subscribers.filter((s) => s.consent_given && s.alert_active),
    [subscribers],
  );
  const voiceSubscribers = useMemo(
    () => activeSubscribers.filter((s) => s.voice_alert_enabled).length,
    [activeSubscribers],
  );
  const coveredRegions = useMemo(() => {
    const regions = new Set(
      activeSubscribers
        .map((s) => (s.regency || s.province || s.locality_name || "").trim())
        .filter(Boolean),
    );
    return regions.size;
  }, [activeSubscribers]);

  const filtered = useMemo(() => {
    const q = search.trim().toLocaleLowerCase("id");
    if (!q) return subscribers;
    return subscribers.filter((item) =>
      [
        item.phone_masked,
        item.display_name,
        item.locality_name,
        item.regency,
        item.province,
        langLabel(item.preferred_language),
      ]
        .filter(Boolean)
        .join(" ")
        .toLocaleLowerCase("id")
        .includes(q),
    );
  }, [subscribers, search]);

  const subscriberColumns = useMemo<ColumnDef<Subscriber>[]>(
    () => [
      {
        id: "locality",
        accessorFn: (row) =>
          row.locality_name || row.regency || row.province || "-",
        header: "Wilayah Terdaftar",
        cell: ({ row }) => {
          const item = row.original;
          return (
            <button
              type="button"
              className="table-action"
              onClick={() =>
                setFocusPoint({
                  lat: item.latitude,
                  lng: item.longitude,
                  zoom: 12,
                })
              }
            >
              <div>{item.locality_name || item.regency || unavailable}</div>
              {(item.regency || item.province) && (
                <small className="cell-subtext">
                  {[item.regency, item.province].filter(Boolean).join(", ")}
                </small>
              )}
            </button>
          );
        },
      },
      {
        id: "user",
        accessorFn: (row) => row.display_name || row.phone_masked,
        header: "Pengguna",
        cell: ({ row }) => (
          <div>
            <div>{row.original.display_name || "Pengguna WhatsApp"}</div>
            <small className="cell-subtext mono">
              {row.original.phone_masked}
            </small>
          </div>
        ),
      },
      {
        id: "coords",
        accessorFn: (row) => `${row.latitude},${row.longitude}`,
        header: "Koordinat",
        cell: ({ row }) => (
          <span className="mono">
            {row.original.latitude.toFixed(4)},{" "}
            {row.original.longitude.toFixed(4)}
          </span>
        ),
      },
      {
        accessorKey: "alert_radius_km",
        header: "Radius",
        cell: ({ row }) => `${row.original.alert_radius_km} km`,
      },
      {
        id: "language",
        accessorFn: (row) => langLabel(row.preferred_language),
        header: "Bahasa & Suara",
        cell: ({ row }) => (
          <div className="badge-cluster">
            <Badge tone="neutral">
              {langLabel(row.original.preferred_language)}
            </Badge>
            {row.original.voice_alert_enabled && (
              <Badge tone="good">Voice</Badge>
            )}
          </div>
        ),
      },
      {
        id: "status",
        accessorFn: (row) => (row.alert_active ? "Aktif" : "Nonaktif"),
        header: "Status",
        cell: ({ row }) => (
          <Badge tone={row.original.alert_active ? "good" : "muted"}>
            {row.original.alert_active ? "Aktif" : "Nonaktif"}
          </Badge>
        ),
      },
      {
        accessorKey: "consent_given_at",
        header: "Disetujui",
        cell: ({ row }) => <Timestamp value={row.original.consent_given_at} />,
      },
      {
        id: "actions",
        header: "Aksi",
        enableSorting: false,
        cell: ({ row }) => {
          const item = row.original;
          const params = new URLSearchParams({
            lat: String(item.latitude),
            lng: String(item.longitude),
            region: item.regency || item.locality_name || "",
            province: item.province || "",
            label: item.locality_name || item.regency || "Lokasi pengguna",
          });
          return (
            <div className="row-actions">
              <Button
                variant="secondary"
                className="button-sm"
                onClick={() => navigate(`/notifications?${params.toString()}`)}
              >
                <Send size={13} />
                Uji alert
              </Button>
              <Button
                variant="ghost"
                className="button-sm"
                aria-label={`Hapus lokasi ${item.phone_masked}`}
                disabled={deleteMutation.isPending}
                onClick={() => {
                  if (
                    window.confirm(
                      `Hapus data lokasi terdaftar untuk ${item.phone_masked}?`,
                    )
                  ) {
                    deleteMutation.mutate(item.id);
                  }
                }}
              >
                <Trash2 size={13} />
              </Button>
            </div>
          );
        },
      },
    ],
    [navigate, deleteMutation],
  );

  const pendingColumns = useMemo<ColumnDef<PendingConsent>[]>(
    () => [
      {
        id: "user",
        accessorFn: (row) => row.display_name || row.phone_masked,
        header: "Pengguna",
        cell: ({ row }) => (
          <div>
            <div>{row.original.display_name || "Pengguna WhatsApp"}</div>
            <small className="cell-subtext mono">
              {row.original.phone_masked}
            </small>
          </div>
        ),
      },
      {
        id: "locality",
        accessorFn: (row) => row.locality_name || "-",
        header: "Wilayah Share Location",
        cell: ({ row }) => (
          <div>
            <div>{row.original.locality_name || unavailable}</div>
            {(row.original.regency || row.original.province) && (
              <small className="cell-subtext">
                {[row.original.regency, row.original.province]
                  .filter(Boolean)
                  .join(", ")}
              </small>
            )}
          </div>
        ),
      },
      {
        id: "language",
        accessorFn: (row) => langLabel(row.preferred_language),
        header: "Bahasa",
        cell: ({ row }) => (
          <Badge tone="neutral">
            {langLabel(row.original.preferred_language)}
          </Badge>
        ),
      },
      {
        id: "state",
        header: "Status Persetujuan",
        cell: () => <Badge tone="warn">Menunggu balasan SETUJU</Badge>,
      },
      {
        accessorKey: "updated_at",
        header: "Waktu Share",
        cell: ({ row }) => <Timestamp value={row.original.updated_at} />,
      },
    ],
    [],
  );

  return (
    <>
      <PageHeader
        title="Lokasi pengguna"
        description="Peta Leaflet pengguna peringatan dini otomatis berbasis lokasi (opt-in WhatsApp) serta status persetujuan."
        icon={<MapPin size={20} />}
      >
        <Button
          variant="primary"
          onClick={() => navigate("/notifications")}
        >
          <Send size={15} />
          Uji kirim peringatan
        </Button>
        <Refresh
          fetching={subscribersQuery.isFetching || disastersQuery.isFetching}
          onClick={() => {
            void Promise.all([
              subscribersQuery.refetch(),
              disastersQuery.refetch(),
            ]);
          }}
        />
      </PageHeader>

      <div className="page-stack">
        <div
          className="metric-grid ai-quota-metrics"
          aria-label="Ringkasan lokasi pengguna"
        >
          <MetricCard
            icon={<UsersRound size={18} />}
            label="Pengguna aktif (Setuju)"
            value={number(activeSubscribers.length)}
            hint="Sudah menyetujui & tampil di peta"
            accent="lava"
          />
          <MetricCard
            icon={<Clock size={18} />}
            label="Menunggu balasan SETUJU"
            value={number(pendingConsents.length)}
            hint="Sudah share lokasi, belum balas SETUJU"
            accent={pendingConsents.length > 0 ? "bad" : "neutral"}
          />
          <MetricCard
            icon={<Radio size={18} />}
            label="Wilayah tercakup"
            value={number(coveredRegions)}
            hint="Kabupaten/kota pengguna aktif"
            accent="good"
          />
          <MetricCard
            icon={<Mic size={18} />}
            label="Peringatan Voice Note"
            value={number(voiceSubscribers)}
            hint="Aksesibilitas tunanetra aktif"
          />
        </div>

        <Panel
          title="Peta sebaran lokasi pengguna & gunung api (Leaflet)"
          description="Menampilkan pengguna yang telah memberi persetujuan (SETUJU) beserta gunung api berstatus Waspada/Siaga/Awas dari MAGMA Indonesia. Klik baris tabel untuk memfokuskan peta."
        >
          <QueryBoundary query={subscribersQuery}>
            {() => (
              <>
                <LeafletHazardMap
                  subscribers={subscribers}
                  volcanoes={elevatedVolcanoes}
                  focusPoint={focusPoint}
                  height={430}
                  showSubscriberRadii
                />
                {subscribers.length === 0 && pendingConsents.length > 0 && (
                  <div className="info-banner" role="status">
                    <strong>
                      Ada {pendingConsents.length} pengguna yang sudah Share
                      Location, namun belum membalas SETUJU di WhatsApp.
                    </strong>{" "}
                    Sesuai aturan privasi opt-in LAVA, titik koordinat baru
                    disimpan ke database dan ditampilkan di peta setelah
                    pengguna membalas <code>SETUJU</code> (atau <code>ya</code>{" "}
                    / <code>nggih</code> / <code>muhun</code>).
                  </div>
                )}
              </>
            )}
          </QueryBoundary>
        </Panel>

        <Panel
          title="Daftar pengguna lokasi terdaftar"
          description="Pengguna WhatsApp yang telah menyetujui penyimpanan lokasi untuk menerima peringatan dini otomatis."
        >
          {deleteError && (
            <div className="form-alert tone-bad" role="alert">
              {deleteError}
            </div>
          )}
          <QueryBoundary query={subscribersQuery}>
            {({ items }) =>
              items.length === 0 ? (
                <EmptyState
                  icon={<MapPin size={24} />}
                  title="Belum ada pengguna yang menyetujui lokasi"
                  description="Minta pengguna mengirim Share Location di WhatsApp lalu membalas SETUJU agar muncul otomatis di peta dan daftar ini."
                />
              ) : (
                <>
                  <div className="filter-bar">
                    <label className="search-field">
                      <Search size={16} />
                      <input
                        aria-label="Cari pengguna lokasi"
                        placeholder="Cari wilayah, kabupaten, provinsi, nomor, atau bahasa"
                        value={search}
                        onChange={(e) => setSearch(e.target.value)}
                      />
                    </label>
                  </div>
                  <DataTable
                    data={filtered}
                    columns={subscriberColumns}
                    label="Pengguna lokasi terdaftar"
                  />
                </>
              )
            }
          </QueryBoundary>
        </Panel>

        {pendingConsents.length > 0 && (
          <Panel
            title={`Menunggu persetujuan lokasi (${pendingConsents.length})`}
            description="Pengguna yang baru saja mengirim Share Location di WhatsApp dan sedang menunggu balasan SETUJU. Koordinat disembunyikan sampai persetujuan diberikan."
          >
            <DataTable
              data={pendingConsents}
              columns={pendingColumns}
              label="Pengguna menunggu persetujuan lokasi"
            />
          </Panel>
        )}
      </div>
    </>
  );
}
