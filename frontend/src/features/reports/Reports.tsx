import { useMemo, useRef, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { ClipboardList, Inbox, Search } from "lucide-react";
import { DataTable } from "../../components/DataTable";
import {
  Badge,
  Button,
  DetailList,
  Drawer,
  EmptyState,
  PageHeader,
  Panel,
  Timestamp,
} from "../../components/ui";

type Complaint = {
  reference: string;
  title: string;
  category: string;
  area: string;
  receivedAt: string;
  message: string;
};

const sampleComplaints: Complaint[] = [
  {
    reference: "SIM-003",
    title: "Abu vulkanik menutupi halaman rumah",
    category: "Aktivitas gunung api",
    area: "Kecamatan Contoh Utara",
    receivedAt: "2026-12-08T09:25:00+07:00",
    message:
      "Sejak pagi warga melihat abu menempel di atap dan kendaraan. Abu terlihat lebih tebal di sisi jalan yang mengarah ke perbukitan.",
  },
  {
    reference: "SIM-002",
    title: "Jalan penghubung tertutup longsor",
    category: "Longsor",
    area: "Kecamatan Contoh Selatan",
    receivedAt: "2026-12-08T08:40:00+07:00",
    message:
      "Tanah dan batu menutup sebagian jalan penghubung setelah hujan. Warga mengirim pengaduan setelah melihat kendaraan berbalik arah.",
  },
  {
    reference: "SIM-001",
    title: "Getaran gempa dirasakan warga",
    category: "Gempa bumi",
    area: "Kecamatan Contoh Barat",
    receivedAt: "2026-12-07T19:10:00+07:00",
    message:
      "Warga merasakan getaran singkat di rumah. Beberapa orang melaporkan benda bergeser dari rak.",
  },
];

const categories = [
  ...new Set(sampleComplaints.map((item) => item.category)),
].sort((a, b) => a.localeCompare(b, "id"));

function ComplaintPreview() {
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const [selected, setSelected] = useState<Complaint>();
  const trigger = useRef<HTMLButtonElement | null>(null);
  const search = query.trim().toLocaleLowerCase("id");
  const results = sampleComplaints.filter(
    (item) =>
      (!category || item.category === category) &&
      [item.title, item.area, item.reference, item.category]
        .join(" ")
        .toLocaleLowerCase("id")
        .includes(search),
  );

  const columns = useMemo<ColumnDef<Complaint>[]>(
    () => [
      {
        accessorKey: "title",
        header: "Pengaduan",
        cell: ({ row }) => (
          <button
            type="button"
            className="table-action"
            onClick={(event) => {
              trigger.current = event.currentTarget;
              setSelected(row.original);
            }}
          >
            {row.original.title}
          </button>
        ),
      },
      {
        accessorKey: "category",
        header: "Jenis bencana",
        cell: ({ row }) => <Badge>{row.original.category}</Badge>,
      },
      { accessorKey: "area", header: "Wilayah" },
      {
        accessorKey: "receivedAt",
        header: "Waktu masuk",
        cell: ({ row }) => <Timestamp value={row.original.receivedAt} />,
      },
    ],
    [],
  );

  return (
    <>
      <div className="filter-bar">
        <label className="search-field">
          <Search size={16} aria-hidden="true" />
          <input
            type="search"
            aria-label="Cari pengaduan"
            placeholder="Cari judul, wilayah, atau nomor"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
        </label>
        <label className="field">
          <span className="sr-only">Jenis bencana</span>
          <select
            value={category}
            onChange={(event) => setCategory(event.target.value)}
          >
            <option value="">Semua jenis bencana</option>
            {categories.map((item) => (
              <option key={item}>{item}</option>
            ))}
          </select>
        </label>
      </div>
      <DataTable
        data={results}
        columns={columns}
        label="Daftar contoh pengaduan"
      />
      <Drawer
        open={Boolean(selected)}
        onOpenChange={(open) => {
          if (!open) setSelected(undefined);
        }}
        title={selected?.title ?? "Detail pengaduan"}
        description="Contoh simulasi pengaduan melalui chatbot WhatsApp."
        restoreFocus={() => trigger.current?.focus()}
      >
        {selected && (
          <>
            <DetailList
              items={[
                { label: "Nomor contoh", value: selected.reference },
                { label: "Jenis bencana", value: selected.category },
                { label: "Wilayah", value: selected.area },
                {
                  label: "Waktu masuk",
                  value: <Timestamp value={selected.receivedAt} />,
                },
                { label: "Kanal", value: "Chatbot WhatsApp" },
              ]}
            />
            <h3>Isi pengaduan</h3>
            <p>{selected.message}</p>
          </>
        )}
      </Drawer>
    </>
  );
}

export default function Reports() {
  const [showSamples, setShowSamples] = useState(false);

  return (
    <>
      <PageHeader
        title="Pengaduan masyarakat"
        description="Tinjau pengaduan bencana yang dibuat warga melalui chatbot WhatsApp."
        icon={<ClipboardList size={20} />}
      >
        <Button
          onClick={() => setShowSamples(!showSamples)}
          aria-controls="complaints-inbox"
          aria-expanded={showSamples}
        >
          {showSamples ? "Sembunyikan simulasi" : "Lihat contoh pengaduan"}
        </Button>
      </PageHeader>
      <div id="complaints-inbox">
        <Panel
          title="Daftar pengaduan"
          description={
            showSamples
              ? "Data simulasi untuk meninjau tampilan daftar dan detail."
              : undefined
          }
          action={showSamples ? <Badge tone="warn">Simulasi</Badge> : undefined}
        >
          {showSamples ? (
            <ComplaintPreview />
          ) : (
            <EmptyState
              icon={<Inbox size={25} />}
              title="Belum ada pengaduan masuk"
              description="Pengaduan warga akan muncul di sini setelah alur pelaporan chatbot WhatsApp terhubung."
            />
          )}
        </Panel>
      </div>
    </>
  );
}
