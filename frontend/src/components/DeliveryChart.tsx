import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { deliveryByDay } from "../api/presentation";
import { number } from "../api/presentation";

export default function DeliveryChart({
  data,
}: {
  data: ReturnType<typeof deliveryByDay>;
}) {
  return (
    <>
      <div className="chart-frame" aria-hidden="true">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart
            accessibilityLayer={false}
            data={data}
            margin={{ top: 9, right: 8, bottom: 0, left: -17 }}
          >
            <CartesianGrid
              vertical={false}
              stroke="var(--line)"
              strokeDasharray="3 3"
            />
            <XAxis
              dataKey="day"
              tickLine={false}
              axisLine={false}
              tick={{ fill: "var(--muted)", fontSize: 11 }}
            />
            <YAxis
              allowDecimals={false}
              tickLine={false}
              axisLine={false}
              tick={{ fill: "var(--muted)", fontSize: 11 }}
            />
            <Tooltip
              contentStyle={{
                background: "var(--paper)",
                color: "var(--text)",
                border: "1px solid var(--line-strong)",
                borderRadius: 9,
              }}
            />
            <Bar
              dataKey="sent"
              name="Berhasil ke gateway"
              fill="var(--chart-sent)"
              radius={[4, 4, 0, 0]}
            />
            <Bar
              dataKey="failed"
              name="Gagal"
              fill="var(--chart-failed)"
              radius={[4, 4, 0, 0]}
            />
          </BarChart>
        </ResponsiveContainer>
      </div>
      <div className="chart-legend" aria-hidden="true">
        <span>Berhasil ke gateway</span>
        <span>Gagal</span>
      </div>
      <details className="distribution-table">
        <summary>Tabel upaya per hari</summary>
        <div className="table-scroll" data-lenis-prevent>
          <table>
            <thead>
              <tr>
                <th scope="col">Tanggal</th>
                <th scope="col">Berhasil ke gateway</th>
                <th scope="col">Gagal</th>
              </tr>
            </thead>
            <tbody>
              {data.map(({ day, sent, failed }) => (
                <tr key={day}>
                  <td>{day}</td>
                  <td>{number(sent)}</td>
                  <td>{number(failed)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </>
  );
}
