"""Tool-based Disaster QA Agent Router for LAVA (PVMBG / MAGMA Indonesia).

Cleaned and adapted from MAGMA AI staging:
- 100% focused on real-time MAGMA API geological hazards (volcanoes, earthquakes,
  tsunami, ground movement/landslides, personal geolocation safety, official PVMBG guidance).
- Zero PDF Knowledge Base / vector DB dependencies.
- Multi-turn entity continuity & anaphora resolution.
"""

from __future__ import annotations

import html
import logging
import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from rapidfuzz import fuzz

from services.check_status_magma import (
    filter_data_by_intent,
    format_volcano_status_markdown,
    return_status,
)
from services.llm_client import LLMMessage, model_chat
from services.local_dataset_loader import (
    get_local_earthquakes,
    get_local_ground_movements,
    get_local_status_history,
    get_local_volcano_assets,
    get_local_vona_records,
    search_local_glossary,
)
from services.magma_client import (
    call_api,
    get_earthquake_list,
    get_geohazard_location_awareness,
    get_ground_movement_list,
    get_latest_earthquake_data,
    get_latest_eruptions,
    get_latest_ground_movement_data,
    get_mount_code,
    get_today_eruption_events,
    get_volcano_eruptions_by_code,
    get_volcano_var_data,
    load_volcano_cache,
    resolve_api_url,
)
from utils.extraction import (
    STOPWORDS,
    check_if_mount_level,
    detect_volcano_codes,
    detect_volcano_name,
)
from utils.geo_location import extract_indonesia_location, get_geolocation_indonesia
from utils.location_answers import (
    build_location_answer,
    detect_location_question,
    find_nearest_volcano,
    missing_location_answer,
)
from utils.query_normalizer import normalize_indonesian_query

logger = logging.getLogger(__name__)

STATUS_LABELS = {
    1: "Level I (Normal)",
    2: "Level II (Waspada)",
    3: "Level III (Siaga)",
    4: "Level IV (Awas)",
}

OFFICIAL_PVMBG_GUIDANCE = [
    {
        "id": "status_levels_full",
        "title": "Pedoman Standar Tingkat Aktivitas Gunung Api (PVMBG - Badan Geologi)",
        "matches": lambda q: bool(
            re.search(r"\b(tingkat(?:an)?|status|level)\b.*?\b(normal|waspada|siaga|awas)\b", q)
            or re.search(r"\b(arti|maksud|definisi|pengertian|penjelasan|jelaskan)\b.*?\b(tingkat(?:an)?|status|level)\b", q)
            or re.search(r"\b(beda|perbedaan)\b.*?\b(waspada|siaga|awas|normal)\b", q)
            or re.search(r"\btingkat(?:an)?\s+status\b", q)
        ),
        "content": (
            "Berdasarkan standar PVMBG - Badan Geologi, Kementerian ESDM, tingkat aktivitas gunung api di Indonesia dibagi menjadi 4 level:\n\n"
            "1. Level I (Normal):\n"
            "- Aktivitas vulkanik berada pada tingkat dasar (baseline).\n"
            "- Masyarakat dan wisatawan aman beraktivitas normal, namun tidak disarankan menuruni kawah aktif.\n\n"
            "2. Level II (Waspada):\n"
            "- Mulai teramati peningkatan aktivitas visual maupun kegempaan di atas normal.\n"
            "- Masyarakat dan pendaki dilarang mendekati kawah dalam radius rekomendasi PVMBG (umumnya 1-3 km).\n\n"
            "3. Level III (Siaga):\n"
            "- Peningkatan aktivitas berlangsung nyata dan berpeluang menuju letusan.\n"
            "- Jalur pendakian ditutup total, masyarakat di sekitar zona bahaya harus siap siaga evakuasi.\n\n"
            "4. Level IV (Awas):\n"
            "- Kondisi kritis: letusan utama sedang berlangsung atau segera terjadi.\n"
            "- Seluruh warga di dalam radius bahaya wajib segera dievakuasi mengikuti arahan PVMBG dan BPBD."
        ),
    },
    {
        "id": "mitigasi_gerakan_tanah",
        "title": "Panduan Mitigasi Gerakan Tanah & Tanah Longsor (PVMBG)",
        "matches": lambda q: bool(
            re.search(r"\b(gerak(?:an)?\s*tanah|longsor|tanah\s*longsor|amblas(?:an)?)\b", q)
            and re.search(r"\b(mitigasi|panduan|keselamatan|langkah|antisipasi|tindakan|pencegahan|tanda|gejala)\b", q)
        ),
        "content": (
            "Panduan Mitigasi Bencana Gerakan Tanah & Tanah Longsor (PVMBG - Badan Geologi):\n\n"
            "1. Kenali Tanda Awal:\n"
            "- Muncul retakan tanah baru di lereng, jalan, atau dinding rumah.\n"
            "- Pohon/tiang mulai miring dan pintu/jendela sulit ditutup.\n"
            "- Air sumur/mata air mendadak keruh atau muncul rembesan baru di lereng.\n\n"
            "2. Saat Terjadi Longsor:\n"
            "- Segera evakuasi menjauhi lereng dan alur sungai menuju area datar yang stabil.\n"
            "- Beri peringatan warga sekitar dan jangan mendekati timbunan longsor karena rawan longsor susulan.\n\n"
            "3. Setelah Kejadian:\n"
            "- Waspadai longsor susulan terutama saat hujan deras masih turun.\n"
            "- Ikuti arahan resmi BPBD dan tim tanggap darurat Badan Geologi."
        ),
    },
    {
        "id": "mitigasi_erupsi_gunungapi",
        "title": "Panduan Mitigasi Erupsi Gunung Api (PVMBG)",
        "matches": lambda q: bool(
            re.search(r"\b(erupsi|letusan|gunung\s+api|vulkanik)\b", q)
            and re.search(r"\b(mitigasi|panduan|keselamatan|langkah|antisipasi|tindakan|pencegahan|evakuasi)\b", q)
        ),
        "content": (
            "Panduan Mitigasi & Keselamatan Erupsi Gunung Api (PVMBG - Badan Geologi):\n\n"
            "1. Kesiapsiagaan:\n"
            "- Kenali status gunung api terdekat dan siapkan Tas Siaga Bencana (dokumen, obat, senter, masker, kacamata).\n"
            "- Pahami jalur evakuasi dan titik kumpul aman dari BPBD.\n\n"
            "2. Saat Erupsi:\n"
            "- Jauhi radius bahaya resmi PVMBG dan hindari lembah sungai berhulu di puncak (jalur awan panas & lahar).\n"
            "- Gunakan masker/kain basah dan kacamata saat terjadi hujan abu; berlindung di dalam ruangan tertutup.\n\n"
            "3. Pasca-Erupsi:\n"
            "- Waspadai banjir lahar hujan di aliran sungai dan bersihkan abu tebal dari atap rumah.\n"
            "- Pantau selalu pembaruan resmi PVMBG / MAGMA Indonesia."
        ),
    },
]


def _clean_html(raw: Optional[str], max_len: int = 450) -> str:
    if not raw:
        return ""
    cleaned = html.unescape(re.sub(r"<[^>]+>", " ", str(raw)))
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip() + "..."
    return cleaned


class LocationTool:
    @staticmethod
    def execute(
        user_input: str,
        geo_location: Optional[Tuple[float, float]],
        location_name: Optional[str] = None,
        history: str = "",
    ) -> Dict[str, Any]:
        volcano_resp = get_mount_code() or load_volcano_cache() or []
        loc_mode = detect_location_question(user_input) or "safety"

        eff_geo = None
        eff_name = location_name

        is_asking_own = bool(
            re.search(r"\b(saya|aku|kami|kita|sini|disini|posisi\s+saya|lokasi\s+saya|rumah\s+saya)\b", user_input, re.IGNORECASE)
        )
        if is_asking_own and geo_location and any(geo_location):
            eff_geo = (float(geo_location[0]), float(geo_location[1]))

        if not eff_geo:
            sanitized = re.sub(r"\b(?:gunung(?:\s+api)?|gn\.|mount|mt\.)\s+[a-zA-Z\s\-]+", "", user_input, flags=re.IGNORECASE)
            extracted = extract_indonesia_location(sanitized)
            if extracted:
                coords = get_geolocation_indonesia(extracted)
                if coords:
                    eff_geo = (float(coords[0]), float(coords[1]))
                    eff_name = extracted.title()

        if not eff_geo and geo_location and any(geo_location):
            eff_geo = (float(geo_location[0]), float(geo_location[1]))

        if not eff_geo:
            return {
                "status": "success",
                "output": missing_location_answer(),
                "api_call": None,
                "response": None,
                "geo_location": None,
                "intent": "LOCATION_SAFETY",
            }

        target_volcano_name = None
        v_match = re.search(r"gunung\s+([a-zA-Z\s\-]+?)(?:\?|$|\s+berjarak|\s+aman)", user_input, re.IGNORECASE)
        if v_match:
            cand = v_match.group(1).strip()
            if cand.lower() not in {"api", "berapi", "terdekat", "saya", "aktif", "ini"}:
                target_volcano_name = cand
        if not target_volcano_name and history:
            prev_v = re.findall(r"Gunung\s+([A-Z][a-zA-Z\s\-]+?)(?:\s+adalah|\s+berstatus|\s+berjarak|\?|\.|\,)", history)
            if prev_v:
                cand = prev_v[-1].strip()
                if cand.lower() not in {"api", "berapi", "terdekat", "aktif", "di indonesia"}:
                    target_volcano_name = cand

        out_text, nearest_items = build_location_answer(
            mode=loc_mode,
            lat=eff_geo[0],
            lon=eff_geo[1],
            volcano_list=volcano_resp,
            location_name=eff_name,
            target_volcano_name=target_volcano_name,
        )

        return {
            "status": "success",
            "output": out_text,
            "api_call": resolve_api_url("/api/v2/volcano/list"),
            "response": nearest_items,
            "geo_location": eff_geo,
            "intent": "LOCATION_SAFETY",
        }


class VolcanoEruptionTool:
    @staticmethod
    def execute(
        volcano_code: Optional[str],
        volcano_name: Optional[str],
        user_input: str,
        volcano_resp: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        is_today = bool(re.search(r"\b(hari ini|today|sekarang|saat ini|terbaru|terkini)\b", user_input, re.IGNORECASE))
        if not volcano_code and is_today:
            eruption_data = get_today_eruption_events()
            events = eruption_data.get("events", [])
            obs_date = eruption_data.get("date")
            if not events:
                output_text = "Belum ada catatan kejadian letusan/erupsi baru yang terekam pada data MAGMA Indonesia hari ini."
            else:
                names = sorted({e.get("nama_gunung_api") for e in events if e.get("nama_gunung_api")})
                lines = [
                    f"🌋 Tercatat {len(events)} kejadian erupsi pada {obs_date} dari {len(names)} gunung api ({', '.join(names)}):"
                ]
                for i, ev in enumerate(events[:5], 1):
                    dt = ev.get("local_datetime") or ev.get("local_date")
                    tz = ev.get("time_zone") or ""
                    kolom = ev.get("kolom_abu") or {}
                    ash = f", kolom abu ±{kolom['tinggi_di_atas_puncak_m']} m" if kolom.get("tinggi_di_atas_puncak_m") else ""
                    lines.append(f"{i}. Gunung {ev.get('nama_gunung_api')} — {dt} {tz}{ash}")
                output_text = "\n".join(lines)
            return {
                "status": "success",
                "output": output_text,
                "api_call": resolve_api_url("/api/v2/volcano/ven"),
                "response": events[:10],
                "intent": "VOLCANO_ERUPTION",
            }

        api_url = resolve_api_url("/api/v2/volcano/ven/filter")
        clean_code = volcano_code.strip().upper() if volcano_code else None
        if not clean_code:
            latest_events = get_latest_eruptions(limit=5)
            if latest_events:
                lines = ["🌋 Kejadian Erupsi Gunung Api Terbaru (PVMBG / MAGMA):"]
                for i, ev in enumerate(latest_events[:5], 1):
                    lines.append(
                        f"{i}. Gunung {ev.get('nama_gunung_api')} — {ev.get('local_datetime') or ev.get('local_date')} "
                        f"{ev.get('time_zone') or ''} ({ev.get('tingkat_aktivitas') or '-'})"
                    )
                return {
                    "status": "success",
                    "output": "\n".join(lines),
                    "api_call": resolve_api_url("/api/v2/volcano/ven"),
                    "response": latest_events[:5],
                    "intent": "VOLCANO_ERUPTION",
                }
            return {
                "status": "success",
                "output": "Belum ada laporan erupsi terbaru hari ini pada MAGMA Indonesia. Sebutkan nama gunung api tertentu jika ingin memeriksa riwayat erupsinya.",
                "api_call": resolve_api_url("/api/v2/volcano/ven"),
                "response": [],
                "intent": "VOLCANO_ERUPTION",
            }

        matched_v = next((v for v in volcano_resp if (v.get("ga_code") or "").upper() == clean_code), None)
        display_name = (matched_v.get("ga_nama_gapi") if matched_v else None) or volcano_name or clean_code
        v_data = get_volcano_eruptions_by_code(clean_code, volcano_name=display_name, limit=5)
        status_code = int(matched_v.get("ga_status") or 1) if matched_v else 1
        status_label = STATUS_LABELS.get(status_code, f"Level {status_code}")

        if isinstance(v_data, list) and v_data:
            latest = v_data[0]
            dt_str = latest.get("local_datetime") or f"{latest.get('local_date', '')} {latest.get('local_time', '')}".strip()
            visual = (latest.get("deskripsi") or {}).get("visual") if isinstance(latest.get("deskripsi"), dict) else None
            tingkat = latest.get("tingkat_aktivitas") or status_label
            pelapor = latest.get("pelapor")
            rekom = latest.get("rekomendasi") or (matched_v.get("ga_rekomendasi") if matched_v else None)

            lines = [f"🌋 Catatan Erupsi Terakhir Gunung {display_name} (PVMBG / MAGMA):"]
            lines.append(_clean_html(visual, 600) if visual else f"Terekam kejadian erupsi pada {dt_str}.")
            if pelapor:
                lines.append(f"Pelapor Pos Pengamatan: {pelapor}")
            lines.append(f"Status Aktivitas Saat Ini: {tingkat}")
            if len(v_data) > 1:
                lines.append(f"Total catatan erupsi terbaru yang terekam: {len(v_data)} kejadian.")
            if rekom:
                lines.append(f"📋 Rekomendasi Resmi PVMBG:\n{_clean_html(rekom, 450)}")
            return {
                "status": "success",
                "output": "\n".join(lines),
                "api_call": api_url,
                "response": v_data[:5],
                "intent": "VOLCANO_ERUPTION",
            }

        var_data = get_volcano_var_data(clean_code)
        rekom = (var_data.get("laporan_terakhir") or {}).get("rekomendasi") if isinstance(var_data, dict) else None
        lines = [
            f"🌋 Catatan Erupsi Gunung {display_name} (PVMBG):",
            f"Saat ini belum ada catatan letusan/erupsi baru yang terekam untuk Gunung {display_name} pada sistem informasi letusan terkini (VEN).",
            f"Status Aktivitas Saat Ini: {status_label}.",
        ]
        if matched_v:
            loc = ", ".join(filter(None, [matched_v.get("ga_kab_gapi"), matched_v.get("ga_prov_gapi")]))
            if loc:
                lines.append(f"Lokasi: {loc}.")
        if rekom:
            lines.append(f"📋 Rekomendasi Resmi PVMBG:\n{_clean_html(rekom, 450)}")
        return {
            "status": "success",
            "output": "\n".join(lines),
            "api_call": api_url,
            "response": [],
            "intent": "VOLCANO_ERUPTION",
        }


class VolcanoStatusTool:
    @staticmethod
    def execute(volcano_code: str, volcano_resp: List[Dict[str, Any]], user_input: str = "") -> Dict[str, Any]:
        clean_code = volcano_code.strip().upper()
        matched = [v for v in volcano_resp if (v.get("ga_code") or "").upper() == clean_code]
        if not matched:
            return {
                "status": "error",
                "output": "Data status gunung api yang diminta belum ditemukan pada sistem MAGMA PVMBG.",
                "api_call": resolve_api_url("/api/v2/volcano/list"),
                "response": None,
                "intent": "VOLCANO_STATUS",
            }

        is_rec_only = bool(re.search(r"\b(rekomendasi(?:nya)?|anjuran|arahan|himbauan)\b", user_input, re.IGNORECASE)) and not bool(
            re.search(r"\b(status|level|kondisi)\b", user_input, re.IGNORECASE)
        )
        lines: list[str] = []
        for v in matched:
            name = v.get("ga_nama_gapi") or clean_code
            level = int(v.get("ga_status") or 1)
            loc = ", ".join(filter(None, [v.get("ga_kab_gapi"), v.get("ga_prov_gapi")]))
            var_data = get_volcano_var_data(clean_code, volcano_name=name)
            lap = var_data.get("laporan_terakhir") if isinstance(var_data, dict) else {}
            clean_rek = _clean_html((lap or {}).get("rekomendasi"), 650)
            clean_desc = _clean_html((lap or {}).get("deskripsi"), 360)
            tgl = (lap or {}).get("tanggal")
            pelapor = (lap or {}).get("pelapor")

            if is_rec_only and clean_rek:
                lines.append(
                    f"📋 Rekomendasi Resmi PVMBG untuk Gunung {name} ({STATUS_LABELS.get(level, f'Level {level}')})"
                    + (f" [{tgl}]:\n\n" if tgl else ":\n\n")
                    + clean_rek
                )
            else:
                lines.append(
                    f"Status aktivitas Gunung {name} saat ini adalah {STATUS_LABELS.get(level, f'Level {level}')}."
                    + (f" Lokasi: {loc}." if loc else "")
                )
                if clean_desc:
                    lines.append(
                        f"\n🌋 Laporan Aktivitas Terbaru" + (f" ({tgl}):\n" if tgl else ":\n") + clean_desc
                        + (f" (Pelapor: {pelapor})" if pelapor else "")
                    )
                if clean_rek:
                    lines.append(
                        f"\n📋 Rekomendasi Resmi PVMBG" + (f" ({tgl}):\n" if tgl else ":\n") + clean_rek
                    )

        return {
            "status": "success",
            "output": "\n".join(lines),
            "api_call": resolve_api_url(f"/api/v2/volcano/var/{clean_code}"),
            "response": matched,
            "intent": "VOLCANO_STATUS",
        }


class VolcanoActiveListTool:
    @staticmethod
    def execute(user_input: str) -> Dict[str, Any]:
        volcanoes = get_mount_code() or load_volcano_cache() or []
        output_text = return_status(user_input)
        if not output_text or "Tidak ditemukan" in output_text:
            data = filter_data_by_intent(volcanoes, "ACTIVE_ELEVATED")
            output_text = format_volcano_status_markdown(data, "ACTIVE_ELEVATED")
        return {
            "status": "success",
            "output": output_text,
            "api_call": resolve_api_url("/api/v2/volcano/list"),
            "response": volcanoes[:10],
            "intent": "VOLCANO_ACTIVE_LIST",
        }


def _extract_place_from_query(user_input: str) -> Optional[str]:
    """Extract Indonesian place/region via predefined catalog OR 'di <place>' fallback (handles Natuna, Cianjur, etc.)."""
    place = extract_indonesia_location(user_input)
    if place:
        return place
    m = re.search(
        r"(?i)\b(?:di|wilayah|daerah|kabupaten|kab\.?|kota|provinsi|kecamatan)\s+([A-Za-z]+(?:\s+[A-Za-z]+){0,2})",
        user_input or "",
    )
    if not m:
        return None
    cand = m.group(1).strip()
    stop = {
        "indonesia", "sini", "mana", "saya", "aku", "sekitar", "dekat", "terdekat",
        "saat", "ini", "sekarang", "terbaru", "terkini", "hari", "dalam", "bahasa",
    }
    words = [w for w in cand.split() if w.lower() not in stop]
    cleaned = " ".join(words).strip()
    return cleaned if len(cleaned) >= 3 else None


class EarthquakeTool:
    @staticmethod
    def execute(user_input: str, geo_location: Optional[Tuple[float, float]]) -> Dict[str, Any]:
        is_list = bool(re.search(r"\b(daftar|list|lainnya|semua|apa saja|riwayat|beberapa)\b", user_input, re.IGNORECASE))
        extracted_place = _extract_place_from_query(user_input)

        if is_list:
            eq_list = get_earthquake_list()
            parts = []
            if eq_list:
                parts.append("📋 Daftar Kejadian Gempa Bumi Penting Terbaru (Badan Geologi / PVMBG):")
                for i, item in enumerate(eq_list[:5], 1):
                    judul = (item.get("judul") or "Kejadian Gempa Bumi").strip()
                    dt = item.get("local_datetime") or item.get("date") or ""
                    mag = item.get("magnitude")
                    mag_str = f"M {mag} — " if mag else ""
                    short = re.sub(r"^ANALISIS GEOLOGI KEJADIAN GEMPA BUMI DI\s+", "", judul, flags=re.IGNORECASE)
                    short = re.sub(r"\s+TANGGAL.*$", "", short, flags=re.IGNORECASE).strip()
                    parts.append(f"{i}. {mag_str}{short}" + (f" [{dt}]" if dt else ""))
            else:
                parts.append("Belum ada daftar kejadian gempa bumi penting terbaru yang dapat ditampilkan saat ini.")
            return {
                "status": "success",
                "output": "\n".join(parts),
                "api_call": resolve_api_url("/api/v2/earthquake-tsunami"),
                "response": eq_list[:5],
                "intent": "EARTHQUAKE",
            }

        eq = get_latest_earthquake_data()
        parts: list[str] = []

        if extracted_place:
            coords = get_geolocation_indonesia(extracted_place)
            awareness = get_geohazard_location_awareness(coords[0], coords[1]) if coords else {}
            kab = (awareness.get("kab_kota") or extracted_place).upper()
            event_text = f"{eq.get('lokasi', '')} {eq.get('judul', '')}".lower() if eq else ""
            local_pvmbg_eqs = get_local_earthquakes(place_filter=extracted_place, limit=3)

            if eq and extracted_place.lower() in event_text:
                tsunami_str = "Berpotensi tsunami" if eq.get("tsunami") else "Tidak berpotensi tsunami"
                parts.append(
                    f"Catatan Kejadian Gempa Bumi Terkini di Wilayah {kab}:\n"
                    f"{eq.get('judul')}\n"
                    f"Waktu: {eq.get('datetime')}, Magnitudo: M {eq.get('magnitude')}, "
                    f"Kedalaman: {eq.get('kedalaman')}, Wilayah: {eq.get('lokasi')}. Status: {tsunami_str}."
                )
            elif local_pvmbg_eqs:
                top_eq = local_pvmbg_eqs[0]
                tsunami_str = "Berpotensi tsunami" if top_eq.get("tsunami") else "Tidak berpotensi tsunami"
                parts.append(
                    f"Kajian Geologi Gempa Bumi PVMBG Wilayah {kab} ({len(local_pvmbg_eqs)} catatan terbaru):\n"
                    f"- {top_eq.get('judul')}\n"
                    f"Waktu: {top_eq.get('datetime')}, Magnitudo: M {top_eq.get('magnitude')}, "
                    f"Kedalaman: {top_eq.get('kedalaman')} km, Status: {tsunami_str}."
                )
                desc = _clean_html(top_eq.get("deskripsi"), 320)
                if desc:
                    parts.append(f"Ringkasan Geologi: {desc}")
                rek = _clean_html(top_eq.get("rekomendasi"), 320)
                if rek:
                    parts.append(f"📋 Rekomendasi PVMBG:\n{rek}")
            else:
                parts.append(f"Untuk wilayah {kab}: saat ini belum ada laporan gempa bumi merusak terbaru yang tercatat.")
            if awareness and awareness.get("earthquake"):
                eq_h = awareness["earthquake"]
                parts.append(f"Kerentanan Gempa Wilayah {kab}: {eq_h.get('kelas', 'KRB Gempa')} ({eq_h.get('namobj', '-')}).")
        elif eq and eq.get("judul"):
            tsunami_str = "Berpotensi tsunami" if eq.get("tsunami") else "Tidak berpotensi tsunami"
            parts.append(
                f"Catatan gempa terkini ({eq.get('source', 'MAGMA ESDM')}):\n"
                f"{eq.get('judul')}\n"
                f"Waktu: {eq.get('datetime')}, Magnitudo: M {eq.get('magnitude')}, "
                f"Kedalaman: {eq.get('kedalaman')}, Wilayah: {eq.get('lokasi') or eq.get('kota_terdekat')}. "
                f"Status: {tsunami_str}."
            )
            rek = _clean_html(eq.get("rekomendasi"), 320)
            if rek:
                parts.append(f"📋 Rekomendasi Resmi:\n{rek}")
        else:
            parts.append("Belum ada laporan gempa bumi signifikan terbaru. Pantau terus informasi resmi PVMBG dan BMKG.")

        return {
            "status": "success",
            "output": "\n\n".join(parts),
            "api_call": eq.get("api_url") if eq else resolve_api_url("/api/v2/earthquake-tsunami/latest"),
            "response": eq.get("raw") if eq else None,
            "intent": "EARTHQUAKE",
        }


class EarthquakeMitigationTool:
    @staticmethod
    def execute() -> Dict[str, Any]:
        return {
            "status": "success",
            "output": (
                "📋 Panduan Mitigasi & Keselamatan Gempa Bumi (PVMBG & BMKG):\n\n"
                "1. Saat Terjadi Guncangan:\n"
                "- Berlindung di bawah meja kokoh (Drop, Cover, Hold On) dan lindungi kepala serta leher.\n"
                "- Jauhi kaca, lemari tinggi, dan benda gantung.\n"
                "- Jika di luar ruangan, menjauhlah dari bangunan tinggi, tiang listrik, dan tebing.\n"
                "- Jika di pesisir dan gempa terasa kuat/lama, segera evakuasi ke tempat tinggi.\n\n"
                "2. Setelah Guncangan:\n"
                "- Waspadai gempa susulan, matikan kompor/gas, gunakan tangga darurat, dan pantau info resmi PVMBG & BMKG."
            ),
            "api_call": None,
            "response": None,
            "intent": "EARTHQUAKE_MITIGATION",
        }


class GroundMovementTool:
    @staticmethod
    def execute(user_input: str) -> Dict[str, Any]:
        is_list = bool(re.search(r"\b(daftar|list|semua|riwayat|beberapa)\b", user_input, re.IGNORECASE))
        extracted_place = _extract_place_from_query(user_input)

        if extracted_place:
            gm_matches = get_ground_movement_list(place_filter=extracted_place, limit=5)
            if gm_matches:
                top = gm_matches[0]
                parts = [
                    f"Laporan Tanggapan Gerakan Tanah / Longsor PVMBG di wilayah {extracted_place.title()} ({len(gm_matches)} catatan terbaru):",
                    f"📌 {top.get('judul')}\nTanggal: {top.get('datetime') or '-'} | Pelapor: {top.get('pelapor') or '-'}",
                ]
                desc = _clean_html(top.get("deskripsi"), 360)
                if desc:
                    parts.append(f"Ringkasan: {desc}")
                rek = _clean_html(top.get("rekomendasi"), 360)
                if rek:
                    parts.append(f"📋 Rekomendasi PVMBG:\n{rek}")
                if len(gm_matches) > 1:
                    other = "\n".join(f"- {m.get('judul')} [{m.get('datetime') or '-'}]" for m in gm_matches[1:4])
                    parts.append(f"Laporan lain di wilayah ini:\n{other}")
                return {
                    "status": "success",
                    "output": "\n\n".join(parts),
                    "api_call": resolve_api_url("/api/v2/ground-movement"),
                    "response": gm_matches,
                    "intent": "GROUND_MOVEMENT",
                }
            return {
                "status": "success",
                "output": f"Belum ditemukan laporan tanggap darurat gerakan tanah PVMBG untuk wilayah {extracted_place.title()} pada data MAGMA saat ini.",
                "api_call": resolve_api_url("/api/v2/ground-movement"),
                "response": [],
                "intent": "GROUND_MOVEMENT",
            }

        if is_list:
            gm_list = get_ground_movement_list(limit=5)
            parts = []
            if gm_list:
                parts.append("📋 Daftar Laporan Tanggapan Gerakan Tanah / Longsor Terbaru (Badan Geologi / MAGMA):")
                for i, item in enumerate(gm_list[:5], 1):
                    judul = (item.get("judul") or "Laporan Gerakan Tanah").strip()
                    dt = item.get("datetime") or item.get("tanggal") or ""
                    short = re.sub(r"^LAPORAN SINGKAT PEMERIKSAAN GERAKAN TANAH DI\s+", "", judul, flags=re.IGNORECASE).strip()
                    parts.append(f"{i}. {short}" + (f" [{dt}]" if dt else ""))
            else:
                parts.append("Belum ada daftar laporan tanggapan gerakan tanah saat ini.")
            return {
                "status": "success",
                "output": "\n".join(parts),
                "api_call": resolve_api_url("/api/v2/ground-movement"),
                "response": gm_list[:5],
                "intent": "GROUND_MOVEMENT",
            }

        gm = get_latest_ground_movement_data()
        if gm and gm.get("judul"):
            parts = [
                "Laporan Tanggap Darurat Gerakan Tanah Terbaru (Badan Geologi / MAGMA):\n"
                f"📌 {gm.get('judul')}\n"
                f"Waktu: {gm.get('datetime') or '-'} | Tipe: {gm.get('tipe') or 'Gerakan Tanah / Longsor'}"
            ]
            desc = _clean_html(gm.get("deskripsi"), 360)
            if desc:
                parts.append(f"Ringkasan: {desc}")
            penyebab = _clean_html((gm.get("kondisi") or {}).get("penyebab"), 320) if isinstance(gm.get("kondisi"), dict) else ""
            if penyebab:
                parts.append(f"Faktor Penyebab: {penyebab}")
            rek = gm.get("rekomendasi")
            if rek:
                first_rek = rek[0] if isinstance(rek, list) and rek else rek
                clean_rek = _clean_html(str(first_rek), 380)
                if clean_rek:
                    parts.append(f"📋 Rekomendasi Ahli:\n{clean_rek}")
            output = "\n\n".join(parts)
        else:
            output = "Belum ada laporan kejadian gerakan tanah terbaru yang tercatat di sistem MAGMA saat ini."

        return {
            "status": "success",
            "output": output,
            "api_call": resolve_api_url("/api/v2/ground-movement/latest"),
            "response": gm.get("raw") if gm else None,
            "intent": "GROUND_MOVEMENT",
        }


class VonaTool:
    """Volcano Observatory Notice for Aviation (VONA) from MAGMA dataset."""

    @staticmethod
    def execute(volcano_code: Optional[str], volcano_name: Optional[str]) -> Dict[str, Any]:
        records = get_local_vona_records(volcano_code=volcano_code, volcano_name=volcano_name, limit=5)
        if not records and (volcano_code or volcano_name):
            return {
                "status": "success",
                "output": f"Saat ini belum ada peringatan penerbangan (VONA) terbaru yang tercatat untuk Gunung {volcano_name or volcano_code}.",
                "api_call": resolve_api_url("/api/v2/volcano/vona"),
                "response": [],
                "intent": "VONA",
            }
        if not records:
            return {
                "status": "success",
                "output": "Belum ada data VONA (peringatan penerbangan gunung api) terbaru saat ini.",
                "api_call": resolve_api_url("/api/v2/volcano/vona"),
                "response": [],
                "intent": "VONA",
            }

        lines = [
            f"✈️ Peringatan Penerbangan Gunung Api / VONA Terbaru (PVMBG - MAGMA)"
            + (f" — Gunung {volcano_name}" if volcano_name else "")
            + ":"
        ]
        for idx, r in enumerate(records[:5], 1):
            lines.append(
                f"{idx}. Gunung {r.get('nama_gunung_api')} — Kode Warna: {r.get('cu_code') or '-'} "
                f"(sebelumnya: {r.get('prev_code') or '-'})\n"
                f"   Nomor: {r.get('noticenumber') or '-'} | Waktu: {r.get('local_datetime') or r.get('issued') or '-'} {r.get('time_zone') or ''}\n"
                f"   Ringkasan: {_clean_html(r.get('deskripsi'), 220) or '-'}"
            )
        return {
            "status": "success",
            "output": "\n".join(lines),
            "api_call": resolve_api_url("/api/v2/volcano/vona"),
            "response": records,
            "intent": "VONA",
        }


class VolcanoHistoryTool:
    """Historical alert level changes (`riwayat_status_gunung_api`)."""

    @staticmethod
    def execute(volcano_code: Optional[str], volcano_name: Optional[str]) -> Dict[str, Any]:
        records = get_local_status_history(volcano_code=volcano_code, volcano_name=volcano_name, limit=6)
        if not records:
            return {
                "status": "success",
                "output": f"Belum ditemukan riwayat perubahan status untuk Gunung {volcano_name or volcano_code or 'tersebut'} di data MAGMA.",
                "api_call": resolve_api_url("/api/v1/home/gunung-api/status"),
                "response": [],
                "intent": "VOLCANO_STATUS_HISTORY",
            }
        title = f"📈 Riwayat Perubahan Status Gunung {volcano_name or records[0].get('nama_gunung_api')} (PVMBG / MAGMA):"
        lines = [title]
        for idx, r in enumerate(records, 1):
            arah = f" ({r.get('arah_perubahan')})" if r.get("arah_perubahan") else ""
            lama = f", berlangsung {r.get('lama_hari')} hari" if r.get("lama_hari") else ""
            periode = r.get("periode") or r.get("local_date") or r.get("tanggal_laporan") or "-"
            lines.append(f"{idx}. {r.get('tingkat_aktivitas')}{arah} — Periode: {periode}{lama}")
        return {
            "status": "success",
            "output": "\n".join(lines),
            "api_call": resolve_api_url("/api/v1/home/gunung-api/status"),
            "response": records,
            "intent": "VOLCANO_STATUS_HISTORY",
        }


class MonitoringAssetTool:
    """Official MAGMA CCTV, live seismograph/helicorder, and KRB hazard map links."""

    @staticmethod
    def execute(asset_kind: str, volcano_code: Optional[str], volcano_name: Optional[str]) -> Dict[str, Any]:
        label_map = {
            "cctv": ("📷 CCTV Pemantauan Gunung Api", "CCTV"),
            "seismograf": ("📉 Seismograf / Helicorder Gunung Api", "seismograf"),
            "peta_krb": ("🗺️ Peta Kawasan Rawan Bencana (KRB)", "peta_KRB"),
        }
        title_prefix, api_label = label_map[asset_kind]
        records = get_local_volcano_assets(asset_kind, volcano_code=volcano_code, volcano_name=volcano_name, limit=5)
        if not records:
            return {
                "status": "success",
                "output": f"Data {api_label} untuk Gunung {volcano_name or volcano_code or 'tersebut'} belum tersedia pada katalog MAGMA saat ini.",
                "api_call": None,
                "response": [],
                "intent": f"ASSET_{asset_kind.upper()}",
            }

        lines = [f"{title_prefix}" + (f" — Gunung {volcano_name}" if volcano_name else "") + " (MAGMA ESDM):"]
        for idx, r in enumerate(records, 1):
            nm = r.get("nama_gunung_api") or r.get("judul")
            detail = r.get("deskripsi") or r.get("scnl") or ""
            link = r.get("asset_url") or r.get("source_url") or ""
            pub = f" (Tahun {r['tahun_publikasi']})" if r.get("tahun_publikasi") else ""
            lines.append(f"{idx}. Gunung {nm}{pub}" + (f" — {detail}" if detail else "") + (f"\n   Link: {link}" if link else ""))
        return {
            "status": "success",
            "output": "\n".join(lines),
            "api_call": None,
            "response": records,
            "intent": f"ASSET_{asset_kind.upper()}",
        }


class VolcanoStatsAndTypeTool:
    """Eruption statistics (`statistik_letusan`) & Indonesia volcano classification Type A/B/C (`klasifikasi_gunung_api`)."""

    @staticmethod
    def execute_eruption_stats() -> Dict[str, Any]:
        rows = get_local_volcano_assets("statistik_letusan", limit=10)
        if not rows:
            return {
                "status": "success",
                "output": "Data statistik jumlah letusan belum tersedia saat ini.",
                "api_call": None,
                "response": [],
                "intent": "ERUPTION_STATS",
            }
        lines = ["📊 Statistik Jumlah Letusan Gunung Api Terbanyak di Indonesia (MAGMA ESDM):"]
        for idx, r in enumerate(rows[:10], 1):
            lines.append(f"{idx}. Gunung {r.get('nama_gunung_api')} — {r.get('jumlah')} kejadian ({r.get('deskripsi') or r.get('tanggal_laporan') or '-'})")
        return {
            "status": "success",
            "output": "\n".join(lines),
            "api_call": None,
            "response": rows[:10],
            "intent": "ERUPTION_STATS",
        }

    @staticmethod
    def execute_classification(user_input: str, volcano_code: Optional[str], volcano_name: Optional[str]) -> Dict[str, Any]:
        all_rows = get_local_volcano_assets("klasifikasi", limit=200)
        if volcano_name or volcano_code:
            matches = get_local_volcano_assets("klasifikasi", volcano_code=volcano_code, volcano_name=volcano_name, limit=3)
            if matches:
                r = matches[0]
                tipe = r.get("tipe_gunung_api") or "-"
                tipe_desc = {
                    "A": "Gunung api yang memiliki catatan sejarah letusan sejak tahun 1600.",
                    "B": "Gunung api yang memiliki catatan sejarah letusan sebelum tahun 1600.",
                    "C": "Lapangan solfatara/fumarola tanpa catatan sejarah letusan.",
                }.get(tipe.upper(), "")
                return {
                    "status": "success",
                    "output": (
                        f"🌋 Klasifikasi Gunung {r.get('nama_gunung_api')} (MAGMA ESDM):\n"
                        f"- Tipe: Tipe {tipe}\n"
                        f"- Wilayah Regional: {r.get('regional') or '-'}\n"
                        f"- Koordinat: {r.get('latitude') or '-'}, {r.get('longitude') or '-'}\n"
                        + (f"- Keterangan Tipe {tipe}: {tipe_desc}" if tipe_desc else "")
                    ),
                    "api_call": None,
                    "response": matches,
                    "intent": "VOLCANO_CLASSIFICATION",
                }

        req_type_m = re.search(r"(?i)\btipe\s+([abc])\b", user_input)
        counts = {"A": 0, "B": 0, "C": 0}
        for r in all_rows:
            t = str(r.get("tipe_gunung_api") or "").strip().upper()
            if t in counts:
                counts[t] += 1

        if req_type_m:
            t = req_type_m.group(1).upper()
            subset = [r for r in all_rows if str(r.get("tipe_gunung_api") or "").strip().upper() == t]
            sample_names = ", ".join(r.get("nama_gunung_api", "") for r in subset[:15])
            return {
                "status": "success",
                "output": (
                    f"🌋 Gunung Api Tipe {t} di Indonesia (MAGMA ESDM): terdapat {len(subset)} gunung api.\n"
                    f"Contoh: {sample_names}" + (" dan lainnya." if len(subset) > 15 else ".")
                ),
                "api_call": None,
                "response": subset[:20],
                "intent": "VOLCANO_CLASSIFICATION",
            }

        return {
            "status": "success",
            "output": (
                f"🌋 Klasifikasi Gunung Api Indonesia (MAGMA ESDM — Total {len(all_rows)} gunung):\n"
                f"- Tipe A (pernah meletus sejak tahun 1600): {counts['A']} gunung\n"
                f"- Tipe B (meletus sebelum tahun 1600): {counts['B']} gunung\n"
                f"- Tipe C (lapangan solfatara/fumarola): {counts['C']} gunung"
            ),
            "api_call": None,
            "response": counts,
            "intent": "VOLCANO_CLASSIFICATION",
        }


class GlossaryTool:
    """Official 170-term MAGMA Indonesia geological & volcanological glossary."""

    @staticmethod
    def execute(query: str) -> Dict[str, Any]:
        matches = search_local_glossary(query, limit=2)
        if not matches:
            return {"status": "not_found", "output": "", "api_call": None, "response": None, "intent": "GLOSSARY"}
        lines = ["📚 Glosarium Resmi MAGMA Indonesia (PVMBG - Badan Geologi):"]
        for r in matches:
            lines.append(f"\n{r.get('judul')}:\n{_clean_html(r.get('deskripsi'), 500)}")
        return {
            "status": "success",
            "output": "\n".join(lines),
            "api_call": None,
            "response": matches,
            "intent": "GLOSSARY",
        }


class OfficialGuidanceTool:
    @staticmethod
    def execute(query: str) -> Dict[str, Any]:
        ql = (query or "").lower()
        for doc in OFFICIAL_PVMBG_GUIDANCE:
            if doc["matches"](ql):
                return {
                    "status": "success",
                    "output": f"Informasi Resmi Standar PVMBG ({doc['title']}):\n\n{doc['content']}",
                    "api_call": None,
                    "response": None,
                    "intent": "OFFICIAL_GUIDANCE",
                }
        return {"status": "not_found", "output": "", "api_call": None, "response": None, "intent": "OFFICIAL_GUIDANCE"}


def extract_active_entity_from_history(history: str, volcano_resp: List[Dict[str, Any]]) -> Tuple[Optional[str], Optional[str]]:
    if not history or not volcano_resp:
        return None, None
    lines = history.strip().split("\n")
    for line in reversed(lines):
        if line.startswith("user:"):
            q_text = line[5:].strip()
            codes = detect_volcano_codes(q_text, volcano_resp)
            if codes:
                matched = next((v for v in volcano_resp if (v.get("ga_code") or "").upper() == codes[0].upper()), None)
                if matched:
                    return matched.get("ga_code"), matched.get("ga_nama_gapi")
    for line in reversed(lines):
        m = re.search(r"Gunung\s+([A-Z][a-zA-Z\s\-]+?)(?:\s*,|\s*\(|\s*\?|\.|\s+adalah|\s+berstatus|\s+berjarak|$)", line)
        if m:
            cand = m.group(1).strip().lower()
            matched = next((v for v in volcano_resp if cand == (v.get("ga_nama_gapi") or "").lower()), None)
            if matched:
                return matched.get("ga_code"), matched.get("ga_nama_gapi")
    return None, None


class AnswerGenerator:
    """Grounds tool outputs into natural, clear Indonesian responses using multi-provider LLM."""

    @staticmethod
    def generate(
        user_input: str,
        tool_output: str,
        tool_name: str,
        history: str = "",
        entity: Optional[str] = None,
        model: Optional[str] = None,
    ) -> str:
        if not tool_output or not tool_output.strip():
            return "Data dari layanan resmi MAGMA Indonesia belum tersedia untuk permintaan tersebut saat ini."

        if tool_output.startswith(("Informasi Resmi Standar PVMBG", "📋 Panduan", "Berikut daftar")):
            return tool_output

        system_prompt = (
            "Anda adalah LAVA, Asisten AI resmi informasi kebencanaan geologi melalui WhatsApp yang terintegrasi "
            "dengan MAGMA Indonesia (PVMBG - Badan Geologi, Kementerian ESDM).\n"
            "ATURAN WAJIB:\n"
            "1. Jawab HANYA berdasarkan DATA RESMI yang diberikan. Jangan pernah mengarang angka, status, atau lokasi.\n"
            "2. Pertahankan ketepatan nama gunung, wilayah, tanggal, magnitudo, jarak km, dan tingkat status (Level I-IV).\n"
            "3. Sajikan jawaban yang ringkas, tenang, mudah dipahami masyarakat umum, tanpa format markdown bintang (*).\n"
            "4. Jangan mengulang perkenalan panjang jika percakapan sudah berlangsung."
        )
        user_prompt = (
            f"Pertanyaan Pengguna: {user_input}\n"
            + (f"Topik/Entitas: {entity}\n" if entity else "")
            + (f"Konteks Percakapan Sebelumnya:\n{history[-600:]}\n" if history else "")
            + f"\nDATA RESMI MAGMA ({tool_name}):\n{tool_output}\n\n"
            "Susun jawaban WhatsApp yang ramah, jelas, dan langsung menjawab pertanyaan pengguna."
        )

        ai_answer = model_chat(
            [LLMMessage("system", system_prompt), LLMMessage("user", user_prompt)],
            model=model,
            temperature=0.2,
            max_tokens=1100,
        )
        if ai_answer and len(ai_answer.strip()) > 20:
            lower = ai_answer.lower()
            if not any(bad in lower for bad in ("error", "rate limit", "tidak dapat memproses")):
                return ai_answer.strip()
        return tool_output


class AgentRouter:
    """Central LAVA disaster routing engine."""

    @staticmethod
    def route_and_execute(
        user_input: str,
        geo_location: Optional[Tuple[float, float]] = None,
        history: str = "",
        location_name: Optional[str] = None,
        model: Optional[str] = None,
    ) -> Dict[str, Any]:
        normalization = normalize_indonesian_query(user_input)
        query = normalization.normalized or user_input
        text_lower = query.lower().strip()
        volcano_resp = get_mount_code() or load_volcano_cache() or []

        # 1. Gratitude
        clean_q = re.sub(r"[^\w\s]", "", text_lower).strip()
        if (
            re.search(r"\b(terima\s*kasih|terimakasih|makasih|matur\s*nuwun|hatur\s*nuhun|suksma|tarimo\s*kasiah|mauliate|thanks)\b", text_lower)
            and not re.search(r"\b(gunung|gempa|tsunami|longsor|kawah|erupsi|pvmbg|magma)\b", text_lower)
        ):
            return {
                "status": "success",
                "output": (
                    "Sama-sama! Senang bisa membantu Anda.\n\n"
                    "Kapan saja Anda butuh info gunung api, gempa bumi, gerakan tanah, atau peringatan dini lokasi Anda, "
                    "cukup kirim pesan teks atau voice note ke LAVA. Tetap waspada dan jaga keselamatan!"
                ),
                "api_call": None,
                "response": None,
                "intent": "GRATITUDE",
                "date": datetime.utcnow().isoformat(),
            }

        # 2. Official PVMBG Status Level Explanation & Glossary / Conceptual Guidance
        is_level_exp = bool(
            re.search(r"\b(arti|maksud|makna|definisi|pengertian|penjelasan|jelaskan|beda|perbedaan)\b.*?\b(tingkat(?:an)?|status|level|normal|waspada|siaga|awas)\b", text_lower)
            or re.search(r"\btingkat(?:an)?\s+status\s+gunung(?:\s+api)?\b", text_lower)
        )
        if is_level_exp:
            res = OfficialGuidanceTool.execute(query)
            if res["status"] == "success":
                res["date"] = datetime.utcnow().isoformat()
                return res

        # 2.B. Official MAGMA Glossary lookup ("apa itu active degassing", "arti freatik", "pengertian lahar", dll.)
        if re.search(r"\b(apa\s+itu|apa\s+arti|apa\s+maksud|apa\s+pengertian|definisi|pengertian|glosarium|istilah)\b", text_lower) and not re.search(
            r"\b(gunung\s+(?:merapi|semeru|ibu|agung|bromo|slamet|marapi|sinabung|karangetang))\b", text_lower
        ):
            glos_res = GlossaryTool.execute(query)
            if glos_res["status"] == "success":
                glos_res["date"] = datetime.utcnow().isoformat()
                return glos_res

        # Pre-detect explicit volcano for specialized MAGMA tools (VONA, CCTV, Seismograf, Peta KRB, Riwayat, Klasifikasi)
        explicit_codes = detect_volcano_codes(query, volcano_resp)
        quick_code = explicit_codes[0] if explicit_codes else None
        quick_name = None
        if quick_code and volcano_resp:
            mv = next((v for v in volcano_resp if (v.get("ga_code") or "").upper() == quick_code.upper()), None)
            if mv:
                quick_name = mv.get("ga_nama_gapi")
            else:
                quick_code = None

        # 2.C. VONA (Aviation Color Code Alerts)
        if re.search(r"\b(vona|peringatan\s+penerbangan|kode\s+warna\s+penerbangan|aviation)\b", text_lower):
            if not quick_code and history:
                quick_code, quick_name = extract_active_entity_from_history(history, volcano_resp)
            res = VonaTool.execute(quick_code, quick_name)
            res["entity"] = quick_name
            res["date"] = datetime.utcnow().isoformat()
            return res

        # 2.D. Monitoring Assets: CCTV, Seismograf / Helicorder, Peta KRB
        if re.search(r"\b(cctv|kamera\s+pantau|pantauan\s+kamera)\b", text_lower):
            res = MonitoringAssetTool.execute("cctv", quick_code, quick_name)
            res["entity"] = quick_name
            res["date"] = datetime.utcnow().isoformat()
            return res
        if re.search(r"\b(seismograf|seismogram|helicorder|stasiun\s+seismik)\b", text_lower):
            res = MonitoringAssetTool.execute("seismograf", quick_code, quick_name)
            res["entity"] = quick_name
            res["date"] = datetime.utcnow().isoformat()
            return res
        if re.search(r"\b(peta\s+krb|kawasan\s+rawan\s+bencana|peta\s+rawan|peta\s+bahaya)\b", text_lower):
            res = MonitoringAssetTool.execute("peta_krb", quick_code, quick_name)
            res["entity"] = quick_name
            res["date"] = datetime.utcnow().isoformat()
            return res

        # 2.E. Volcano Status Change History ("riwayat status gunung merapi", "sejak kapan siaga")
        if re.search(r"\b(riwayat\s+(?:perubahan\s+)?status|perubahan\s+status|sejak\s+kapan.*(?:siaga|waspada|awas|normal))\b", text_lower):
            if not quick_code and history:
                quick_code, quick_name = extract_active_entity_from_history(history, volcano_resp)
            res = VolcanoHistoryTool.execute(quick_code, quick_name)
            res["entity"] = quick_name
            res["date"] = datetime.utcnow().isoformat()
            return res

        # 2.F. Eruption Frequency Statistics & Volcano Classification (Type A / B / C)
        if re.search(r"\b(statistik\s+(?:letusan|erupsi)|paling\s+banyak\s+(?:meletus|erupsi|letusan)|sering\s+(?:meletus|erupsi)|jumlah\s+letusan)\b", text_lower):
            res = VolcanoStatsAndTypeTool.execute_eruption_stats()
            res["date"] = datetime.utcnow().isoformat()
            return res
        if re.search(r"\b(tipe\s+[abc]|klasifikasi(?:\s+\w+){0,2}\s+gunung|tipe\s+gunung(?:\s+api)?|gunung(?:\s+api)?\s+tipe|tipe\s+apa)\b", text_lower):
            res = VolcanoStatsAndTypeTool.execute_classification(query, quick_code, quick_name)
            res["entity"] = quick_name
            res["date"] = datetime.utcnow().isoformat()
            return res

        # 3. Earthquake & Tsunami
        if re.search(r"\b(gempa|gempabumi|tsunami|seismik)\b", text_lower):
            if re.search(r"\b(mitigasi|panduan|keselamatan|langkah|antisipasi|tindakan|apa yang harus dilakukan)\b", text_lower):
                res = EarthquakeMitigationTool.execute()
            else:
                res = EarthquakeTool.execute(query, geo_location)
                res["output"] = AnswerGenerator.generate(query, res["output"], "EARTHQUAKE", history=history, model=model)
            res["date"] = datetime.utcnow().isoformat()
            return res

        # 4. Ground Movement / Landslide
        if re.search(r"\b(gerak(?:an)?\s*tanah|tanah\s*longsor|longsor|amblas(?:an)?|galodo|sigertan)\b", text_lower):
            if re.search(r"\b(mitigasi|panduan|keselamatan|langkah|antisipasi|tindakan|pencegahan|tanda|gejala)\b", text_lower):
                res = OfficialGuidanceTool.execute(query)
            else:
                res = GroundMovementTool.execute(query)
                res["output"] = AnswerGenerator.generate(query, res["output"], "GROUND_MOVEMENT", history=history, model=model)
            res["date"] = datetime.utcnow().isoformat()
            return res

        # 5. Personal Location & Safety Queries
        if detect_location_question(query):
            res = LocationTool.execute(query, geo_location, location_name=location_name, history=history)
            res["date"] = datetime.utcnow().isoformat()
            return res

        # 6. Volcano Mitigation Guidance (without specific mountain)
        if not explicit_codes and re.search(r"\b(mitigasi|panduan|keselamatan|evakuasi|antisipasi)\b", text_lower) and re.search(r"\b(erupsi|letusan|gunung|vulkanik)\b", text_lower):
            res = OfficialGuidanceTool.execute(query)
            if res["status"] == "success":
                res["date"] = datetime.utcnow().isoformat()
                return res

        # 7. Aggregate Volcano Status / Active List
        has_volcano_term = bool(re.search(r"\bgunung(?:\s+api|\s+berapi)?\b", text_lower))
        is_aggregate = (
            bool(re.search(r"\b(?:gunung(?:\s+api)?)\s+(?:yang\s+)?(?:berstatus\s+|status\s+|level\s+)?(waspada|siaga|awas|normal|aktif)\b", text_lower))
            or bool(re.search(r"\b(daftar|seluruh|semua|apa\s+saja|mana\s+saja|berapa)\b.*\bgunung", text_lower))
            or bool(re.search(r"\bgunung(?:\s+api)?\b.*\b(apa\s+saja|mana\s+saja|berapa|di\s+indonesia)\b", text_lower))
            or check_if_mount_level(query)
        ) and not (explicit_codes and not re.search(r"\b(daftar|semua|seluruh|apa\s+saja|mana\s+saja)\b", text_lower))

        if is_aggregate:
            res = VolcanoActiveListTool.execute(query)
            res["date"] = datetime.utcnow().isoformat()
            return res

        # 8. Specific Volcano Resolution (Explicit or Anaphora from Conversation Context)
        volcano_code = explicit_codes[0] if explicit_codes else detect_volcano_name(query, volcano_resp)
        volcano_name = None
        if volcano_code and volcano_resp:
            matched_v = next((v for v in volcano_resp if (v.get("ga_code") or "").upper() == volcano_code.upper()), None)
            if matched_v:
                volcano_name = matched_v.get("ga_nama_gapi")
            else:
                volcano_code = None

        if not volcano_code and history:
            is_anaphoric = bool(
                re.search(r"\b(gunung\s+(?:tersebut|itu|ini)|rekomendasi(?:nya)?|kondisi(?:nya)?|status(?:nya)?|erupsi(?:nya)?|letusan(?:nya)?|radius(?:nya)?|kapan\s+terakhir)\b", text_lower)
            )
            if is_anaphoric:
                volcano_code, volcano_name = extract_active_entity_from_history(history, volcano_resp)

        # 9. Volcano Eruption Query
        is_eruption = bool(
            re.search(r"\b(erupsi|letusan|meletus)\b", text_lower)
            or (volcano_code and re.search(r"\b(kapan|terakhir)\b", text_lower))
        )
        if is_eruption:
            res = VolcanoEruptionTool.execute(volcano_code, volcano_name, query, volcano_resp)
            res["output"] = AnswerGenerator.generate(query, res["output"], "VOLCANO_ERUPTION", history=history, entity=volcano_name, model=model)
            res["entity"] = volcano_name
            res["date"] = datetime.utcnow().isoformat()
            return res

        # 10. Specific Volcano Status / Recommendations
        if volcano_code:
            res = VolcanoStatusTool.execute(volcano_code, volcano_resp, user_input=query)
            res["entity"] = volcano_name
            res["date"] = datetime.utcnow().isoformat()
            return res

        # 11. Unrecognized named volcano suggestion
        named_m = re.search(r"\b(?:gunung|gn\.?)\s+([a-zA-Z\s\-]+)", text_lower)
        if named_m and volcano_resp:
            cand = " ".join(w for w in re.findall(r"[a-z]+", named_m.group(1)) if w not in STOPWORDS and w not in {"api", "berapi", "aktif"})
            if cand:
                best_name, best_score = None, 0
                for v in volcano_resp:
                    vn = (v.get("ga_nama_gapi") or "").strip()
                    score = max([fuzz.ratio(cand, vn.lower())] + [fuzz.ratio(cand, p) for p in vn.lower().split()])
                    if score > best_score:
                        best_score, best_name = score, vn
                if best_score >= 60 and best_name:
                    msg = (
                        f"Gunung {cand.title()} tidak ditemukan dalam daftar pemantauan resmi PVMBG.\n"
                        f"Apakah yang Anda maksud Gunung {best_name}?"
                    )
                else:
                    msg = (
                        f"Gunung {cand.title()} tidak ditemukan dalam daftar gunung api aktif yang dipantau PVMBG - MAGMA Indonesia.\n"
                        "Silakan periksa kembali ejaan nama gunung, atau tanyakan 'Gunung apa saja yang berstatus Siaga atau Waspada?'."
                    )
                return {
                    "status": "success",
                    "output": msg,
                    "api_call": None,
                    "response": None,
                    "intent": "VOLCANO_NOT_FOUND",
                    "date": datetime.utcnow().isoformat(),
                }

        # 12. General Geological Concept or Out-of-Scope Fallback
        # Try official MAGMA glossary one more time before LLM fallback
        glos_fb = GlossaryTool.execute(query)
        if glos_fb["status"] == "success":
            glos_fb["date"] = datetime.utcnow().isoformat()
            return glos_fb

        geo_terms = {
            "gunung", "gempa", "tsunami", "longsor", "tanah", "vulkanik", "seismik", "magma",
            "lahar", "lava", "kawah", "kaldera", "erupsi", "letusan", "geologi", "pvmbg",
            "esdm", "mitigasi", "bencana", "status", "level", "waspada", "siaga", "awas",
            "normal", "aman", "vona", "var", "evakuasi", "abu", "radius",
            "cctv", "seismograf", "helicorder", "krb", "glosarium", "tipe", "klasifikasi",
            "statistik", "freatik", "degassing", "piroklastik", "solfatara", "fumarola",
        }
        if set(re.findall(r"[a-z]+", text_lower)) & geo_terms:
            llm_reply = model_chat(
                [
                    LLMMessage(
                        "system",
                        "Anda adalah LAVA, asisten edukasi & informasi kebencanaan geologi PVMBG - MAGMA Indonesia via WhatsApp. "
                        "Jawab pertanyaan edukasi geologi/mitigasi secara akurat, ringkas, ramah, tanpa markdown bintang (*). "
                        "Jika pertanyaan meminta status real-time gunung/daerah tertentu yang belum disebutkan, minta pengguna menyebutkannya.",
                    ),
                    LLMMessage("user", f"Riwayat:\n{history[-500:]}\n\nPertanyaan: {query}"),
                ],
                model=model,
                temperature=0.25,
                max_tokens=700,
            )
            if llm_reply:
                return {
                    "status": "success",
                    "output": llm_reply,
                    "api_call": None,
                    "response": None,
                    "intent": "GEOLOGICAL_QA",
                    "date": datetime.utcnow().isoformat(),
                }

        return {
            "status": "success",
            "output": (
                "Maaf, pertanyaan tersebut berada di luar layanan kebencanaan geologi LAVA.\n\n"
                "LAVA siap membantu Anda melalui WhatsApp (teks, voice note, dan bahasa daerah) untuk:\n"
                "1. Status aktivitas gunung api Indonesia & rekomendasi PVMBG\n"
                "2. Laporan gempa bumi, tsunami, dan gerakan tanah (longsor) terkini\n"
                "3. Cek potensi bahaya dari Share Location & peringatan kebencanaan otomatis berbasis lokasi\n"
                "4. Panduan mitigasi & keselamatan bencana geologi\n\n"
                "Ketik /help untuk melihat daftar perintah LAVA."
            ),
            "api_call": None,
            "response": None,
            "intent": "OUT_OF_SCOPE",
            "date": datetime.utcnow().isoformat(),
        }
