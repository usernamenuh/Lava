"""Deterministic geospatial helpers and location-based volcano safety answers."""

from __future__ import annotations

import math
import re
from typing import Iterable, Optional

NEARBY_ALERT_RADIUS_KM = 50.0
STATUS_ID = {
    1: "Level I (Normal)",
    2: "Level II (Waspada)",
    3: "Level III (Siaga)",
    4: "Level IV (Awas)",
}

_PRONOUN_ID = r"(saya|aku|gue|gw|sy|ku|kula|abdi|urang|tiang|awak)"
_WHERE_KW = r"(di ?mana|dimana|dmna|dmana|dimn|dmn)"

_WHERE_ID = [
    rf"\b{_WHERE_KW}\b.*\b(posisi|lokasi|koordinat|berada|tempat)?\s*{_PRONOUN_ID}\b",
    rf"\b{_WHERE_KW}\b.*\b{_PRONOUN_ID}\b",
    rf"\b{_PRONOUN_ID}\b.*\b{_WHERE_KW}\b",
    rf"\b(lokasi|posisi|koordinat)\s+{_PRONOUN_ID}\b(?!.*\b(aman|bahaya|berbahaya)\b)",
    r"\b(lokasi|posisi|koordinat)\s+(saat ini|sekarang|ini)\b",
    rf"\b{_WHERE_KW}\s+(lokasi|posisi|saya|saat ini)\b",
    r"\b(lokasiku|posisiku)\b",
]
_NEAREST_ID = [
    r"\b(gunung ?api|gunungapi|gunung|gapi)\b.*\bterdekat\b",
    r"\bterdekat\b.*\b(gunung ?api|gunungapi|gunung|gapi)\b",
    rf"\b(gunung ?api|gunungapi|gunung)\b.*\bdekat\s+(dengan\s+|dari\s+)?({_PRONOUN_ID}|sini|lokasi\s+{_PRONOUN_ID})\b",
]
_SAFETY_ID = [
    rf"\b(daerah|wilayah|lokasi|tempat|area|rumah|posisi)\s+{_PRONOUN_ID}\b.*\b(aman|bahaya|berbahaya)\b",
    rf"\b(aman|bahaya|berbahaya)\b.*\b(daerah|wilayah|lokasi|tempat|area|rumah|posisi)\s+{_PRONOUN_ID}\b",
    r"\b(di\s+sini|disini)\b.*\b(aman|bahaya|berbahaya)\b",
    r"\b(aman|bahaya|berbahaya)\b.*\b(di\s+sini|disini)\b",
    r"\bapakah\s+(saya|di\s+sini|disini|lokasi\s+saya|rumah\s+saya)\s+aman\b",
]


def detect_location_question(text: str, lang: str = "id") -> Optional[str]:
    """Return 'safety', 'nearest', 'where', or None."""
    t = (text or "").lower().strip()
    if not t:
        return None
    for mode, patterns in (("safety", _SAFETY_ID), ("nearest", _NEAREST_ID), ("where", _WHERE_ID)):
        if any(re.search(p, t) for p in patterns):
            return mode
    return None


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    d_lat = math.radians(lat2 - lat1)
    d_lon = math.radians(lon2 - lon1)
    a = (
        math.sin(d_lat / 2) ** 2
        + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(d_lon / 2) ** 2
    )
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def nearest_volcanoes(
    lat: float,
    lon: float,
    volcano_list: Iterable[dict],
    k: int = 3,
) -> list[tuple[dict, float]]:
    ranked: list[tuple[dict, float]] = []
    for volcano in volcano_list or []:
        try:
            vlat = float(volcano.get("ga_lat_gapi"))
            vlon = float(volcano.get("ga_lon_gapi"))
        except (TypeError, ValueError):
            continue
        ranked.append((volcano, haversine_km(lat, lon, vlat, vlon)))
    ranked.sort(key=lambda item: item[1])
    return ranked[:k]


def find_nearest_volcano(
    user_lat: float,
    user_lon: float,
    volcano_list: Iterable[dict],
) -> tuple[Optional[dict], float]:
    ranked = nearest_volcanoes(user_lat, user_lon, volcano_list, k=1)
    if not ranked:
        return None, float("inf")
    return ranked[0]


def _fmt_km(distance: float) -> str:
    return f"{distance:.1f}".replace(".", ",")


def _short_place(location_name: Optional[str]) -> Optional[str]:
    if not location_name:
        return None
    parts = [p.strip() for p in str(location_name).split(",") if p.strip()]
    parts = [p for p in parts if not re.fullmatch(r"\d{5}", p) and p.lower() != "indonesia"]
    return ", ".join(parts[:3]) if parts else None


def _status(volcano: dict) -> Optional[int]:
    try:
        return int(volcano.get("ga_status"))
    except (TypeError, ValueError):
        return None


def build_location_answer(
    mode: str,
    lat: float,
    lon: float,
    volcano_list: list[dict],
    location_name: Optional[str] = None,
    target_volcano_name: Optional[str] = None,
) -> tuple[str, list[dict]]:
    """Build deterministic Indonesian location answer and structured nearest list."""
    ranked = nearest_volcanoes(lat, lon, volcano_list, k=3)
    place = _short_place(location_name)
    coords = f"{lat:.5f}, {lon:.5f}"
    lines: list[str] = [
        f"Lokasi Anda: {place} ({coords})." if place else f"Koordinat Anda: {coords}."
    ]

    if not ranked:
        lines.append("Data gunung api sedang tidak tersedia, sehingga gunung terdekat belum dapat dihitung.")
        return "\n".join(lines), []

    nearest, distance = ranked[0]
    name = nearest.get("ga_nama_gapi") or nearest.get("ga_code")
    level = _status(nearest)
    level_text = STATUS_ID.get(level, f"Level {level}") if level else None

    sentence = f"Gunung api terdekat adalah Gunung {name}, berjarak sekitar {_fmt_km(distance)} km"
    sentence += f" dengan status {level_text}." if level_text else "."
    lines.append(sentence)

    others = ranked[1:]
    if others and mode in {"nearest", "safety"}:
        lines.append("Gunung api terdekat lainnya:")
        for idx, (volcano, dist) in enumerate(others, 2):
            lvl = _status(volcano)
            lvl_text = STATUS_ID.get(lvl, "") if lvl else ""
            suffix = f" — {lvl_text}" if lvl_text else ""
            lines.append(f"{idx}. {volcano.get('ga_nama_gapi')} ({_fmt_km(dist)} km){suffix}")

    target_volcano_obj = None
    if target_volcano_name and volcano_list:
        clean_target = re.sub(r"\b(gunung|gn|g|mount|mt)\.?\b", "", target_volcano_name, flags=re.IGNORECASE).strip().lower()
        for v in volcano_list:
            v_n = re.sub(r"\b(gunung|gn|g|mount|mt)\.?\b", "", v.get("ga_nama_gapi", ""), flags=re.IGNORECASE).strip().lower()
            if clean_target and (clean_target in v_n or v_n in clean_target):
                target_volcano_obj = v
                break

    if target_volcano_obj:
        try:
            t_dist = haversine_km(lat, lon, float(target_volcano_obj["ga_lat_gapi"]), float(target_volcano_obj["ga_lon_gapi"]))
            t_name = target_volcano_obj.get("ga_nama_gapi")
            t_lvl = _status(target_volcano_obj)
            t_lvl_text = STATUS_ID.get(t_lvl, f"Level {t_lvl}")
            if t_dist > 50:
                lines.append(
                    f"\nTerkait Gunung {t_name}: jarak posisi Anda sekitar {_fmt_km(t_dist)} km ({t_lvl_text}). "
                    f"Posisi Anda jauh di luar radius bahaya langsung Gunung {t_name}."
                )
            else:
                lines.append(
                    f"\nTerkait Gunung {t_name}: jarak posisi Anda sekitar {_fmt_km(t_dist)} km ({t_lvl_text}). "
                    "Harap perhatikan rekomendasi resmi PVMBG mengenai radius kawah aktif."
                )
        except Exception:
            pass

    if mode == "safety":
        elevated = [
            (volcano, dist)
            for volcano, dist in nearest_volcanoes(lat, lon, volcano_list, k=10)
            if dist <= NEARBY_ALERT_RADIUS_KM and (_status(volcano) or 0) >= 2
        ]
        if target_volcano_obj:
            try:
                t_dist = haversine_km(lat, lon, float(target_volcano_obj["ga_lat_gapi"]), float(target_volcano_obj["ga_lon_gapi"]))
                t_name = target_volcano_obj.get("ga_nama_gapi")
                t_lvl = _status(target_volcano_obj)
                t_lvl_text = STATUS_ID.get(t_lvl, f"Level {t_lvl}")
                if t_dist > NEARBY_ALERT_RADIUS_KM:
                    verdict = (
                        f"📌 Kesimpulan: Relatif aman dari bahaya langsung Gunung {t_name} "
                        f"(berjarak sekitar {_fmt_km(t_dist)} km, status {t_lvl_text}), namun tetap pantau informasi resmi PVMBG dan BMKG.\n"
                    )
                else:
                    verdict = (
                        f"📌 Kesimpulan: Perlu waspada terkait Gunung {t_name} "
                        f"(berjarak sekitar {_fmt_km(t_dist)} km, status {t_lvl_text}). Patuhi radius bahaya sesuai arahan resmi PVMBG dan BPBD setempat.\n"
                    )
                lines.insert(0, verdict)
            except Exception:
                pass
        elif elevated:
            names = ", ".join(
                f"{v.get('ga_nama_gapi')} ({STATUS_ID.get(_status(v), '')}, {_fmt_km(d)} km)"
                for v, d in elevated
            )
            lines.insert(
                0,
                f"📌 Kesimpulan: Perlu waspada — dalam radius {int(NEARBY_ALERT_RADIUS_KM)} km terdapat gunung api berstatus di atas Normal: {names}. "
                "Patuhi radius bahaya sesuai arahan resmi PVMBG dan BPBD setempat.\n",
            )
        else:
            lines.insert(
                0,
                f"📌 Kesimpulan: Relatif aman dari aktivitas gunung api di atas Normal — tidak ada gunung api berstatus di atas Normal "
                f"dalam radius {int(NEARBY_ALERT_RADIUS_KM)} km dari lokasi ini. Tetap pantau informasi resmi PVMBG dan BMKG.\n",
            )

    nearest_payload = [
        {
            "name": volcano.get("ga_nama_gapi"),
            "code": volcano.get("ga_code"),
            "status": _status(volcano),
            "distance_km": round(dist, 2),
            "province": volcano.get("ga_prov_gapi"),
        }
        for volcano, dist in ranked
    ]
    return "\n".join(lines), nearest_payload


def missing_location_answer() -> str:
    return (
        "LAVA belum menyimpan lokasi Anda. Untuk mengecek potensi bahaya terdekat secara akurat:\n\n"
        "1. Bagikan Lokasi (Share Location) lewat tombol lampiran di WhatsApp > pilih Lokasi.\n"
        "2. Atau sebutkan nama daerah Anda, misalnya: 'Gunung api terdekat dari Bandung' atau 'Apakah Sleman aman?'."
    )
