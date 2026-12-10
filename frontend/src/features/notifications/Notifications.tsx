import { useMemo, useRef, useState } from "react";
import { useQueries } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { Bell, Search } from "lucide-react";
import type { Alert } from "../../api/contracts";
import { queries } from "../../api/queries";
import {
  alertRegion,
  alertTitle,
  alertType,
  gatewayState,
  number,
  unavailable,
} from "../../api/presentation";
import { DataTable } from "../../components/DataTable";
import {
  Badge,
  DetailList,
  Drawer,
  PageHeader,
  Panel,
  QueryBoundary,
  Refresh,
  Timestamp,
  Unavailable,
} from "../../components/ui";

const severityNames: Record<string, string> = {
  info: "Informasi",
  advisory: "Imbauan",
  warning: "Peringatan",
  critical: "Kritis",
};
function Severity({ value }: { value?: string | null }) {
  return (
    <Badge
      tone={
        value === "critical"
          ? "bad"
          : value === "warning" || value === "advisory"
            ? "warn"
            : "muted"
      }
    >
      {severityNames[value ?? ""] || value || unavailable}
    </Badge>
  );
}

function scope(item: Alert) {
  return item.is_simulation === undefined
    ? "Tidak diketahui"
    : item.is_simulation
      ? "Simulasi"
      : "Riil";
}

function History({ items }: { items: Alert[] }) {
  const [query, setQuery] = useState("");
  const [simulation, setSimulation] = useState("");
  const [type, setType] = useState("");
  const [selected, setSelected] = useState<Alert>();
  const trigger = useRef<HTMLElement | null>(null);
  const types = [...new Set(items.map(alertType))].sort((a, b) =>
    a.localeCompare(b, "id"),
  );
  const filtered = items.filter((item) => {
    const matches = [
      alertTitle(item),
      alertRegion(item),
      alertType(item),
      item.source,
    ]
      .filter(Boolean)
      .join(" ")
      .toLocaleLowerCase("id")
      .includes(query.trim().toLocaleLowerCase("id"));
    return (
      matches &&
      (!simulation || scope(item) === simulation) &&
      (!type || alertType(item) === type)
    );
  });
  const columns = useMemo<ColumnDef<Alert>[]>(
    () => [
      {
        id: "title",
        accessorFn: alertTitle,
        header: "Peringatan",
        cell: ({ row }) => (
          <button
            className="table-action"
            type="button"
            onClick={(event) => {
              trigger.current = event.currentTarget;
              setSelected(row.original);
            }}
          >
            {alertTitle(row.original)}
          </button>
        ),
      },
      { id: "type", accessorFn: alertType, header: "Jenis" },
      {
        accessorKey: "severity",
        header: "Keparahan",
        cell: ({ row }) => <Severity value={row.original.severity} />,
      },
      {
        accessorKey: "created_at",
        header: "Waktu",
        cell: ({ row }) => <Timestamp value={row.original.created_at} />,
      },
      {
        id: "coverage",
        accessorFn: scope,
        header: "Cakupan",
        cell: ({ row }) => (
          <Badge tone={row.original.is_simulation ? "warn" : "neutral"}>
            {scope(row.original)}
          </Badge>
        ),
      },
      {
        id: "sent",
        accessorFn: (row) => row.delivery_stats?.sent,
        header: "Berhasil",
        cell: ({ row }) => number(row.original.delivery_stats?.sent),
      },
      {
        id: "failed",
        accessorFn: (row) => row.delivery_stats?.failed,
        header: "Gagal",
        cell: ({ row }) => number(row.original.delivery_stats?.failed),
      },
    ],
    [],
  );
  return (
    <>
      <div className="filter-bar">
        <label className="search-field">
          <Search size={16} />
          <input
            aria-label="Cari peringatan"
            placeholder="Cari peringatan, wilayah, atau sumber"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
        <label className="field">
          <span className="sr-only">Cakupan</span>
          <select
            value={simulation}
            onChange={(e) => setSimulation(e.target.value)}
          >
            <option value="">Semua cakupan</option>
            <option>Riil</option>
            <option>Simulasi</option>
            <option>Tidak diketahui</option>
          </select>
        </label>
        {types.length > 0 && (
          <label className="field">
            <span className="sr-only">Jenis peringatan</span>
            <select value={type} onChange={(e) => setType(e.target.value)}>
              <option value="">Semua jenis</option>
              {types.map((item) => (
                <option key={item}>{item}</option>
              ))}
            </select>
          </label>
        )}
      </div>
      <DataTable data={filtered} columns={columns} label="Riwayat peringatan" />
      <Drawer
        open={Boolean(selected)}
        onOpenChange={(open) => {
          if (!open) setSelected(undefined);
        }}
        title={selected ? alertTitle(selected) : "Detail peringatan"}
        description="Riwayat peringatan dan hasil upaya pengiriman"
        restoreFocus={() => trigger.current?.focus()}
      >
        {selected && (
          <>
            <DetailList
              items={[
                { label: "Jenis", value: alertType(selected) },
                {
                  label: "Keparahan",
                  value: <Severity value={selected.severity} />,
                },
                { label: "Sumber", value: selected.source || unavailable },
                { label: "Wilayah", value: alertRegion(selected) },
                {
                  label: "Dibuat",
                  value: <Timestamp value={selected.created_at} />,
                },
                { label: "Cakupan", value: scope(selected) },
                {
                  label: "Berhasil ke gateway",
                  value: number(selected.delivery_stats?.sent),
                },
                {
                  label: "Gagal",
                  value: number(selected.delivery_stats?.failed),
                },
                {
                  label: "Dry run",
                  value: number(selected.delivery_stats?.dry_run),
                },
                {
                  label: "Audio terkirim",
                  value: number(selected.delivery_stats?.voice_sent),
                },
              ]}
            />
            <h3>Ringkasan</h3>
            <p>{selected.summary || unavailable}</p>
            <h3>Rekomendasi</h3>
            <p>{selected.recommendation || unavailable}</p>
            {Boolean(selected.delivery_stats?.failed) && (
              <>
                <h3>Rincian kegagalan</h3>
                <p>
                  API riwayat menyediakan status dan jumlah gagal. Alasan
                  kegagalan per pesan belum tersedia.
                </p>
              </>
            )}
          </>
        )}
      </Drawer>
    </>
  );
}

export default function Notifications() {
  const [alerts, gateway, health] = useQueries({
    queries: [queries.alerts, queries.gateway, queries.health],
  });
  const whatsApp = gatewayState(gateway.data);
  return (
    <>
      <PageHeader
        title="Pusat notifikasi"
        icon={<Bell size={20} />}
        description="Tinjau peringatan, simulasi, dan hasil upaya pengiriman yang sudah dicatat."
      >
        <Refresh
          fetching={
            alerts.isFetching || gateway.isFetching || health.isFetching
          }
          onClick={() => {
            void Promise.all([
              alerts.refetch(),
              gateway.refetch(),
              health.refetch(),
            ]);
          }}
        />
      </PageHeader>
      <div className="page-stack">
        <Panel title="Layanan pengiriman">
          <DetailList
            items={[
              {
                label: "Gateway WhatsApp",
                value: (
                  <Badge tone={gateway.isError ? "bad" : whatsApp.tone}>
                    {gateway.isError ? "Tidak terjangkau" : whatsApp.label}
                  </Badge>
                ),
              },
              {
                label: "Backend",
                value: (
                  <Badge
                    tone={
                      health.isError
                        ? "bad"
                        : health.data?.status === "ok"
                          ? "good"
                          : "muted"
                    }
                  >
                    {health.isError
                      ? "Tidak terjangkau"
                      : health.data?.status === "ok"
                        ? "Aktif"
                        : unavailable}
                  </Badge>
                ),
              },
            ]}
          />
        </Panel>
        <Panel
          title="Riwayat peringatan"
          description="30 peringatan terakhir. Berhasil berarti permintaan diterima gateway."
        >
          <QueryBoundary query={alerts}>
            {({ items }) => <History items={items} />}
          </QueryBoundary>
        </Panel>
        <Unavailable>
          Pratinjau sebelum kirim, hitungan calon penerima, jeda, lanjutkan,
          kirim ulang, dan progres langsung belum didukung oleh API riwayat.
        </Unavailable>
      </div>
    </>
  );
}
