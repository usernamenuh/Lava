import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { useMutation, useQueries, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import {
  AlertTriangle,
  Bell,
  CheckCircle2,
  MapPin,
  Search,
  Send,
} from "lucide-react";
import { api, type TriggerAlertPayload } from "../../api/client";
import type {
  Alert,
  Subscriber,
  TriggerAlertResponse,
} from "../../api/contracts";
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
  haversineKm,
  LeafletHazardMap,
} from "../../components/LeafletHazardMap";
import {
  Badge,
  Button,
  DetailList,
  Drawer,
  PageHeader,
  Panel,
  QueryBoundary,
  Refresh,
  Timestamp,
} from "../../components/ui";

const severityNames: Record<string, string> = {
  info: "Informasi",
  advisory: "Imbauan",
  warning: "Peringatan",
  critical: "Kritis",
};

interface DisasterPreset {
  id: string;
  label: string;
  disaster_type: string;
  severity: string;
  title: string;
  summary: string;
  recommendation: string;
  latitude: number;
  longitude: number;
  radius_km: number;
  affected_regency: string;
  affected_province: string;
  volcano_code?: string;
  volcano_name?: string;
}

const DISASTER_PRESETS: DisasterPreset[] = [
  {
    id: "bandung-quake",
    label: "Bandung Raya (Gempa)",
    disaster_type: "earthquake",
    severity: "warning",
    title: "Uji Peringatan Gempa Bumi Wilayah Bandung Raya",
    summary:
      "Simulasi kejadian gempa bumi signifikan M 5,6 pada kedalaman 10 km di wilayah Bandung Raya. Tidak berpotensi tsunami, waspadai gempa susulan.",
    recommendation:
      "Tetap tenang, jauhi kaca dan bangunan retak, berlindung di bawah meja kokoh (Drop, Cover, Hold On), dan pantau informasi resmi PVMBG & BMKG.",
    latitude: -6.9175,
    longitude: 107.6191,
    radius_km: 35,
    affected_regency: "Kota Bandung",
    affected_province: "Jawa Barat",
  },
  {
    id: "sumedang-landslide",
    label: "Sumedang (Longsor)",
    disaster_type: "ground_movement",
    severity: "warning",
    title: "Uji Peringatan Gerakan Tanah Wilayah Sumedang",
    summary:
      "Simulasi peningkatan potensi gerakan tanah / tanah longsor di kawasan perbukitan Kabupaten Sumedang akibat curah hujan intensitas tinggi.",
    recommendation:
      "Waspadai retakan tanah baru, rembesan air keruh di lereng, dan pohon miring. Segera menjauh ke area datar yang stabil serta lapor ke BPBD setempat.",
    latitude: -6.9149,
    longitude: 107.8203,
    radius_km: 25,
    affected_regency: "Sumedang",
    affected_province: "Jawa Barat",
  },
  {
    id: "tangkuban-parahu",
    label: "G. Tangkuban Parahu",
    disaster_type: "volcano_eruption",
    severity: "critical",
    title: "Uji Peringatan Erupsi Gunung Tangkuban Parahu",
    summary:
      "Simulasi erupsi freatik Gunung Tangkuban Parahu dengan kolom abu teramati sekitar 500 m di atas puncak condong ke arah selatan.",
    recommendation:
      "Masyarakat dan wisatawan diimbau menjauhi kawah dalam radius 3 km, gunakan masker dan kacamata saat terjadi hujan abu, serta ikuti arahan PVMBG dan BPBD.",
    latitude: -6.77,
    longitude: 107.6,
    radius_km: 35,
    affected_regency: "Bandung Barat",
    affected_province: "Jawa Barat",
    volcano_code: "TPR",
    volcano_name: "Tangkuban Parahu",
  },
  {
    id: "merapi",
    label: "G. Merapi (Siaga)",
    disaster_type: "volcano_eruption",
    severity: "critical",
    title: "Uji Peringatan Erupsi Gunung Merapi",
    summary:
      "Simulasi awan panas guguran Gunung Merapi sejauh 4 km ke arah barat daya menuju hulu Kali Bebeng.",
    recommendation:
      "Jauhi zona bahaya pada rekomendasi resmi PVMBG (sektor selatan-barat daya hingga 7 km), siapkan masker, dan ikuti arahan evakuasi BPBD.",
    latitude: -7.5407,
    longitude: 110.4457,
    radius_km: 40,
    affected_regency: "Sleman",
    affected_province: "DI Yogyakarta",
    volcano_code: "MER",
    volcano_name: "Merapi",
  },
  {
    id: "semeru",
    label: "G. Semeru (Siaga)",
    disaster_type: "volcano_eruption",
    severity: "critical",
    title: "Uji Peringatan Erupsi Gunung Semeru",
    summary:
      "Simulasi peningkatan erupsi Gunung Semeru disertai potensi awan panas guguran di sepanjang Besuk Kobokan.",
    recommendation:
      "Hindari aktivitas di sektor tenggara sepanjang Besuk Kobokan sejauh 13 km dan radius 5 km dari puncak. Ikuti arahan evakuasi BPBD Lumajang.",
    latitude: -8.1077,
    longitude: 112.9224,
    radius_km: 45,
    affected_regency: "Lumajang",
    affected_province: "Jawa Timur",
    volcano_code: "SMR",
    volcano_name: "Semeru",
  },
];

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

function estimateMatchedSubscribers(
  subscribers: Subscriber[],
  params: {
    lat: number;
    lng: number;
    radiusKm: number;
    regency: string;
    province: string;
    broadcastAll: boolean;
  },
): Subscriber[] {
  const active = subscribers.filter((s) => s.consent_given && s.alert_active);
  if (params.broadcastAll) return active;
  const reg = params.regency.trim().toLowerCase();
  const prov = params.province.trim().toLowerCase();
  return active.filter((sub) => {
    const dist = haversineKm(params.lat, params.lng, sub.latitude, sub.longitude);
    const effectiveRadius = Math.max(params.radiusKm, sub.alert_radius_km || 50);
    if (dist <= effectiveRadius) return true;
    const subReg = (sub.regency || sub.locality_name || "").toLowerCase();
    const subProv = (sub.province || "").toLowerCase();
    if (reg && subReg && (reg.includes(subReg) || subReg.includes(reg)))
      return true;
    if (prov && subProv && (prov.includes(subProv) || subProv.includes(prov)))
      return true;
    return false;
  });
}

function AlertSimulator({
  subscribers,
  volcanoes,
}: {
  subscribers: Subscriber[];
  volcanoes: {
    code?: string | null;
    name?: string | null;
    status_level?: number | null;
    province?: string | null;
    regency?: string | null;
    latitude?: number | string | null;
    longitude?: number | string | null;
  }[];
}) {
  const [searchParams] = useSearchParams();
  const queryClient = useQueryClient();

  const initialPreset = DISASTER_PRESETS[0];
  const [disasterType, setDisasterType] = useState(initialPreset.disaster_type);
  const [severity, setSeverity] = useState(initialPreset.severity);
  const [title, setTitle] = useState(initialPreset.title);
  const [summary, setSummary] = useState(initialPreset.summary);
  const [recommendation, setRecommendation] = useState(
    initialPreset.recommendation,
  );
  const [latitude, setLatitude] = useState(initialPreset.latitude);
  const [longitude, setLongitude] = useState(initialPreset.longitude);
  const [radiusKm, setRadiusKm] = useState(initialPreset.radius_km);
  const [affectedRegency, setAffectedRegency] = useState(
    initialPreset.affected_regency,
  );
  const [affectedProvince, setAffectedProvince] = useState(
    initialPreset.affected_province,
  );
  const [volcanoCode, setVolcanoCode] = useState<string>("");
  const [volcanoName, setVolcanoName] = useState<string>("");
  const [isSimulation, setIsSimulation] = useState(true);
  const [dryRun, setDryRun] = useState(false);
  const [broadcastAll, setBroadcastAll] = useState(false);
  const [focusPoint, setFocusPoint] = useState<{
    lat: number;
    lng: number;
    zoom?: number;
  } | null>(null);
  const [lastResult, setLastResult] = useState<TriggerAlertResponse | null>(
    null,
  );
  const [formError, setFormError] = useState<string | null>(null);

  // Allow pre-filling coordinates when navigated from /locations "Uji alert"
  useEffect(() => {
    const pLat = Number(searchParams.get("lat"));
    const pLng = Number(searchParams.get("lng"));
    if (Number.isFinite(pLat) && Number.isFinite(pLng) && (pLat !== 0 || pLng !== 0)) {
      const region = searchParams.get("region") || "";
      const prov = searchParams.get("province") || "";
      const label = searchParams.get("label") || region || "Wilayah Terpilih";
      setLatitude(Number(pLat.toFixed(5)));
      setLongitude(Number(pLng.toFixed(5)));
      setAffectedRegency(region);
      setAffectedProvince(prov);
      setTitle(`Uji Peringatan Bencana Wilayah ${label}`);
      setRadiusKm(30);
      setFocusPoint({ lat: pLat, lng: pLng, zoom: 11 });
    }
  }, [searchParams]);

  const applyPreset = (preset: DisasterPreset) => {
    setDisasterType(preset.disaster_type);
    setSeverity(preset.severity);
    setTitle(preset.title);
    setSummary(preset.summary);
    setRecommendation(preset.recommendation);
    setLatitude(preset.latitude);
    setLongitude(preset.longitude);
    setRadiusKm(preset.radius_km);
    setAffectedRegency(preset.affected_regency);
    setAffectedProvince(preset.affected_province);
    setVolcanoCode(preset.volcano_code || "");
    setVolcanoName(preset.volcano_name || "");
    setFocusPoint({ lat: preset.latitude, lng: preset.longitude, zoom: 10 });
    setFormError(null);
  };

  const estimatedRecipients = useMemo(
    () =>
      estimateMatchedSubscribers(subscribers, {
        lat: latitude,
        lng: longitude,
        radiusKm,
        regency: affectedRegency,
        province: affectedProvince,
        broadcastAll,
      }),
    [
      subscribers,
      latitude,
      longitude,
      radiusKm,
      affectedRegency,
      affectedProvince,
      broadcastAll,
    ],
  );

  const triggerMutation = useMutation({
    mutationFn: (payload: TriggerAlertPayload) => api.triggerAlert(payload),
    onSuccess: (res) => {
      setLastResult(res);
      setFormError(null);
      void queryClient.invalidateQueries({ queryKey: ["lava", "alerts"] });
      void queryClient.invalidateQueries({ queryKey: ["lava", "overview"] });
    },
    onError: (err) => {
      setFormError(
        err instanceof Error
          ? err.message
          : "Gagal mengirim peringatan uji ke backend.",
      );
    },
  });

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    if (!title.trim() || !summary.trim()) {
      setFormError("Judul peringatan dan ringkasan kejadian wajib diisi.");
      return;
    }
    setFormError(null);
    triggerMutation.mutate({
      disaster_type: disasterType,
      severity,
      title: title.trim(),
      summary: summary.trim(),
      recommendation: recommendation.trim() || undefined,
      latitude,
      longitude,
      radius_km: radiusKm,
      affected_regency: affectedRegency.trim() || undefined,
      affected_province: affectedProvince.trim() || undefined,
      volcano_code: volcanoCode.trim() || undefined,
      volcano_name: volcanoName.trim() || undefined,
      source: isSimulation
        ? "PVMBG - Simulasi Demo LAVA"
        : "PVMBG - LAVA Admin",
      is_simulation: isSimulation,
      broadcast_all: broadcastAll,
      dry_run: dryRun,
    });
  };

  return (
    <Panel
      title="Simulasi & uji kirim peringatan bencana berbasis wilayah"
      description="Klik titik bencana pada peta Leaflet atau pilih preset wilayah. Sistem akan mencocokkan pengguna yang sudah menyetujui lokasi (SETUJU) dan mengirim peringatan WhatsApp sesuai bahasa pilihan mereka."
    >
      <div className="preset-bar">
        <span className="preset-label">Preset cepat:</span>
        <div className="preset-chips">
          {DISASTER_PRESETS.map((preset) => (
            <button
              key={preset.id}
              type="button"
              className="preset-chip"
              onClick={() => applyPreset(preset)}
            >
              <MapPin size={12} />
              {preset.label}
            </button>
          ))}
        </div>
      </div>

      <div className="alert-sim-grid">
        <div className="alert-sim-map">
          <LeafletHazardMap
            subscribers={subscribers}
            volcanoes={volcanoes}
            epicenter={{
              lat: latitude,
              lng: longitude,
              radiusKm,
              label: affectedRegency || title,
            }}
            focusPoint={focusPoint}
            onPickPoint={(lat, lng) => {
              setLatitude(lat);
              setLongitude(lng);
            }}
            height={440}
            showSubscriberRadii={false}
          />
          <div className="recipient-preview">
            <div>
              <strong>
                Estimasi penerima di wilayah ini:{" "}
                {number(estimatedRecipients.length)} pengguna aktif
              </strong>
              <p>
                {estimatedRecipients.length > 0
                  ? estimatedRecipients
                      .map(
                        (u) =>
                          `${u.locality_name || u.regency || u.phone_masked} (${(u.preferred_language || "id").toUpperCase()})`,
                      )
                      .join(" · ")
                  : "Belum ada pengguna aktif (SETUJU) dalam radius ini. Pastikan pengguna sudah membalas SETUJU setelah Share Location di WhatsApp."}
              </p>
            </div>
            <Badge
              tone={estimatedRecipients.length > 0 ? "good" : "warn"}
            >
              {estimatedRecipients.length > 0 ? "Siap kirim" : "0 cocok"}
            </Badge>
          </div>
        </div>

        <form className="alert-sim-form" onSubmit={handleSubmit}>
          <div className="alert-form-row">
            <label className="field">
              <span>Jenis bencana</span>
              <select
                value={disasterType}
                onChange={(e) => setDisasterType(e.target.value)}
              >
                <option value="volcano_eruption">Erupsi gunung api</option>
                <option value="volcano_status">Kenaikan status gunung</option>
                <option value="earthquake">Gempa bumi / tsunami</option>
                <option value="ground_movement">Gerakan tanah / longsor</option>
                <option value="manual">Peringatan manual</option>
              </select>
            </label>
            <label className="field">
              <span>Tingkat keparahan</span>
              <select
                value={severity}
                onChange={(e) => setSeverity(e.target.value)}
              >
                <option value="critical">Kritis (Darurat)</option>
                <option value="warning">Peringatan Dini</option>
                <option value="advisory">Imbauan Kewaspadaan</option>
                <option value="info">Informasi</option>
              </select>
            </label>
          </div>

          <label className="field">
            <span>Judul peringatan</span>
            <input
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Contoh: Uji Peringatan Gempa Bumi Wilayah Bandung Raya"
              required
            />
          </label>

          <label className="field">
            <span>Ringkasan kejadian</span>
            <textarea
              rows={3}
              value={summary}
              onChange={(e) => setSummary(e.target.value)}
              placeholder="Jelaskan kejadian bencana, magnitudo/tinggi kolom abu, dan lokasi terdampak..."
              required
            />
          </label>

          <label className="field">
            <span>Rekomendasi keselamatan (PVMBG / BPBD)</span>
            <textarea
              rows={2}
              value={recommendation}
              onChange={(e) => setRecommendation(e.target.value)}
              placeholder="Instruksi evakuasi, jarak radius bahaya, penggunaan masker, dll."
            />
          </label>

          <div className="alert-form-row three-col">
            <label className="field">
              <span>Latitude</span>
              <input
                type="number"
                step="0.00001"
                value={latitude}
                onChange={(e) => setLatitude(Number(e.target.value))}
                required
              />
            </label>
            <label className="field">
              <span>Longitude</span>
              <input
                type="number"
                step="0.00001"
                value={longitude}
                onChange={(e) => setLongitude(Number(e.target.value))}
                required
              />
            </label>
            <label className="field">
              <span>Radius ({radiusKm} km)</span>
              <input
                type="number"
                min={1}
                max={500}
                value={radiusKm}
                onChange={(e) =>
                  setRadiusKm(Math.max(1, Math.min(500, Number(e.target.value) || 1)))
                }
              />
            </label>
          </div>

          <input
            aria-label="Slider radius terdampak dalam kilometer"
            className="radius-slider"
            type="range"
            min={5}
            max={200}
            step={5}
            value={Math.min(200, radiusKm)}
            onChange={(e) => setRadiusKm(Number(e.target.value))}
          />

          <div className="alert-form-row">
            <label className="field">
              <span>Kabupaten / Kota (opsional)</span>
              <input
                value={affectedRegency}
                onChange={(e) => setAffectedRegency(e.target.value)}
                placeholder="Mis. Kota Bandung, Sumedang"
              />
            </label>
            <label className="field">
              <span>Provinsi (opsional)</span>
              <input
                value={affectedProvince}
                onChange={(e) => setAffectedProvince(e.target.value)}
                placeholder="Mis. Jawa Barat"
              />
            </label>
          </div>

          <div className="sim-checkboxes">
            <label className="check-item">
              <input
                type="checkbox"
                checked={isSimulation}
                onChange={(e) => setIsSimulation(e.target.checked)}
              />
              <span>Labeli sebagai [SIMULASI DEMO]</span>
            </label>
            <label className="check-item">
              <input
                type="checkbox"
                checked={dryRun}
                onChange={(e) => setDryRun(e.target.checked)}
              />
              <span>Dry Run (uji pencocokan tanpa kirim WA)</span>
            </label>
            <label className="check-item">
              <input
                type="checkbox"
                checked={broadcastAll}
                onChange={(e) => setBroadcastAll(e.target.checked)}
              />
              <span>Kirim ke semua pengguna aktif (abaikan radius)</span>
            </label>
          </div>

          {formError && (
            <div className="form-alert tone-bad" role="alert">
              <AlertTriangle size={15} />
              <span>{formError}</span>
            </div>
          )}

          <div className="sim-submit-row">
            <Button
              type="submit"
              variant="primary"
              disabled={triggerMutation.isPending}
            >
              <Send size={15} />
              {triggerMutation.isPending
                ? "Mengirim peringatan..."
                : dryRun
                  ? "Jalankan Dry Run"
                  : isSimulation
                    ? "Kirim Peringatan Simulasi ke WhatsApp"
                    : "Kirim Peringatan Riil ke WhatsApp"}
            </Button>
          </div>

          {lastResult && (
            <div className="sim-result-box" role="status">
              <div className="sim-result-head">
                <CheckCircle2 size={16} />
                <strong>
                  Peringatan tercatat ({lastResult.matched_users} cocok ·{" "}
                  {lastResult.delivered} berhasil · {lastResult.failed} gagal)
                </strong>
              </div>
              {lastResult.deliveries.length === 0 ? (
                <p>
                  Tidak ada pengguna aktif dalam radius/wilayah yang dipilih.
                  Minta pengguna mengirim Share Location dan membalas SETUJU di
                  WhatsApp, atau aktifkan opsi &ldquo;Kirim ke semua pengguna
                  aktif&rdquo;.
                </p>
              ) : (
                <ul className="sim-delivery-list">
                  {lastResult.deliveries.map((d, idx) => (
                    <li key={`${d.phone_masked ?? idx}-${idx}`}>
                      <span className="mono">
                        {d.phone_masked || d.phone_number || "Pengguna"}
                      </span>{" "}
                      — {d.locality || "-"}
                      {d.distance_km != null
                        ? ` (${d.distance_km.toFixed(1)} km)`
                        : ""}{" "}
                      · bahasa {(d.language || "id").toUpperCase()} ·{" "}
                      <strong>{d.status}</strong>
                      {d.voice_sent ? " + Voice Note" : ""}
                      {d.error ? ` (${d.error})` : ""}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </form>
      </div>
    </Panel>
  );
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
          </>
        )}
      </Drawer>
    </>
  );
}

export default function Notifications() {
  const [alerts, gateway, health, subscribers, disasters] = useQueries({
    queries: [
      queries.alerts,
      queries.gateway,
      queries.health,
      queries.subscribers,
      queries.disasters,
    ],
  });
  const whatsApp = gatewayState(gateway.data);
  return (
    <>
      <PageHeader
        title="Pusat notifikasi"
        icon={<Bell size={20} />}
        description="Uji kirim peringatan kebencanaan berbasis wilayah (peta Leaflet) dan pantau riwayat pengiriman WhatsApp."
      >
        <Refresh
          fetching={
            alerts.isFetching ||
            gateway.isFetching ||
            health.isFetching ||
            subscribers.isFetching
          }
          onClick={() => {
            void Promise.all([
              alerts.refetch(),
              gateway.refetch(),
              health.refetch(),
              subscribers.refetch(),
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
              {
                label: "Pengguna aktif terdaftar",
                value: `${number(subscribers.data?.items.filter((s) => s.consent_given && s.alert_active).length ?? 0)} pengguna (${number(subscribers.data?.pending_consent_count ?? 0)} menunggu SETUJU)`,
              },
            ]}
          />
        </Panel>

        <AlertSimulator
          subscribers={subscribers.data?.items ?? []}
          volcanoes={disasters.data?.volcanoes?.elevated ?? []}
        />

        <Panel
          title="Riwayat peringatan"
          description="30 peringatan terakhir (riil maupun simulasi). Klik judul untuk melihat detail pengiriman."
        >
          <QueryBoundary query={alerts}>
            {({ items }) => <History items={items} />}
          </QueryBoundary>
        </Panel>
      </div>
    </>
  );
}
