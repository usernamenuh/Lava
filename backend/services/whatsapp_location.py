"""WhatsApp Share Location parser, reverse geocoder, and nearest volcano hazard evaluator."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Optional, Tuple

from geopy.exc import GeocoderServiceError, GeocoderTimedOut

from services.magma_client import (
    get_geohazard_location_awareness,
    get_mount_code,
    get_volcano_var_data,
    load_volcano_cache,
)
from utils.geo_location import PREDEFINED_INDONESIA_COORDINATES, geolocator
from utils.location_answers import haversine_km, nearest_volcanoes

logger = logging.getLogger(__name__)

STATUS_NAMES = {
    1: "Level I Normal",
    2: "Level II Waspada",
    3: "Level III Siaga",
    4: "Level IV Awas",
}

DEFAULT_DANGER_RADIUS = {
    1: 1.0,
    2: 3.0,
    3: 5.0,
    4: 7.0,
}

_LOC_TAG_RE = re.compile(
    r"\[LOKASI:\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)(?:,\s*([^\]]+))?\]",
    re.IGNORECASE,
)
_GMAPS_RE = re.compile(
    r"(?:q=|@|loc:)(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
_RAW_COORDS_RE = re.compile(r"(-?\d{1,2}(?:\.\d+)?)\s*,\s*(\d{2,3}(?:\.\d+)?)")


@dataclass
class ResolvedLocality:
    display_name: str
    regency: Optional[str] = None
    province: Optional[str] = None


def parse_whatsapp_coordinates(
    user_input: str,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    location_name: Optional[str] = None,
) -> Tuple[Optional[float], Optional[float], Optional[str]]:
    """Extract coordinates from explicit webhook params, [LOKASI] tag, Google Maps URL, or raw pair."""
    if latitude is not None and longitude is not None:
        try:
            lat, lon = float(latitude), float(longitude)
            if -90 <= lat <= 90 and -180 <= lon <= 180:
                return lat, lon, location_name
        except (ValueError, TypeError):
            pass

    text = (user_input or "").strip()
    if not text:
        return None, None, None

    m_tag = _LOC_TAG_RE.search(text)
    if m_tag:
        try:
            lat, lon = float(m_tag.group(1)), float(m_tag.group(2))
            tag_name = m_tag.group(3).strip() if m_tag.group(3) else None
            return lat, lon, tag_name or location_name
        except (ValueError, TypeError):
            pass

    m_gmaps = _GMAPS_RE.search(text)
    if m_gmaps:
        try:
            return float(m_gmaps.group(1)), float(m_gmaps.group(2)), location_name
        except (ValueError, TypeError):
            pass

    m_raw = _RAW_COORDS_RE.search(text)
    if m_raw:
        try:
            v1, v2 = float(m_raw.group(1)), float(m_raw.group(2))
            if -11.5 <= v1 <= 6.5 and 94.0 <= v2 <= 142.0:
                return v1, v2, location_name
            if 94.0 <= v1 <= 142.0 and -11.5 <= v2 <= 6.5:
                return v2, v1, location_name
        except (ValueError, TypeError):
            pass

    return None, None, None


def reverse_geocode_details(
    lat: float,
    lon: float,
    candidate_name: Optional[str] = None,
) -> ResolvedLocality:
    """Resolve human-readable locality plus structured regency and province."""
    regency: Optional[str] = None
    province: Optional[str] = None

    try:
        loc = geolocator.reverse(f"{lat}, {lon}", timeout=3, language="id")
        if loc and getattr(loc, "raw", None):
            addr = loc.raw.get("address", {})
            subdistrict = addr.get("subdistrict") or addr.get("municipality") or addr.get("district")
            village = addr.get("village") or addr.get("hamlet")
            regency = addr.get("county") or addr.get("city") or addr.get("town")
            province = addr.get("state")

            if subdistrict and regency:
                return ResolvedLocality(f"Kec. {subdistrict}, {regency}", regency, province)
            if village and regency:
                return ResolvedLocality(f"Desa {village}, {regency}", regency, province)
            if subdistrict and province:
                return ResolvedLocality(f"Kec. {subdistrict}, {province}", regency, province)
            if regency and province:
                return ResolvedLocality(f"{regency}, {province}", regency, province)

            parts = [p.strip() for p in (loc.address or "").split(",") if p.strip()]
            parts = [p for p in parts if not re.fullmatch(r"\d{5}", p) and p.lower() != "indonesia"]
            if parts:
                return ResolvedLocality(", ".join(parts[:2]), regency, province)
    except (GeocoderTimedOut, GeocoderServiceError, Exception) as exc:
        logger.debug("[LOCATION] Reverse geocode fallback for (%s, %s): %s", lat, lon, exc)

    if candidate_name and candidate_name.strip():
        return ResolvedLocality(candidate_name.strip(), regency, province)

    # Fast offline fallback to closest predefined Indonesian city/regency
    closest_city = None
    min_dist = 65.0
    for city_name, (c_lat, c_lon) in PREDEFINED_INDONESIA_COORDINATES.items():
        dist = haversine_km(lat, lon, c_lat, c_lon)
        if dist < min_dist:
            min_dist = dist
            closest_city = city_name.title()

    if closest_city:
        return ResolvedLocality(f"sekitar {closest_city}", closest_city, None)

    return ResolvedLocality(f"koordinat ({lat:.4f}, {lon:.4f})", None, None)


def get_volcano_danger_radius(volcano: dict) -> Tuple[float, str]:
    level = int(volcano.get("ga_status") or 1)
    default_radius = DEFAULT_DANGER_RADIUS.get(level, 3.0)
    code = volcano.get("ga_code")
    if not code:
        return default_radius, f"{default_radius:.1f} km"

    try:
        var_data = get_volcano_var_data(code)
        if isinstance(var_data, dict):
            lap = var_data.get("laporan_terakhir") or {}
            rekomendasi = lap.get("rekomendasi") or ""
            match = re.search(r"radius\s+(\d+(?:[.,]\d+)?)\s*(?:km|kilo)", rekomendasi, re.IGNORECASE)
            if match:
                parsed_r = float(match.group(1).replace(",", "."))
                return parsed_r, f"{parsed_r:.1f} km"
    except Exception:
        pass
    return default_radius, f"{default_radius:.1f} km"


def handle_whatsapp_location_query(
    lat: float,
    lon: float,
    candidate_name: Optional[str] = None,
    include_consent_prompt: bool = False,
) -> Tuple[str, str, list[dict], ResolvedLocality]:
    """Evaluate volcano proximity, danger radius, and geohazard awareness for a WhatsApp location."""
    resolved = reverse_geocode_details(lat, lon, candidate_name)
    volcano_list = get_mount_code() or load_volcano_cache() or []
    ranked = nearest_volcanoes(lat, lon, volcano_list, k=3)

    coords_str = f"{lat:.5f}, {lon:.5f}"
    maps_link = f"https://www.google.com/maps?q={lat:.5f},{lon:.5f}"

    if not ranked:
        lines = [
            f"Berdasarkan lokasi Anda di {resolved.display_name}:",
            f"Titik Koordinat: {coords_str}",
            f"Link Peta: {maps_link}\n",
            "Data pemantauan gunung api saat ini sedang tidak dapat diakses. Silakan coba beberapa saat lagi.",
        ]
        if include_consent_prompt:
            lines.append(_build_consent_prompt(resolved.display_name))
        return "\n".join(lines), "", [], resolved

    nearest, dist = ranked[0]
    name = nearest.get("ga_nama_gapi") or nearest.get("ga_code") or "Gunung Api"
    status_code = int(nearest.get("ga_status") or 1)
    status_str = STATUS_NAMES.get(status_code, f"Level {status_code}")
    dist_str = f"{dist:.1f}".replace(".", ",")

    danger_radius, _ = get_volcano_danger_radius(nearest)
    radius_fmt = f"{danger_radius:.1f}".replace(".", ",").rstrip("0").rstrip(",")

    if dist > danger_radius:
        safety_text = f"Jarak Anda aman dari radius rekomendasi bahaya {radius_fmt} km."
    else:
        safety_text = (
            f"PERINGATAN: Posisi Anda berada di DALAM radius rekomendasi bahaya ({radius_fmt} km) "
            f"dari puncak Gunung {name}. Harap waspada dan patuhi arahan mitigasi PVMBG / BPBD setempat."
        )

    lines = [
        f"Berdasarkan lokasi Anda di {resolved.display_name}:",
        f"Titik Koordinat: {coords_str}",
        f"Link Peta: {maps_link}\n",
        f"Gunung api terdekat adalah Gunung {name} (berjarak {dist_str} km, Status {status_str}). {safety_text}",
    ]

    # Enrich with MAGMA Geohazard awareness (volcano KRB / earthquake / landslide / tsunami zone)
    awareness = get_geohazard_location_awareness(lat, lon)
    if awareness:
        if not resolved.regency and awareness.get("kab_kota"):
            resolved.regency = str(awareness.get("kab_kota"))
        if not resolved.province and awareness.get("provinsi"):
            resolved.province = str(awareness.get("provinsi"))
        v_zone = awareness.get("volcano") if isinstance(awareness.get("volcano"), dict) else {}
        eq_zone = (awareness.get("earthquake") or {}).get("kelas") if isinstance(awareness.get("earthquake"), dict) else None
        gm_obj = awareness.get("ground_movement") if isinstance(awareness.get("ground_movement"), dict) else {}
        gm_zone = gm_obj.get("unsur") or gm_obj.get("kelas")
        ts_obj = awareness.get("tsunami") if isinstance(awareness.get("tsunami"), dict) else {}
        ts_zone = ts_obj.get("kelas") or ts_obj.get("unsur") or ts_obj.get("namobj")
        zone_notes = []
        if v_zone.get("namobj") or v_zone.get("indga"):
            krb_lvl = f"KRB {v_zone['indga']}" if v_zone.get("indga") else "KRB Gunung Api"
            v_label = f"{krb_lvl} Gunung {str(v_zone.get('namobj') or name).title()}"
            if v_zone.get("remark"):
                v_label += f" ({v_zone['remark']})"
            zone_notes.append(f"Kawasan Rawan Gunung Api: {v_label}")
        if eq_zone:
            zone_notes.append(f"Kerentanan Gempa: {eq_zone}")
        if gm_zone:
            zone_notes.append(f"Kerentanan Gerakan Tanah: {gm_zone}")
        if ts_zone:
            zone_notes.append(f"Kerentanan Tsunami: {ts_zone}")
        if zone_notes:
            lines.append("\nProfil Kerentanan Geologi Lokasi Anda (MAGMA Indonesia, PVMBG):\n- " + "\n- ".join(zone_notes))

    others = ranked[1:]
    if others:
        lines.append("\nGunung api terdekat lainnya:")
        for idx, (v, d) in enumerate(others, 2):
            v_name = v.get("ga_nama_gapi") or v.get("ga_code")
            v_status = STATUS_NAMES.get(int(v.get("ga_status") or 1), "Level 1")
            v_dist = f"{d:.1f}".replace(".", ",")
            lines.append(f"{idx}. Gunung {v_name} (berjarak {v_dist} km, Status {v_status})")

    follow_up_prompt = f"Rekomendasi resmi PVMBG Gunung {name}"
    if include_consent_prompt:
        lines.append(_build_consent_prompt(resolved.display_name))
    else:
        lines.append(
            f"\n💬 Apakah Anda ingin tahu rekomendasi resmi PVMBG untuk Gunung {name}? LAVA bisa bantu mencari jawabannya.\n"
            "Balas ya jika ingin LAVA lanjutkan."
        )

    return "\n".join(lines), follow_up_prompt, [item[0] for item in ranked], resolved


def _build_consent_prompt(locality: str) -> str:
    return (
        "\n🛡️ Peringatan Kebencanaan Otomatis Berbasis Lokasi (LAVA):\n"
        f"Apakah Anda SETUJU lokasi Anda di {locality} disimpan oleh LAVA agar sistem dapat mengirimkan "
        "peringatan dini otomatis melalui WhatsApp jika terjadi erupsi, kenaikan status gunung api, gempa bumi, "
        "atau gerakan tanah di sekitar wilayah Anda?\n"
        "Balas SETUJU untuk mengaktifkan peringatan otomatis, atau TIDAK jika tidak ingin menyimpan lokasi."
    )
