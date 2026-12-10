import { useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { MountainSnow, Search } from "lucide-react";
import type { ColumnDef } from "@tanstack/react-table";
import type { Disaster, DisasterEvent, Volcano } from "../../api/contracts";
import { queries } from "../../api/queries";
import { eventTime, levels, number, unavailable } from "../../api/presentation";
import { DataTable } from "../../components/DataTable";
import {
  Button,
  DetailList,
  Drawer,
  EmptyState,
  GlassCard,
  PageHeader,
  Panel,
  QueryBoundary,
  Refresh,
  SourceLink,
  Timestamp,
  VolcanoStatus,
} from "../../components/ui";

const views = [
  { key: "volcano", title: "Gunung api" },
  { key: "earthquake", title: "Gempa" },
  { key: "movement", title: "Gerakan tanah" },
] as const;
type View = (typeof views)[number]["key"];
type Selection =
  { type: "volcano"; item: Volcano } | { type: "event"; item: DisasterEvent };

function title(event: DisasterEvent) {
  return (
    event.judul || event.nama_gunung_api || event.gunung_api || unavailable
  );
}

function ResultRows({
  records,
  label,
  open,
}: {
  records: DisasterEvent[];
  label: string;
  open: (event: DisasterEvent, trigger: HTMLElement) => void;
}) {
  const columns = useMemo<ColumnDef<DisasterEvent>[]>(
    () => [
      {
        id: "title",
        accessorFn: title,
        header: "Laporan",
        cell: ({ row }) => (
          <button
            type="button"
            className="table-action"
            onClick={(event) => open(row.original, event.currentTarget)}
          >
            {title(row.original)}
          </button>
        ),
      },
      {
        id: "date",
        accessorFn: eventTime,
        header: "Waktu laporan",
        cell: ({ row }) => (
          <span className="timestamp">{eventTime(row.original)}</span>
        ),
      },
      {
        accessorKey: "lokasi",
        header: "Lokasi",
        cell: ({ row }) => row.original.lokasi || unavailable,
      },
      {
        accessorKey: "source",
        header: "Sumber",
        cell: ({ row }) => row.original.source || unavailable,
      },
    ],
    [open],
  );
  return <DataTable data={records} columns={columns} label={label} />;
}

function MonitoringData({ data, view }: { data: Disaster; view: View }) {
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("");
  const [region, setRegion] = useState("");
  const [selection, setSelection] = useState<Selection>();
  const trigger = useRef<HTMLElement | null>(null);
  const available = data.volcanoes?.elevated ?? [];
  const regionOptions = [
    ...new Set(
      available.flatMap((item) => (item.province ? [item.province] : [])),
    ),
  ].sort((a, b) => a.localeCompare(b, "id"));
  const rows = available.filter((item) => {
    const text = [item.code, item.name, item.regency, item.province]
      .filter(Boolean)
      .join(" ")
      .toLocaleLowerCase("id");
    return (
      text.includes(search.trim().toLocaleLowerCase("id")) &&
      (!filter || String(item.status_level) === filter) &&
      (!region || item.province === region)
    );
  });
  const columns = useMemo<ColumnDef<Volcano>[]>(
    () => [
      {
        accessorKey: "name",
        header: "Gunung api",
        cell: ({ row }) => (
          <button
            type="button"
            className="table-action"
            onClick={(event) => {
              trigger.current = event.currentTarget;
              setSelection({ type: "volcano", item: row.original });
            }}
          >
            {row.original.name || row.original.code || unavailable}
          </button>
        ),
      },
      {
        accessorKey: "status_level",
        header: "Tingkat aktivitas",
        cell: ({ row }) => <VolcanoStatus level={row.original.status_level} />,
      },
      {
        accessorKey: "province",
        header: "Provinsi",
        cell: ({ row }) => row.original.province || unavailable,
      },
      {
        accessorKey: "regency",
        header: "Kabupaten",
        cell: ({ row }) => row.original.regency || unavailable,
      },
    ],
    [],
  );
  const selectEvent = (item: DisasterEvent, button: HTMLElement) => {
    trigger.current = button;
    setSelection({ type: "event", item });
  };
  const event = selection?.type === "event" ? selection.item : undefined;
  const volcano = selection?.type === "volcano" ? selection.item : undefined;
  const eventDescription =
    typeof event?.deskripsi === "string"
      ? event.deskripsi
      : event?.deskripsi?.visual;
  const recommendation = Array.isArray(event?.rekomendasi)
    ? event.rekomendasi.join("\n")
    : event?.rekomendasi;
  const recent =
    view === "earthquake"
      ? data.recent_earthquakes
      : data.recent_ground_movements;
  const latest =
    view === "earthquake"
      ? data.latest_earthquake
      : data.latest_ground_movement;
  const records = recent?.length
    ? recent
    : latest && Object.values(latest).some(Boolean)
      ? [latest]
      : [];
  return (
    <div className="page-stack">
      {view === "volcano" ? (
        <>
          <div className="level-grid" aria-label="Jumlah gunung per level">
            {levels.map((item) => (
              <GlassCard className="level-card" key={item.id}>
                <VolcanoStatus level={item.id} />
                <strong>{number(data.volcanoes?.by_level?.[item.key])}</strong>
              </GlassCard>
            ))}
          </div>
          <Panel
            title="Daftar gunung api"
            description="Daftar dari API mencakup gunung Level II–IV. Ringkasan di atas mencakup seluruh level."
            action={<Timestamp value={data.fetched_at} />}
          >
            <div className="filter-bar">
              <label className="search-field">
                <Search size={16} />
                <input
                  aria-label="Cari gunung api"
                  placeholder="Cari gunung atau wilayah"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
              </label>
              <label className="field">
                <span className="sr-only">Tingkat aktivitas</span>
                <select
                  value={filter}
                  onChange={(e) => setFilter(e.target.value)}
                >
                  <option value="">Semua tingkat</option>
                  {levels.slice(1).map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.label}
                    </option>
                  ))}
                </select>
              </label>
              {regionOptions.length > 0 && (
                <label className="field">
                  <span className="sr-only">Provinsi</span>
                  <select
                    value={region}
                    onChange={(e) => setRegion(e.target.value)}
                  >
                    <option value="">Semua provinsi</option>
                    {regionOptions.map((item) => (
                      <option key={item}>{item}</option>
                    ))}
                  </select>
                </label>
              )}
            </div>
            <DataTable
              data={rows}
              columns={columns}
              label="Gunung api terpantau"
            />
          </Panel>
          <Panel
            title="Laporan erupsi terbaru"
            description="Sumber dan waktu laporan mengikuti data yang diterima dari backend."
          >
            {data.latest_eruptions ? (
              <ResultRows
                records={data.latest_eruptions}
                label="Laporan erupsi terbaru"
                open={selectEvent}
              />
            ) : (
              <EmptyState title="Laporan erupsi belum tersedia" />
            )}
          </Panel>
        </>
      ) : (
        <Panel
          title={view === "earthquake" ? "Gempa bumi" : "Laporan gerakan tanah"}
          description="Riwayat terbatas pada hasil yang tersedia di ringkasan."
        >
          <ResultRows
            records={records}
            label="Laporan kejadian"
            open={selectEvent}
          />
        </Panel>
      )}

      <Drawer
        open={Boolean(selection)}
        onOpenChange={(open) => {
          if (!open) setSelection(undefined);
        }}
        title={
          event
            ? title(event)
            : volcano?.name || volcano?.code || "Detail laporan"
        }
        description={
          event
            ? "Informasi dari laporan yang tersedia"
            : "Informasi dari ringkasan status gunung"
        }
        restoreFocus={() => trigger.current?.focus()}
      >
        {volcano && (
          <>
            <DetailList
              items={[
                {
                  label: "Tingkat aktivitas",
                  value: <VolcanoStatus level={volcano.status_level} />,
                },
                { label: "Kode gunung", value: volcano.code || unavailable },
                { label: "Provinsi", value: volcano.province || unavailable },
                { label: "Kabupaten", value: volcano.regency || unavailable },
                {
                  label: "Ringkasan diambil",
                  value: <Timestamp value={data.fetched_at} />,
                },
                { label: "Sumber spesifik", value: unavailable },
              ]}
            />
            <p>
              Ringkasan status ini belum menyediakan tautan laporan atau
              rekomendasi per gunung.
            </p>
          </>
        )}
        {event && (
          <>
            <DetailList
              items={[
                { label: "Sumber", value: event.source || unavailable },
                { label: "Waktu laporan", value: eventTime(event) },
                { label: "Lokasi", value: event.lokasi || unavailable },
                ...(event.tingkat_aktivitas
                  ? [
                      {
                        label: "Status laporan",
                        value: event.tingkat_aktivitas,
                      },
                    ]
                  : []),
                ...(event.magnitude != null
                  ? [{ label: "Magnitudo", value: event.magnitude }]
                  : []),
              ]}
            />
            {eventDescription && (
              <>
                <h3>Deskripsi</h3>
                <p>{eventDescription}</p>
              </>
            )}
            <h3>Rekomendasi dalam laporan</h3>
            <p>{recommendation || unavailable}</p>
            <SourceLink value={event.source_url} />
          </>
        )}
      </Drawer>
    </div>
  );
}

export default function Monitoring() {
  const [view, setView] = useState<View>("volcano");
  const summary = useQuery(queries.disasters);
  return (
    <>
      <PageHeader
        title="Monitoring informasi kebencanaan"
        icon={<MountainSnow size={20} />}
        description="Periksa status gunung api dan laporan yang tersedia dari backend LAVA."
      >
        <Refresh
          fetching={summary.isFetching}
          onClick={() => {
            void summary.refetch();
          }}
        />
      </PageHeader>
      <div className="page-stack">
        <div
          className="tabs"
          role="group"
          aria-label="Jenis informasi kebencanaan"
        >
          {views.map(({ key, title }) => (
            <Button
              key={key}
              aria-pressed={view === key}
              onClick={() => setView(key)}
            >
              {title}
            </Button>
          ))}
        </div>
        <QueryBoundary query={summary}>
          {(data) => <MonitoringData data={data} view={view} />}
        </QueryBoundary>
      </div>
    </>
  );
}
