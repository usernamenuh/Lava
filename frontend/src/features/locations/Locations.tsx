import { useQuery } from "@tanstack/react-query";
import { MapPin, UsersRound } from "lucide-react";
import { queries } from "../../api/queries";
import { number, unavailable } from "../../api/presentation";
import {
  DetailList,
  EmptyState,
  MetricCard,
  PageHeader,
  Panel,
  QueryBoundary,
  Refresh,
  Timestamp,
} from "../../components/ui";

export default function Locations() {
  const overview = useQuery(queries.overview);
  return (
    <>
      <PageHeader
        title="Lokasi pengguna"
        description="Ringkasan pelanggan yang menyetujui dan mengaktifkan notifikasi."
        icon={<MapPin size={20} />}
      >
        <Refresh
          fetching={overview.isFetching}
          onClick={() => {
            void overview.refetch();
          }}
        />
      </PageHeader>
      <div className="dash-columns">
        <Panel title="Pelanggan notifikasi">
          <QueryBoundary query={overview}>
            {({ kpi, generated_at }) => (
              <>
                <MetricCard
                  icon={<UsersRound size={18} />}
                  label="Pelanggan aktif"
                  value={number(kpi.active_location_subscribers)}
                  accent="lava"
                />
                <DetailList
                  items={[
                    {
                      label: "Ringkasan dibuat",
                      value: <Timestamp value={generated_at} />,
                    },
                    { label: "Rincian persetujuan", value: unavailable },
                    { label: "Perubahan data pelanggan", value: unavailable },
                  ]}
                />
              </>
            )}
          </QueryBoundary>
        </Panel>
        <Panel title="Distribusi wilayah">
          <EmptyState
            icon={<MapPin size={24} />}
            title="Belum didukung oleh API"
            description="Agregat provinsi dan kabupaten akan tersedia saat backend menyediakan data wilayah tanpa koordinat individual."
          />
        </Panel>
      </div>
    </>
  );
}
