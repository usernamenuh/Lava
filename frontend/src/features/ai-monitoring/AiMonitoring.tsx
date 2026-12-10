import { useQuery } from "@tanstack/react-query";
import {
  ChartNoAxesCombined,
  MessageCircle,
  MessagesSquare,
} from "lucide-react";
import { queries } from "../../api/queries";
import { number } from "../../api/presentation";
import {
  EmptyState,
  MetricCard,
  PageHeader,
  Panel,
  QueryBoundary,
  Refresh,
  Timestamp,
  Unavailable,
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

export default function AiMonitoring() {
  const overview = useQuery(queries.overview);
  return (
    <>
      <PageHeader
        title="Performa AI"
        icon={<ChartNoAxesCombined size={20} />}
        description="Agregat penggunaan berdasarkan pesan yang tercatat di LAVA."
      >
        <Refresh
          fetching={overview.isFetching}
          onClick={() => {
            void overview.refetch();
          }}
        />
      </PageHeader>
      <QueryBoundary query={overview}>
        {({ kpi, generated_at }) => (
          <div className="page-stack">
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
            <Unavailable>
              API belum menyediakan telemetri keberhasilan jawaban, kegagalan
              transkripsi atau pemanggilan fungsi, latensi, token, dan
              pertanyaan tak terjawab.
            </Unavailable>
          </div>
        )}
      </QueryBoundary>
    </>
  );
}
