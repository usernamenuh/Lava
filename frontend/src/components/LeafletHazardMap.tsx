import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import type { Subscriber, Volcano } from "../api/contracts";

export function haversineKm(
  lat1: number,
  lon1: number,
  lat2: number,
  lon2: number,
): number {
  const R = 6371;
  const dLat = ((lat2 - lat1) * Math.PI) / 180;
  const dLon = ((lon2 - lon1) * Math.PI) / 180;
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos((lat1 * Math.PI) / 180) *
      Math.cos((lat2 * Math.PI) / 180) *
      Math.sin(dLon / 2) ** 2;
  return R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

function escapeHtml(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function parseCoord(val: number | string | null | undefined): number | null {
  if (val == null || val === "") return null;
  const n = typeof val === "number" ? val : Number(val);
  return Number.isFinite(n) ? n : null;
}

const VOLCANO_COLORS: Record<number, { fill: string; label: string }> = {
  4: { fill: "#b91c1c", label: "Level IV (Awas)" },
  3: { fill: "#ea580c", label: "Level III (Siaga)" },
  2: { fill: "#d97706", label: "Level II (Waspada)" },
  1: { fill: "#15803d", label: "Level I (Normal)" },
};

export interface EpicenterSelection {
  lat: number;
  lng: number;
  radiusKm: number;
  label?: string;
}

interface LeafletHazardMapProps {
  subscribers: Subscriber[];
  volcanoes?: Volcano[];
  epicenter?: EpicenterSelection | null;
  onPickPoint?: (lat: number, lng: number) => void;
  focusPoint?: { lat: number; lng: number; zoom?: number } | null;
  height?: number;
  showSubscriberRadii?: boolean;
}

export function LeafletHazardMap({
  subscribers,
  volcanoes = [],
  epicenter = null,
  onPickPoint,
  focusPoint = null,
  height = 420,
  showSubscriberRadii = true,
}: LeafletHazardMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const layerGroupRef = useRef<L.LayerGroup | null>(null);
  const hasAutoFittedRef = useRef(false);
  const onPickRef = useRef(onPickPoint);
  onPickRef.current = onPickPoint;

  // Initialize Leaflet map once
  useEffect(() => {
    const el = containerRef.current;
    if (!el || mapRef.current) return;

    const map = L.map(el, {
      center: [-6.9175, 107.6191],
      zoom: 6,
      scrollWheelZoom: true,
    });

    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution:
        '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a>',
      maxZoom: 18,
    }).addTo(map);

    const group = L.layerGroup().addTo(map);
    mapRef.current = map;
    layerGroupRef.current = group;

    map.on("click", (event: L.LeafletMouseEvent) => {
      if (onPickRef.current) {
        onPickRef.current(
          Number(event.latlng.lat.toFixed(5)),
          Number(event.latlng.lng.toFixed(5)),
        );
      }
    });

    // Guard layout resize after panel mount
    const resizeTimer = window.setTimeout(() => {
      map.invalidateSize();
    }, 180);

    return () => {
      window.clearTimeout(resizeTimer);
      map.remove();
      mapRef.current = null;
      layerGroupRef.current = null;
      hasAutoFittedRef.current = false;
    };
  }, []);

  // Re-render markers and impact circles when data or epicenter changes
  useEffect(() => {
    const map = mapRef.current;
    const group = layerGroupRef.current;
    if (!map || !group) return;

    group.clearLayers();
    const boundsPoints: L.LatLngExpression[] = [];

    // 1. Render elevated MAGMA volcanoes
    for (const v of volcanoes) {
      const lat = parseCoord(v.latitude);
      const lng = parseCoord(v.longitude);
      if (lat == null || lng == null) continue;
      const lvl = v.status_level ?? 2;
      const meta = VOLCANO_COLORS[lvl] ?? VOLCANO_COLORS[2];
      const name = escapeHtml(v.name || v.code || "Gunung Api");
      const region = escapeHtml(
        [v.regency, v.province].filter(Boolean).join(", ") || "-",
      );

      L.circleMarker([lat, lng], {
        radius: lvl >= 3 ? 8 : 6,
        color: "#ffffff",
        weight: 2,
        fillColor: meta.fill,
        fillOpacity: 0.92,
      })
        .bindPopup(
          `<div class="leaflet-lava-popup">` +
            `<strong>🌋 Gunung ${name}</strong><br/>` +
            `<span>Status: ${escapeHtml(meta.label)}</span><br/>` +
            `<span>Wilayah: ${region}</span>` +
            `</div>`,
        )
        .addTo(group);
    }

    // 2. Render epicenter & impact radius circle (simulation/testing mode)
    if (epicenter) {
      const radiusMeters = Math.max(1, epicenter.radiusKm) * 1000;
      L.circle([epicenter.lat, epicenter.lng], {
        radius: radiusMeters,
        color: "#c81e1e",
        weight: 2,
        fillColor: "#ef4444",
        fillOpacity: 0.16,
      }).addTo(group);

      const epicenterIcon = L.divIcon({
        className: "lava-epicenter-pin",
        html: '<span class="lava-epicenter-dot"></span>',
        iconSize: [22, 22],
        iconAnchor: [11, 11],
      });

      L.marker([epicenter.lat, epicenter.lng], { icon: epicenterIcon })
        .bindPopup(
          `<div class="leaflet-lava-popup">` +
            `<strong>🎯 Pusat Simulasi / Kejadian</strong><br/>` +
            `${epicenter.label ? `<span>${escapeHtml(epicenter.label)}</span><br/>` : ""}` +
            `<span>Koordinat: ${epicenter.lat.toFixed(5)}, ${epicenter.lng.toFixed(5)}</span><br/>` +
            `<span>Radius terdampak: ${epicenter.radiusKm} km</span>` +
            `</div>`,
        )
        .addTo(group);

      boundsPoints.push([epicenter.lat, epicenter.lng]);
    }

    // 3. Render consented WhatsApp location subscribers
    for (const sub of subscribers) {
      const insideEpicenter =
        epicenter != null &&
        sub.alert_active &&
        haversineKm(epicenter.lat, epicenter.lng, sub.latitude, sub.longitude) <=
          Math.max(epicenter.radiusKm, sub.alert_radius_km || 50);

      if (showSubscriberRadii && sub.alert_active && !epicenter) {
        L.circle([sub.latitude, sub.longitude], {
          radius: Math.max(5, sub.alert_radius_km || 50) * 1000,
          color: "#0f766e",
          weight: 1,
          dashArray: "5 5",
          fillColor: "#14b8a6",
          fillOpacity: 0.06,
        }).addTo(group);
      }

      const pinColor = !sub.alert_active
        ? "#64748b"
        : insideEpicenter
          ? "#dc2626"
          : "#0f766e";

      const distNote = epicenter
        ? `<br/><span>Jarak ke pusat: ${haversineKm(
            epicenter.lat,
            epicenter.lng,
            sub.latitude,
            sub.longitude,
          ).toFixed(1)} km ${insideEpicenter ? "(TERDAMPAK)" : "(di luar radius)"}</span>`
        : "";

      L.circleMarker([sub.latitude, sub.longitude], {
        radius: insideEpicenter ? 9 : 7,
        color: "#ffffff",
        weight: 2.5,
        fillColor: pinColor,
        fillOpacity: 0.95,
      })
        .bindPopup(
          `<div class="leaflet-lava-popup">` +
            `<strong>📍 ${escapeHtml(sub.locality_name || sub.regency || "Lokasi Terdaftar")}</strong><br/>` +
            `<span>Pengguna: ${escapeHtml(sub.display_name || sub.phone_masked)} (${escapeHtml(sub.phone_masked)})</span><br/>` +
            `<span>Status: ${sub.alert_active ? "Peringatan Aktif" : "Nonaktif"} · Radius ${sub.alert_radius_km} km</span><br/>` +
            `<span>Bahasa: ${escapeHtml((sub.preferred_language || "id").toUpperCase())}${sub.voice_alert_enabled ? " · Voice Note" : ""}</span>` +
            distNote +
            `</div>`,
        )
        .addTo(group);

      boundsPoints.push([sub.latitude, sub.longitude]);
    }

    if (!hasAutoFittedRef.current && boundsPoints.length > 0) {
      hasAutoFittedRef.current = true;
      if (boundsPoints.length === 1) {
        map.setView(boundsPoints[0], 10);
      } else {
        map.fitBounds(L.latLngBounds(boundsPoints), {
          padding: [36, 36],
          maxZoom: 11,
        });
      }
    }
  }, [subscribers, volcanoes, epicenter, showSubscriberRadii]);

  // Smooth pan/zoom when caller selects a specific focus coordinate
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !focusPoint) return;
    map.flyTo([focusPoint.lat, focusPoint.lng], focusPoint.zoom ?? 10, {
      duration: 0.65,
    });
  }, [focusPoint]);

  return (
    <div className="leaflet-shell">
      <div
        ref={containerRef}
        className={`leaflet-canvas${onPickPoint ? " is-pickable" : ""}`}
        style={{ height }}
        aria-label="Peta sebaran lokasi pengguna dan gunung api Leaflet"
      />
      <div className="leaflet-legend">
        <span>
          <i className="legend-dot" style={{ background: "#0f766e" }} />
          Pengguna aktif
        </span>
        {epicenter && (
          <span>
            <i className="legend-dot" style={{ background: "#dc2626" }} />
            Pusat / terdampak simulasi
          </span>
        )}
        <span>
          <i className="legend-dot" style={{ background: "#b91c1c" }} />
          Gunung Awas (IV)
        </span>
        <span>
          <i className="legend-dot" style={{ background: "#ea580c" }} />
          Gunung Siaga (III)
        </span>
        <span>
          <i className="legend-dot" style={{ background: "#d97706" }} />
          Gunung Waspada (II)
        </span>
        {onPickPoint && (
          <span className="legend-tip">Klik peta untuk memindahkan titik bencana</span>
        )}
      </div>
    </div>
  );
}
