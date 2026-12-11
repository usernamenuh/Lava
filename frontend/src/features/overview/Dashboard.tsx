import { lazy, Suspense } from "react";
import {
  Activity,
  ArrowRight,
  ArrowUpRight,
  BellRing,
  CircleCheck,
  CircleX,
  Database,
  MessageCircle,
  Radio,
  UsersRound,
} from "lucide-react";
import { useQueries } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { queries } from "../../api/queries";
import {
  alertTitle,
  alertType,
  deliveryActivityByDay,
  deliveryTotals,
  gatewayState,
  magmaState,
  number,
} from "../../api/presentation";
import {
  Badge,
  EmptyState,
  MetricCard,
  Panel,
  QueryBoundary,
  Refresh,
  Skeleton,
  Timestamp,
} from "../../components/ui";

import { useCinematicPhoto } from "../../design-system/motion/useCinematicPhoto";

const DeliveryChart = lazy(() => import("../../components/DeliveryChart"));

export default function Dashboard() {
  const scene = useCinematicPhoto();
  const [overview, alerts, health, gateway] = useQueries({
    queries: [
      queries.overview,
      queries.alerts,
      queries.health,
      queries.gateway,
    ],
  });
  const whatsapp = gatewayState(gateway.data);
  const magma = magmaState(health.data?.magma_auth, health.isError);
  const totals = alerts.data ? deliveryTotals(alerts.data.items) : undefined;
  const fetching = [overview, alerts, health, gateway].some(
    (query) => query.isFetching,
  );

  return (
    <div className="page-stack">
      <section className="dash-hero" ref={scene}>
        <div className="hero-landscape" aria-hidden="true">
          <img
            src="/volcano.webp"
            alt=""
            width="1440"
            height="960"
            data-lava-photo
          />
        </div>
        <div className="hero-copy">
          <div className="hero-kicker">
            <Activity size={15} /> Ringkasan operasional
          </div>
          <h1>Pusat pemantauan LAVA</h1>
          <p>
            Pantau aktivitas layanan, pengiriman WhatsApp, dan peringatan
            kebencanaan.
          </p>
          <div className="hero-meta">
            Ringkasan dibuat <Timestamp value={overview.data?.generated_at} />
          </div>
        </div>
        <Refresh
          fetching={fetching}
          onClick={() => {
            void Promise.all([
              overview.refetch(),
              alerts.refetch(),
              health.refetch(),
              gateway.refetch(),
            ]);
          }}
        />
      </section>

      <QueryBoundary query={overview}>
        {({ kpi }) => (
          <div className="metric-grid" aria-label="Metrik operasional">
            <MetricCard
              icon={<MessageCircle size={17} />}
              label="Sesi WhatsApp"
              value={number(kpi.total_whatsapp_users)}
              hint="Total sesi tercatat"
              accent="lava"
            />
            <MetricCard
              icon={<UsersRound size={17} />}
              label="Pengguna lokasi aktif"
              value={number(kpi.active_location_subscribers)}
              hint="Notifikasi diaktifkan"
            />
            <MetricCard
              icon={<BellRing size={17} />}
              label="Peringatan tercatat"
              value={number(kpi.total_disaster_alerts)}
              hint="Total di basis data"
            />
            <MetricCard
              icon={<CircleCheck size={17} />}
              label="Berhasil ke gateway"
              value={number(totals?.sent)}
              hint="100 peringatan terakhir"
              accent="good"
            />
            <MetricCard
              icon={<CircleX size={17} />}
              label="Pengiriman gagal"
              value={number(totals?.failed)}
              hint="100 peringatan terakhir"
              accent="bad"
            />
          </div>
        )}
      </QueryBoundary>

      <div className="dash-columns">
        <Panel
          title="Aktivitas pengiriman"
          description="Peringatan nyata & upaya kirim 7 hari terakhir · WIB"
        >
          <QueryBoundary query={alerts}>
            {({ items }) => {
              const data = deliveryActivityByDay(items, 7);
              return data.length ? (
                <Suspense fallback={<Skeleton label="Memuat grafik" />}>
                  <DeliveryChart data={data} />
                </Suspense>
              ) : (
                <EmptyState
                  title="Belum ada aktivitas pengiriman nyata"
                  description="Upaya simulasi dan dry run dikecualikan dari grafik."
                />
              );
            }}
          </QueryBoundary>
        </Panel>
        <Panel
          title="Kesehatan sistem"
          description="Status layanan dari endpoint yang tersedia"
        >
          <dl className="health-list">
            <div>
              <dt>
                <Activity size={15} />
                Backend FastAPI
              </dt>
              <dd>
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
                      : "Belum tersedia"}
                </Badge>
              </dd>
            </div>
            <div>
              <dt>
                <MessageCircle size={15} />
                Gateway WhatsApp
              </dt>
              <dd>
                <Badge tone={gateway.isError ? "bad" : whatsapp.tone}>
                  {gateway.isError ? "Tidak terjangkau" : whatsapp.label}
                </Badge>
              </dd>
            </div>
            <div>
              <dt>
                <Database size={15} />
                Koneksi MAGMA
              </dt>
              <dd>
                <Badge tone={magma.tone}>{magma.label}</Badge>
              </dd>
            </div>
            <div>
              <dt>
                <Radio size={15} />
                Monitor peringatan
              </dt>
              <dd>
                <Badge
                  tone={
                    health.data?.alert_monitor_enabled && !health.isError
                      ? "good"
                      : "muted"
                  }
                >
                  {health.isError ||
                  health.data?.alert_monitor_enabled === undefined
                    ? "Belum tersedia"
                    : health.data.alert_monitor_enabled
                      ? "Aktif"
                      : "Nonaktif"}
                </Badge>
              </dd>
            </div>
          </dl>
          <Link className="text-link" to="/monitoring">
            Buka monitoring bencana <ArrowUpRight size={14} />
          </Link>
        </Panel>
      </div>

      <Panel
        title="Peringatan terbaru"
        action={
          <Link className="text-link" to="/notifications">
            Lihat riwayat <ArrowRight size={14} />
          </Link>
        }
      >
        <QueryBoundary query={alerts}>
          {({ items }) =>
            items.length ? (
              <div
                className="table-scroll"
                data-lenis-prevent
                role="region"
                tabIndex={0}
                aria-label="Peringatan terbaru"
              >
                <table>
                  <thead>
                    <tr>
                      <th scope="col">Peringatan</th>
                      <th scope="col">Jenis</th>
                      <th scope="col">Waktu</th>
                      <th scope="col">Cakupan</th>
                    </tr>
                  </thead>
                  <tbody>
                    {items.slice(0, 5).map((item) => (
                      <tr key={item.id}>
                        <td>{alertTitle(item)}</td>
                        <td>{alertType(item)}</td>
                        <td>
                          <Timestamp value={item.created_at} />
                        </td>
                        <td>
                          <Badge tone={item.is_simulation ? "warn" : "neutral"}>
                            {item.is_simulation === undefined
                              ? "Tidak diketahui"
                              : item.is_simulation
                                ? "Simulasi"
                                : "Riil"}
                          </Badge>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <EmptyState title="Belum ada peringatan tercatat" />
            )
          }
        </QueryBoundary>
      </Panel>
    </div>
  );
}
