"""Tool-based Disaster QA Agent Router for LAVA (PVMBG / MAGMA Indonesia).

Combines:
- Real-time MAGMA API geological hazards (volcanoes, earthquakes, tsunami, ground movement,
  personal geolocation safety, official PVMBG guidance) — ALWAYS prioritized for live status.
- Admin-curated RAG Knowledge Base (procedures, evacuation guides, SOPs) with strict
  prompt-injection defense and source/page attribution.
- Multi-turn entity continuity & anaphora resolution.
"""

from __future__ import annotations

import html
import json
import logging
import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Literal, Optional, Tuple

from pydantic import BaseModel
from rapidfuzz import fuzz

from services.check_status_magma import (
    filter_data_by_intent,
    format_volcano_status_markdown,
    return_status,
)
from services.llm_client import LLMMessage, model_chat
from services.magma_client import (
    call_api,
    fix_mojibake,
    get_earthquake_list,
    get_earthquakes_by_min_magnitude,
    get_geohazard_location_awareness,
    get_ground_movement_list,
    get_latest_earthquake_data,
    get_latest_eruptions,
    get_latest_ground_movement_data,
    get_mount_code,
    get_recent_eruption_events,
    get_today_eruption_events,
    get_volcano_eruptions_by_code,
    get_volcano_status_dates,
    get_volcano_var_data,
    get_vona_records,
    load_volcano_cache,
    resolve_api_url,
)
from services.rag_retrieval import RagRetrievalService
from utils.extraction import (
    AMBIGUOUS_COMMON_WORD_VOLCANOES,
    STOPWORDS,
    check_if_mount_level,
    detect_volcano_codes,
    detect_volcano_name,
    is_ambiguous_volcano_match_allowed,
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

def _volcano_data_unavailable() -> Dict[str, Any]:
    return {
        "status": "error",
        "intent": "DATA_UNAVAILABLE",
        "output": (
            "Data gunung api dari MAGMA Indonesia belum berhasil diakses. "
            "LAVA belum dapat memastikan status, aktivitas, atau rekomendasi terbaru. "
            "Silakan coba lagi atau cek https://magma.esdm.go.id/ dan arahan PVMBG/BPBD setempat."
        ),
        "api_call": resolve_api_url("/api/v2/volcano/list"),
        "response": None,
        "date": datetime.utcnow().isoformat(),
    }


PVMBG_LEVEL_SPECS: dict[int, dict[str, str]] = {
    1: {
        "name": "Level I (Normal)",
        "short": "Normal",
        "position": "tingkat ke-1 (terendah) dari 4 level aktivitas gunung api",
        "activity": "Aktivitas vulkanik berada pada tingkat dasar (baseline) dan belum menunjukkan peningkatan menuju letusan.",
        "action": "Tetap patuhi rekomendasi tiap gunung karena gas berbahaya dapat muncul di kawah aktif. Status Normal bukan izin pendakian.",
    },
    2: {
        "name": "Level II (Waspada)",
        "short": "Waspada",
        "position": "tingkat ke-2 dari 4 level aktivitas gunung api (di atas Normal, di bawah Siaga)",
        "activity": "Mulai teramati peningkatan aktivitas visual maupun kegempaan di atas kondisi normal.",
        "action": "Patuhi radius dan sektor bahaya pada rekomendasi resmi PVMBG untuk gunung tersebut serta tingkatkan kewaspadaan.",
    },
    3: {
        "name": "Level III (Siaga)",
        "short": "Siaga",
        "position": "tingkat ke-3 dari 4 level aktivitas gunung api (di atas Waspada, di bawah Awas)",
        "activity": "Peningkatan aktivitas berlangsung nyata, intensif, dan berpeluang menuju letusan utama.",
        "action": "Hindari seluruh zona bahaya sesuai rekomendasi resmi PVMBG dan siapkan langkah evakuasi sesuai arahan BPBD setempat.",
    },
    4: {
        "name": "Level IV (Awas)",
        "short": "Awas",
        "position": "tingkat ke-4 (tertinggi/kritis) dari 4 level aktivitas gunung api",
        "activity": "Kondisi kritis: letusan utama sedang berlangsung atau diperkirakan segera terjadi dalam waktu dekat.",
        "action": "Segera ikuti arahan evakuasi resmi PVMBG dan BPBD untuk seluruh wilayah terdampak yang ditetapkan.",
    },
}

_PAIR_DIFF_SUMMARIES: dict[tuple[int, int], str] = {
    (1, 2): (
        "Level I (Normal) berarti aktivitas gunung api masih pada tingkat dasar (baseline), "
        "sedangkan Level II (Waspada) berarti sudah mulai teramati peningkatan aktivitas visual atau kegempaan di atas normal."
    ),
    (2, 3): (
        "Level II (Waspada) berarti aktivitas gunung api baru mulai meningkat di atas normal, "
        "sedangkan Level III (Siaga) lebih tinggi karena peningkatan aktivitas sudah nyata, berpeluang menuju letusan, "
        "dan memerlukan kesiapan evakuasi."
    ),
    (3, 4): (
        "Level III (Siaga) berarti peningkatan aktivitas nyata dan berpeluang menuju letusan (tahap kesiapan evakuasi), "
        "sedangkan Level IV (Awas) adalah tingkat kritis saat letusan utama sedang berlangsung atau segera terjadi "
        "sehingga wilayah terdampak wajib segera dievakuasi."
    ),
}


def _extract_mentioned_pvmbg_levels(query: str) -> list[int]:
    ql = (query or "").lower()
    levels: list[int] = []
    checks = [
        (1, r"\b(normal|level\s*(?:1|i)(?!\w))\b"),
        (2, r"\b(waspada|level\s*(?:2|ii)(?!\w))\b"),
        (3, r"\b(siaga|level\s*(?:3|iii)(?!\w))\b"),
        (4, r"\b(awas|level\s*(?:4|iv)(?!\w))\b"),
    ]
    for lvl, pat in checks:
        if re.search(pat, ql):
            levels.append(lvl)
    return levels


def _build_pvmbg_level_guidance(query: str) -> str:
    """Build focused comparison (2-3 levels), single-level explanation, or full 4-level PVMBG standard."""
    ql = (query or "").lower()
    asks_all = bool(re.search(r"\b(semua|seluruh|keempat|4\s+level|tiap\s+tingkat|setiap\s+tingkat|tingkat(?:an)?\s+status)\b", ql))
    mentioned = _extract_mentioned_pvmbg_levels(ql)

    if len(mentioned) in (2, 3) and not asks_all:
        lo, hi = mentioned[0], mentioned[-1]
        summary = _PAIR_DIFF_SUMMARIES.get((lo, hi)) or (
            f"{PVMBG_LEVEL_SPECS[hi]['name']} memiliki tingkat kewaspadaan lebih tinggi dibanding "
            f"{PVMBG_LEVEL_SPECS[lo]['name']} dalam standar 4 tingkat aktivitas gunung api PVMBG "
            "(Level I Normal → Level II Waspada → Level III Siaga → Level IV Awas)."
        )
        lines = [
            f"📌 Inti Perbedaan: {summary}",
            "\nPerbandingan Standar PVMBG - Badan Geologi:",
        ]
        for idx, lvl in enumerate(mentioned, 1):
            spec = PVMBG_LEVEL_SPECS[lvl]
            lines.append(
                f"\n{idx}. {spec['name']}:\n"
                f"- Kondisi aktivitas: {spec['activity']}\n"
                f"- Tindakan masyarakat: {spec['action']}"
            )
        lines.append(
            "\nCatatan: Batas zona bahaya dan pembukaan jalur pendakian harus diperiksa pada rekomendasi khusus tiap gunung, "
            "bukan disimpulkan dari level saja.\n"
            "Sumber: Standar Tingkat Aktivitas Gunung Api, PVMBG - Badan Geologi"
        )
        return "\n".join(lines)

    if len(mentioned) == 1 and not asks_all:
        spec = PVMBG_LEVEL_SPECS[mentioned[0]]
        return (
            f"📌 {spec['name']} adalah {spec['position']} menurut standar PVMBG - Badan Geologi.\n\n"
            f"- Kondisi aktivitas: {spec['activity']}\n"
            f"- Tindakan masyarakat: {spec['action']}\n\n"
            "Urutan lengkap: Level I (Normal) → Level II (Waspada) → Level III (Siaga) → Level IV (Awas).\n"
            "Catatan: Batas zona bahaya dan pembukaan jalur pendakian harus diperiksa pada rekomendasi khusus tiap gunung, "
            "bukan disimpulkan dari level saja.\n"
            "Sumber: Standar Tingkat Aktivitas Gunung Api, PVMBG - Badan Geologi"
        )

    return (
        "📋 Standar Tingkat Aktivitas Gunung Api (PVMBG - Badan Geologi, Kementerian ESDM):\n\n"
        "1. Level I (Normal):\n"
        "- Aktivitas vulkanik berada pada tingkat dasar (baseline).\n"
        "- Tetap patuhi rekomendasi tiap gunung; gas berbahaya dapat muncul di kawah aktif. Level Normal bukan izin pendakian.\n\n"
        "2. Level II (Waspada):\n"
        "- Mulai teramati peningkatan aktivitas visual maupun kegempaan di atas normal.\n"
        "- Patuhi radius dan sektor bahaya pada rekomendasi PVMBG untuk gunung tersebut.\n\n"
        "3. Level III (Siaga):\n"
        "- Peningkatan aktivitas berlangsung nyata dan berpeluang menuju letusan.\n"
        "- Hindari zona bahaya sesuai rekomendasi PVMBG dan siapkan langkah evakuasi sesuai arahan BPBD.\n\n"
        "4. Level IV (Awas):\n"
        "- Kondisi kritis: letusan utama sedang berlangsung atau segera terjadi.\n"
        "- Ikuti arahan evakuasi PVMBG dan BPBD untuk wilayah yang ditetapkan.\n\n"
        "Catatan: Batas zona bahaya dan pembukaan jalur pendakian harus diperiksa pada rekomendasi khusus tiap gunung, "
        "bukan disimpulkan dari level saja.\n"
        "Sumber: PVMBG - Badan Geologi, Kementerian ESDM"
    )


OFFICIAL_PVMBG_GUIDANCE = [
    {
        "id": "status_levels_full",
        "title": "Pedoman Standar Tingkat Aktivitas Gunung Api (PVMBG - Badan Geologi)",
        "matches": lambda q: bool(
            re.search(r"\b(tingkat(?:an)?|status|level)\b.*?\b(normal|waspada|siaga|awas)\b", q)
            or re.search(r"\b(arti|maksud|makna|definisi|pengertian|penjelasan|jelaskan)\b.*?\b(tingkat(?:an)?|status|level|normal|waspada|siaga|awas)\b", q)
            or re.search(r"\b(beda|perbedaan)\b.*?\b(waspada|siaga|awas|normal)\b", q)
            or re.search(r"\btingkat(?:an)?\s+status\b", q)
        ),
        "builder": _build_pvmbg_level_guidance,
    },
    {
        "id": "vona_definition",
        "title": "Pengertian VONA (Volcano Observatory Notice for Aviation)",
        "matches": lambda q: bool(
            (
                re.search(r"\b(apa\s+itu|itu\s+apa|arti|pengertian|definisi|maksud|jelaskan)\b", q)
                and re.search(r"\b(vona|kode\s+warna\s+penerbangan|peringatan\s+penerbangan)\b", q)
            )
        ),
        "content": (
            "✈️ VONA (Volcano Observatory Notice for Aviation) adalah peringatan resmi gunung api khusus untuk "
            "keselamatan penerbangan yang diterbitkan oleh PVMBG - Badan Geologi.\n\n"
            "VONA menggunakan 4 kode warna standar penerbangan internasional (ICAO):\n"
            "- 🟢 GREEN (Hijau): Aktivitas gunung api normal, tidak ada ancaman abu vulkanik.\n"
            "- 🟡 YELLOW (Kuning): Aktivitas meningkat di atas normal atau mulai mereda pasca-erupsi.\n"
            "- 🟠 ORANGE (Oranye): Aktivitas meningkat dengan peluang erupsi, atau sedang terjadi erupsi dengan abu vulkanik terbatas.\n"
            "- 🔴 RED (Merah): Erupsi besar sedang berlangsung atau segera terjadi dengan sebaran abu vulkanik signifikan ke jalur penerbangan.\n\n"
            "Sumber: MAGMA Indonesia, PVMBG — https://magma.esdm.go.id/"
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


def _clean_html(raw: Optional[str], max_len: Optional[int] = 450, preserve_lines: bool = True) -> str:
    if not raw:
        return ""
    text = fix_mojibake(str(raw)).replace("\r\n", "\n").replace("\r", "\n")
    if preserve_lines:
        text = re.sub(r"(?i)<br\s*/?>|</(?:p|div|li|tr|h[1-6])>", "\n", text)
        text = re.sub(r"<[^>]+>", " ", text)
        text = fix_mojibake(html.unescape(text))
        normalized_lines: list[str] = []
        for raw_line in text.split("\n"):
            line = re.sub(r"[ \t\f\v]+", " ", raw_line).strip()
            if not line:
                continue
            # Split inline numbered items (e.g. "...G. Bromo. 2. Masyarakat...") onto separate lines.
            line = re.sub(r"(?<=:)\s+(?=1\.\s+[A-Z])", "\n", line)
            line = re.sub(r"(?<=[.;:])\s+(?=(?:[2-9]|[12]\d)\.\s+[A-Z])", "\n", line)
            for sub in line.split("\n"):
                sub = sub.strip()
                if sub:
                    normalized_lines.append(sub)
        cleaned = "\n".join(normalized_lines)
    else:
        cleaned = fix_mojibake(html.unescape(re.sub(r"<[^>]+>", " ", text)))
        cleaned = re.sub(r"\s+", " ", cleaned).strip()

    if max_len is not None and len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip() + "..."
    return cleaned


def _clean_recommendation(raw: Optional[str], max_len: Optional[int] = None) -> str:
    """Format PVMBG recommendations with clean line breaks per point and without duplicate heading."""
    cleaned = _clean_html(raw, max_len=max_len, preserve_lines=True)
    if not cleaned:
        return ""
    lines = cleaned.split("\n")
    if lines and re.fullmatch(r"(?i)rekomendasi\s*:?", lines[0].strip()):
        lines = lines[1:]
    return "\n".join(lines).strip()


_VOLCANO_SAFETY_QUERY_RE = re.compile(
    r"(?i)\b("
    r"aman(?:kah)?|bahaya(?:kah)?|berbahaya|rawan|"
    r"didaki|mendaki|pendakian|daki|naik(?:\s+ke)?|muncak|"
    r"dikunjungi|berkunjung|wisata|berwisata|rekreasi|liburan|"
    r"didekati|mendekati|mendekat|"
    r"boleh(?:\s+kah)?|diperbolehkan|diizinkan|layak|bisa\s+(?:didaki|naik|dikunjungi|wisata|mendaki|didekati)|"
    r"ditutup|dibuka|tutup|buka"
    r")\b"
)
_VOLCANO_CLIMB_RE = re.compile(
    r"(?i)\b(didaki|mendaki|pendakian|daki|naik(?:\s+ke)?|muncak|didekati|mendekati|mendekat)\b"
)
_VOLCANO_VISIT_RE = re.compile(r"(?i)\b(dikunjungi|berkunjung|wisata|berwisata|rekreasi|liburan)\b")
_VOLCANO_DANGER_POLARITY_RE = re.compile(r"(?i)\b(bahaya(?:kah)?|berbahaya|rawan)\b")
_VOLCANO_OPEN_CLOSE_RE = re.compile(r"(?i)\b(ditutup|dibuka|tutup|buka)\b")
_VOLCANO_SAFE_POLARITY_RE = re.compile(
    r"(?i)\b(aman(?:kah)?|boleh(?:\s+kah)?|diperbolehkan|diizinkan|layak|bisa|dibuka|buka)\b"
)
_FUTURE_TIME_RE = re.compile(
    r"(?i)\b(besok|esok|lusa|nanti|minggu\s+depan|pekan\s+depan|bulan\s+depan|"
    r"tahun\s+depan|akhir\s+pekan|weekend|libur(?:an)?|rencana|akan|sesuk|isukan)\b"
)
_YES_NO_ERUPTION_RE = re.compile(
    r"(?i)\b(apakah|baru\s+saja|hari\s+ini|sedang|lagi|sekarang|saat\s+ini|tadi|barusan|today|ada)\b"
)


def _wib_today():
    return (datetime.utcnow() + timedelta(hours=7)).date()


def _parse_iso_date(raw: Optional[str]):
    if not raw:
        return None
    m = re.search(r"(\d{4}-\d{2}-\d{2})", str(raw))
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1), "%Y-%m-%d").date()
    except ValueError:
        return None


def _build_volcano_safety_verdict(name: str, level: Optional[int], user_input: str) -> Optional[str]:
    """Build a direct, grounded Yes/No conclusion for volcano safety, hiking, or danger questions."""
    if not user_input or not _VOLCANO_SAFETY_QUERY_RE.search(user_input):
        return None

    asks_climb = bool(_VOLCANO_CLIMB_RE.search(user_input))
    asks_visit = bool(_VOLCANO_VISIT_RE.search(user_input))
    asks_open_close = bool(_VOLCANO_OPEN_CLOSE_RE.search(user_input))
    asks_danger = bool(_VOLCANO_DANGER_POLARITY_RE.search(user_input)) and not bool(
        _VOLCANO_SAFE_POLARITY_RE.search(user_input)
    )
    asks_future = bool(_FUTURE_TIME_RE.search(user_input))

    if level is None:
        verdict = (
            f"Kesimpulan: Belum dapat dipastikan aman atau tidak, karena data status Gunung {name} "
            "dari MAGMA belum tersedia. Hindari mendekati kawah sebelum memeriksa informasi resmi PVMBG atau BPBD setempat."
        )
    elif level == 4:
        if asks_danger:
            verdict = (
                f"Kesimpulan: Ya, Gunung {name} saat ini berbahaya dan berada pada kondisi kritis Level IV (Awas). "
                "Jauhi seluruh zona bahaya dan segera ikuti arahan evakuasi resmi PVMBG dan BPBD setempat."
            )
        else:
            verdict = (
                f"Kesimpulan: Tidak, Gunung {name} tidak aman untuk didaki maupun dikunjungi karena saat ini "
                "berstatus Level IV (Awas). Jauhi seluruh zona bahaya dan ikuti arahan evakuasi resmi PVMBG dan BPBD setempat."
            )
    elif level == 3:
        if asks_danger:
            verdict = (
                f"Kesimpulan: Ya, Gunung {name} saat ini memiliki potensi bahaya tinggi karena berstatus Level III (Siaga). "
                "Hindari zona bahaya sesuai arahan resmi PVMBG di bawah ini."
            )
        elif asks_open_close and not asks_climb and not asks_visit:
            verdict = (
                f"Kesimpulan: Tidak aman untuk dimasuki — zona bahaya dan puncak Gunung {name} harus dijauhi "
                "karena saat ini berstatus Level III (Siaga). Untuk status resmi penutupan jalur, ikuti pengumuman "
                "pengelola taman nasional dan BPBD setempat."
            )
        else:
            verdict = (
                f"Kesimpulan: Tidak, Gunung {name} tidak aman untuk didaki atau didekati karena saat ini "
                "berstatus Level III (Siaga). Jauhi puncak, kawah, dan seluruh zona bahaya sesuai arahan resmi PVMBG di bawah ini."
            )
    elif level == 2:
        if asks_danger:
            verdict = (
                f"Kesimpulan: Ya, Gunung {name} memiliki potensi bahaya di sekitar kawah karena saat ini "
                "berstatus Level II (Waspada). Hindari aktivitas di dalam radius bahaya sesuai arahan resmi PVMBG di bawah ini."
            )
        elif asks_open_close and not asks_climb and not asks_visit:
            verdict = (
                f"Kesimpulan: Area puncak dan radius bahaya Gunung {name} tidak aman didekati karena berstatus "
                "Level II (Waspada). Data MAGMA tidak mencatat status buka-tutup jalur; pastikan pengumuman resmi "
                "pengelola taman nasional atau BPBD setempat."
            )
        elif asks_climb:
            verdict = (
                f"Kesimpulan: Tidak, mendaki ke puncak atau mendekati kawah Gunung {name} tidak disarankan karena "
                "saat ini berstatus Level II (Waspada). Patuhi batas radius bahaya sesuai arahan resmi PVMBG di bawah ini "
                "dan pastikan izin resmi pengelola taman nasional atau BPBD setempat."
            )
        elif asks_visit:
            verdict = (
                f"Kesimpulan: Tidak aman untuk mendekati kawah atau puncak Gunung {name} karena saat ini berstatus "
                "Level II (Waspada). Aktivitas di luar zona terlarang sesuai arahan resmi PVMBG di bawah ini tetap harus mengikuti "
                "izin dan ketentuan pengelola wisata atau BPBD setempat."
            )
        else:
            verdict = (
                f"Kesimpulan: Tidak sepenuhnya aman, khususnya di sekitar puncak dan kawah, karena Gunung {name} "
                "saat ini berstatus Level II (Waspada). Patuhi batas radius bahaya sesuai arahan resmi PVMBG di bawah ini."
            )
    elif level == 1:
        if asks_danger:
            verdict = (
                f"Kesimpulan: Tidak dalam status darurat vulkanik saat ini — Gunung {name} berstatus Level I (Normal), "
                "namun potensi bahaya lokal di sekitar kawah tetap ada dan status Normal bukan izin pendakian. "
                "Tetap patuhi arahan resmi PVMBG di bawah ini dan pengelola setempat."
            )
        elif asks_open_close and not asks_climb and not asks_visit:
            verdict = (
                f"Kesimpulan: Tidak bisa dipastikan dari data MAGMA saja. Status vulkanik Gunung {name} saat ini "
                "Level I (Normal), namun status Normal bukan izin pendakian dan MAGMA tidak mencatat buka-tutup jalur. "
                "Pastikan ke pengelola taman nasional atau BPBD setempat."
            )
        elif asks_climb or asks_visit:
            verdict = (
                f"Kesimpulan: Tidak bisa dipastikan aman hanya dari status vulkanik. Saat ini Gunung {name} berstatus "
                "Level I (Normal), namun status Normal bukan izin pendakian maupun jaminan keamanan mutlak. "
                "Patuhi batas kawah sesuai arahan resmi PVMBG di bawah ini serta pastikan izin pembukaan jalur dan kondisi cuaca "
                "dari pengelola taman nasional atau BPBD setempat."
            )
        else:
            verdict = (
                f"Kesimpulan: Secara aktivitas vulkanik, Gunung {name} saat ini berstatus Level I (Normal), "
                "namun status Normal bukan izin pendakian maupun jaminan bebas bahaya di sekitar kawah. "
                "Tetap patuhi arahan resmi PVMBG di bawah ini dan pengelola setempat."
            )
    else:
        return None

    if asks_future:
        verdict += (
            "\nCatatan: LAVA hanya merujuk data resmi MAGMA PVMBG terbaru dan tidak menjamin keamanan "
            "untuk waktu mendatang karena aktivitas gunung api dapat berubah sewaktu-waktu."
        )
    return f"📌 {verdict}"


_VOLCANO_EVACUATION_QUERY_RE = re.compile(
    r"(?i)\b("
    r"ruang\s+evakuasi|tempat\s+evakuasi|lokasi\s+evakuasi|jalur\s+evakuasi|rute\s+evakuasi|"
    r"posko(?:\s+(?:evakuasi|pengungsian|darurat))?|barak(?:\s+pengungsian)?|"
    r"pengungsian|tempat\s+mengungsi|shelter|titik\s+kumpul|evakuasi|mengungsi"
    r")\b"
)
_VOLCANO_SHELTER_LOCATION_RE = re.compile(
    r"(?i)\b("
    r"ruang\s+evakuasi|tempat\s+evakuasi|lokasi\s+evakuasi|jalur\s+evakuasi|rute\s+evakuasi|"
    r"posko|barak|pengungsian|tempat\s+mengungsi|shelter|titik\s+kumpul"
    r")\b"
)


def _build_volcano_evacuation_guidance(
    name: str,
    level: Optional[int],
    loc: str,
    user_input: str,
) -> Optional[str]:
    """Provide direct, grounded evacuation & shelter boundary guidance for a specific volcano (Test J10)."""
    if not user_input or not _VOLCANO_EVACUATION_QUERY_RE.search(user_input):
        return None

    asks_shelter_loc = bool(_VOLCANO_SHELTER_LOCATION_RE.search(user_input))
    area_note = f" di wilayah {loc}" if loc else ""
    if level == 4:
        urgency = (
            f"Gunung {name} saat ini berstatus Level IV (Awas), sehingga masyarakat di zona terdampak "
            "wajib segera mengikuti arahan evakuasi resmi PVMBG dan BPBD setempat."
        )
    elif level == 3:
        urgency = (
            f"Gunung {name} saat ini berstatus Level III (Siaga), sehingga masyarakat sekitar perlu "
            "menjauhi seluruh zona bahaya dan berada pada tahap kesiapan evakuasi sesuai arahan BPBD setempat."
        )
    elif level == 2:
        urgency = (
            f"Gunung {name} saat ini berstatus Level II (Waspada); pastikan Anda memahami jalur evakuasi "
            "resmi setempat dan menjauhi radius bahaya PVMBG."
        )
    elif level == 1:
        urgency = (
            f"Gunung {name} saat ini berstatus Level I (Normal), namun memahami jalur evakuasi dan titik "
            "kumpul aman tetap penting sebagai kesiapsiagaan."
        )
    else:
        urgency = (
            f"Pastikan Anda selalu mengikuti arahan evakuasi resmi dari PVMBG dan BPBD setempat untuk sekitar Gunung {name}."
        )

    if asks_shelter_loc:
        return (
            f"📌 Informasi Ruang & Jalur Evakuasi Gunung {name}:\n"
            "Data resmi MAGMA Indonesia (PVMBG) tidak memuat daftar alamat fisik ruang evakuasi, barak pengungsian, "
            "maupun titik kumpul. "
            f"{urgency}\n\n"
            f"Langkah evakuasi dan cara mengetahui titik pengungsian resmi{area_note}:\n"
            "1. Hubungi atau pantau BPBD kabupaten/kota setempat, posko tanggap darurat, perangkat desa/kecamatan, "
            "atau rambu jalur evakuasi resmi di lapangan untuk lokasi barak pengungsian dan titik kumpul aktif terdekat.\n"
            "2. Jauhi radius dan sektor bahaya resmi PVMBG pada bagian di bawah ini, serta hindari lembah dan alur sungai "
            "yang berhulu di puncak (jalur potensi awan panas dan lahar).\n"
            "3. Siapkan Tas Siaga Bencana (masker, kacamata, air minum, obat, senter, dokumen penting) dan prioritaskan "
            "evakuasi lansia, anak, ibu hamil, serta penyandang disabilitas.\n"
            "4. Untuk mencari SOP atau panduan evakuasi dari dokumen Knowledge Base, ketik /doc <pertanyaan>."
        )

    return (
        f"📌 Panduan Evakuasi & Kesiapsiagaan Gunung {name}:\n"
        f"{urgency}\n\n"
        f"Langkah evakuasi yang disarankan (PVMBG & BPBD{area_note}):\n"
        "1. Ikuti rambu jalur evakuasi menuju titik kumpul atau barak pengungsian resmi yang ditetapkan BPBD setempat.\n"
        "2. Jauhi seluruh radius dan sektor bahaya resmi PVMBG di bawah ini serta hindari lembah sungai berhulu di puncak.\n"
        "3. Siapkan Tas Siaga Bencana (masker, kacamata, air minum, obat, senter, dokumen penting) dan prioritaskan "
        "kelompok rentan.\n"
        "4. Untuk mencari SOP evakuasi rinci pada dokumen Knowledge Base, ketik /doc <pertanyaan>."
    )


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
        is_week = bool(re.search(r"\b(minggu\s+ini|pekan\s+ini|7\s+hari|seminggu|sepekan)\b", user_input, re.IGNORECASE))
        if not volcano_code and is_week:
            recent = get_recent_eruption_events(days=7, max_pages=4)
            if recent.get("available") is False:
                return _volcano_data_unavailable()
            events = recent.get("events", [])
            start_d = recent.get("start_date")
            end_d = recent.get("end_date")
            if not events:
                output_text = (
                    f"Belum ada catatan erupsi pada halaman data MAGMA yang berhasil diperiksa selama 7 hari terakhir "
                    f"({start_d} s.d. {end_d}). Ini bukan kepastian bahwa tidak terjadi erupsi."
                )
            else:
                grouped: dict[str, dict[str, Any]] = {}
                for ev in events:
                    vname = ev.get("nama_gunung_api") or "Gunung Api"
                    if vname not in grouped:
                        grouped[vname] = {
                            "count": 0,
                            "latest": ev.get("local_datetime") or ev.get("local_date") or "-",
                            "tz": (ev.get("time_zone") or "").strip(),
                        }
                    grouped[vname]["count"] += 1
                ranked_v = sorted(grouped.items(), key=lambda item: (-item[1]["count"], item[0]))
                lines = [
                    f"🌋 Berdasarkan data VEN MAGMA Indonesia yang berhasil diperiksa ({start_d} s.d. {end_d}), "
                    f"tercatat {len(events)} laporan erupsi dari {len(ranked_v)} gunung api:"
                ]
                for idx, (vname, info) in enumerate(ranked_v, 1):
                    tz_part = f" {info['tz']}" if info["tz"] else ""
                    lines.append(
                        f"{idx}. Gunung {vname} — {info['count']} laporan (terakhir: {info['latest']}{tz_part})"
                    )
                if recent.get("partial"):
                    lines.append(
                        "\nCatatan: Pencarian mencakup halaman VEN terbaru MAGMA dan belum memuat seluruh riwayat 7 hari penuh."
                    )
                lines.append("Sumber: MAGMA Indonesia, PVMBG — https://magma.esdm.go.id/")
                output_text = "\n".join(lines)
            return {
                "status": "success",
                "output": output_text,
                "api_call": resolve_api_url("/api/v2/volcano/ven"),
                "response": events[:15],
                "intent": "VOLCANO_ERUPTION",
            }

        is_today = bool(re.search(r"\b(hari ini|today|sekarang|saat ini|terbaru|terkini)\b", user_input, re.IGNORECASE))
        if not volcano_code and is_today:
            eruption_data = get_today_eruption_events()
            if eruption_data.get("available") is False:
                return _volcano_data_unavailable()
            events = eruption_data.get("events", [])
            obs_date = eruption_data.get("date")
            if not events:
                output_text = "Belum ada catatan erupsi pada halaman data MAGMA yang berhasil diperiksa hari ini. Ini bukan kepastian bahwa tidak terjadi erupsi."
            else:
                names = sorted({e.get("nama_gunung_api") for e in events if e.get("nama_gunung_api")})
                asks_yn = bool(_YES_NO_ERUPTION_RE.search(user_input or ""))
                header_line = (
                    f"📌 Kesimpulan: Ya, tercatat {len(events)} kejadian erupsi pada {obs_date} dari {len(names)} gunung api ({', '.join(names)}):"
                    if asks_yn
                    else f"🌋 Tercatat {len(events)} kejadian erupsi pada {obs_date} dari {len(names)} gunung api ({', '.join(names)}):"
                )
                lines = [header_line]
                for i, ev in enumerate(events[:5], 1):
                    dt = ev.get("local_datetime") or ev.get("local_date")
                    tz = ev.get("time_zone") or ""
                    kolom = ev.get("kolom_abu") or {}
                    ash = f", kolom abu ±{kolom['tinggi_di_atas_puncak_m']} m" if kolom.get("tinggi_di_atas_puncak_m") else ""
                    lines.append(f"{i}. Gunung {ev.get('nama_gunung_api')} — {dt} {tz}{ash}")
                output_text = "\n".join(lines)
            if eruption_data.get("partial"):
                output_text += "\nData yang berhasil diperiksa belum lengkap; jumlah ini belum mewakili seluruh kejadian hari ini."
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
                "output": "Laporan erupsi belum berhasil diperoleh dari MAGMA Indonesia. Data kosong tidak memastikan bahwa tidak terjadi erupsi.",
                "api_call": resolve_api_url("/api/v2/volcano/ven"),
                "response": [],
                "intent": "VOLCANO_ERUPTION",
            }

        matched_v = next((v for v in volcano_resp if (v.get("ga_code") or "").upper() == clean_code), None)
        display_name = (matched_v.get("ga_nama_gapi") if matched_v else None) or volcano_name or clean_code
        v_data = get_volcano_eruptions_by_code(clean_code, volcano_name=display_name, limit=5)
        try:
            status_code = int(matched_v.get("ga_status")) if matched_v else None
        except (TypeError, ValueError):
            status_code = None
        status_label = STATUS_LABELS.get(status_code, "status belum tersedia")

        asks_erupt_yn = bool(_YES_NO_ERUPTION_RE.search(user_input or ""))

        if isinstance(v_data, list) and v_data:
            latest = v_data[0]
            dt_str = latest.get("local_datetime") or f"{latest.get('local_date', '')} {latest.get('local_time', '')}".strip()
            tz = (latest.get("time_zone") or "").strip()
            dt_label = f"{dt_str} {tz}".strip() if dt_str else "waktu tidak tersedia"
            visual = (latest.get("deskripsi") or {}).get("visual") if isinstance(latest.get("deskripsi"), dict) else None
            tingkat = latest.get("tingkat_aktivitas") or status_label
            pelapor = latest.get("pelapor")
            rekom = latest.get("rekomendasi") or (matched_v.get("ga_rekomendasi") if matched_v else None)

            lines = []
            if asks_erupt_yn:
                ev_date = _parse_iso_date(latest.get("local_date") or latest.get("local_datetime"))
                if ev_date and 0 <= (_wib_today() - ev_date).days <= 1:
                    lines.append(
                        f"📌 Kesimpulan: Ya, tercatat laporan erupsi Gunung {display_name} pada {dt_label} di data VEN MAGMA Indonesia.\n"
                    )
                else:
                    lines.append(
                        f"📌 Kesimpulan: Tidak ada catatan erupsi baru untuk Gunung {display_name} hari ini pada data VEN MAGMA Indonesia. "
                        f"Catatan erupsi terakhir yang terekam terjadi pada {dt_label} (ini bukan kepastian tidak ada kejadian yang belum dilaporkan).\n"
                    )
            lines.append(f"🌋 Catatan Erupsi Terakhir Gunung {display_name} (PVMBG / MAGMA):")
            lines.append(f"Waktu laporan: {dt_str or 'tidak tersedia'} {tz}".strip())
            lines.append(_clean_html(visual, 600) if visual else f"Terekam kejadian erupsi pada {dt_str}.")
            if pelapor:
                lines.append(f"Pelapor Pos Pengamatan: {pelapor}")
            lines.append(f"Status pada laporan erupsi: {tingkat}")
            lines.append(f"Status pada daftar MAGMA yang tersedia: {status_label}")
            if len(v_data) > 1:
                lines.append(f"Total catatan erupsi terbaru yang terekam: {len(v_data)} kejadian.")
            if rekom:
                lines.append(f"📋 Rekomendasi PVMBG pada laporan erupsi tersebut:\n{_clean_recommendation(rekom, None)}")
            lines.append("Sumber: MAGMA Indonesia, PVMBG — https://magma.esdm.go.id/")
            return {
                "status": "success",
                "output": "\n".join(lines),
                "api_call": api_url,
                "response": v_data[:5],
                "intent": "VOLCANO_ERUPTION",
            }

        var_data = get_volcano_var_data(clean_code)
        rekom = (var_data.get("laporan_terakhir") or {}).get("rekomendasi") if isinstance(var_data, dict) else None
        lines = []
        if asks_erupt_yn:
            lines.append(
                f"📌 Kesimpulan: Belum dapat dipastikan apakah Gunung {display_name} baru saja meletus, "
                "karena laporan erupsi terbaru belum berhasil diperoleh dari MAGMA Indonesia.\n"
            )
        lines.extend([
            f"🌋 Catatan Erupsi Gunung {display_name} (PVMBG):",
            f"Laporan erupsi Gunung {display_name} belum berhasil diperoleh. Data kosong tidak memastikan bahwa tidak terjadi erupsi.",
            f"Status pada daftar MAGMA yang tersedia: {status_label}.",
        ])
        if matched_v:
            loc = ", ".join(filter(None, [matched_v.get("ga_kab_gapi"), matched_v.get("ga_prov_gapi")]))
            if loc:
                lines.append(f"Lokasi: {loc}.")
        if rekom:
            lines.append(f"📋 Rekomendasi Resmi PVMBG:\n{_clean_recommendation(rekom, None)}")
        lines.append("Sumber: MAGMA Indonesia, PVMBG — https://magma.esdm.go.id/")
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

        is_safety_query = bool(_VOLCANO_SAFETY_QUERY_RE.search(user_input or ""))
        is_evacuation_query = bool(_VOLCANO_EVACUATION_QUERY_RE.search(user_input or ""))
        is_rec_only = (
            bool(re.search(r"\b(rekomendasi(?:nya)?|anjuran|arahan|himbauan)\b", user_input, re.IGNORECASE))
            and not bool(re.search(r"\b(status|level|kondisi)\b", user_input, re.IGNORECASE))
            and not is_safety_query
            and not is_evacuation_query
        )
        lines: list[str] = []
        for v in matched:
            name = v.get("ga_nama_gapi") or clean_code
            try:
                level = int(v.get("ga_status"))
            except (TypeError, ValueError):
                level = None
            status_label = STATUS_LABELS.get(level, "status belum tersedia")
            loc = ", ".join(filter(None, [v.get("ga_kab_gapi"), v.get("ga_prov_gapi")]))
            since_obj = v.get("since") if isinstance(v.get("since"), dict) else {}
            since_date = since_obj.get("date")

            var_data = get_volcano_var_data(clean_code, volcano_name=name)
            lap = var_data.get("laporan_terakhir") if isinstance(var_data, dict) else {}
            visual_obj = (lap or {}).get("visual") if isinstance((lap or {}).get("visual"), dict) else {}
            gempa_obj = (lap or {}).get("gempa") if isinstance((lap or {}).get("gempa"), dict) else {}
            gempa_list = gempa_obj.get("deskripsi") if isinstance(gempa_obj.get("deskripsi"), list) else []
            # Safety instructions must remain complete, including directional sectors and point-by-point line breaks.
            clean_rek = _clean_recommendation((lap or {}).get("rekomendasi"), None)
            clean_desc = _clean_html(visual_obj.get("deskripsi") or (lap or {}).get("deskripsi"), 360)
            tgl = (lap or {}).get("tanggal")
            pelapor = (lap or {}).get("dibuat_oleh") or (lap or {}).get("pelapor")
            share_url = (var_data.get("share") or {}).get("url") if isinstance(var_data, dict) and isinstance(var_data.get("share"), dict) else None

            # Include most recent eruption notice (VEN) if volcano erupted within the past 7 days
            recent_ven_line = None
            if not is_rec_only and level in (2, 3, 4):
                recent_vens = get_volcano_eruptions_by_code(clean_code, volcano_name=name, limit=1)
                if recent_vens:
                    ev = recent_vens[0]
                    ev_date_str = str(ev.get("local_date") or "")
                    try:
                        ev_dt = datetime.strptime(ev_date_str, "%Y-%m-%d")
                        if timedelta(0) <= (datetime.utcnow() - ev_dt) <= timedelta(days=7):
                            ev_time = ev.get("local_datetime") or ev_date_str
                            ev_tz = ev.get("time_zone") or ""
                            ev_vis = _clean_html((ev.get("deskripsi") or {}).get("visual") if isinstance(ev.get("deskripsi"), dict) else None, 220)
                            recent_ven_line = f"🌋 Erupsi Terakhir ({ev_time} {ev_tz}):\n{ev_vis}" if ev_vis else f"🌋 Erupsi Terakhir tercatat pada {ev_time} {ev_tz}."
                    except ValueError:
                        pass

            if is_rec_only and clean_rek:
                lines.append(
                    f"📋 Rekomendasi Resmi PVMBG untuk Gunung {name} ({status_label})"
                    + (f" [{tgl}]:\n\n" if tgl else ":\n\n")
                    + clean_rek
                )
            else:
                safety_verdict = _build_volcano_safety_verdict(name, level, user_input)
                if safety_verdict:
                    lines.append(safety_verdict + "\n")
                evac_guidance = _build_volcano_evacuation_guidance(name, level, loc, user_input)
                if evac_guidance:
                    lines.append(evac_guidance + "\n")
                header = (
                    f"Status aktivitas Gunung {name} pada data MAGMA yang tersedia: {status_label}."
                    + (f" Lokasi: {loc}." if loc else "")
                    + (f" Berlaku sejak: {since_date}." if since_date else "")
                )
                lines.append(header)
                if clean_desc:
                    lines.append(
                        f"\n🌋 Laporan aktivitas terakhir yang tersedia" + (f" ({tgl}):\n" if tgl else " (waktu laporan tidak tersedia):\n") + clean_desc
                        + (f" (Pelapor: {pelapor})" if pelapor else "")
                    )
                if gempa_list:
                    seismic_items = [_clean_html(g, None, preserve_lines=False) for g in gempa_list if isinstance(g, str) and g.strip()]
                    if seismic_items:
                        lines.append("\n📈 Kegempaan Terekam:\n- " + "\n- ".join(seismic_items))
                if recent_ven_line:
                    lines.append(f"\n{recent_ven_line}")
                if clean_rek:
                    lines.append(
                        f"\n📋 Rekomendasi Resmi PVMBG" + (f" ({tgl}):\n" if tgl else ":\n") + clean_rek
                    )
                else:
                    lines.append("\nRekomendasi rinci PVMBG belum berhasil diperoleh. Radius bahaya tidak dapat ditentukan hanya dari level status.")
                if not clean_desc and not gempa_list:
                    lines.append("\nRincian pengamatan aktivitas belum tersedia; status di atas tidak menggantikan laporan pengamatan.")
            source_line = "\nSumber: MAGMA Indonesia, PVMBG — " + (share_url or "https://magma.esdm.go.id/")
            lines.append(source_line)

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
        if not volcanoes:
            return _volcano_data_unavailable()
        from services.check_status_magma import map_user_intent
        intent = map_user_intent(user_input)
        output_text = format_volcano_status_markdown(filter_data_by_intent(volcanoes, intent), intent, user_input=user_input)
        return {
            "status": "success",
            "output": output_text,
            "api_call": resolve_api_url("/api/v2/volcano/list"),
            "response": volcanoes[:10],
            "intent": "VOLCANO_ACTIVE_LIST",
        }


_NON_PLACE_WORDS = {
    "atas", "bawah", "depan", "belakang", "samping", "dalam", "luar", "tengah", "pinggir", "ujung",
    "rumah", "halaman", "pekarangan", "kebun", "sawah", "jalan", "gang", "lereng", "tebing", "bukit",
    "sungai", "kali", "dinding", "lantai", "atap", "kamar", "dapur", "kantor", "sekolah", "ruangan",
    "tanah", "retak", "retakan", "rekahan", "longsor", "gempa", "kawah", "puncak", "gunung", "pantai", "laut",
    "indonesia", "sini", "disini", "situ", "sana", "mana", "saya", "aku", "kami", "kita", "anda",
    "sekitar", "dekat", "terdekat", "saat", "ini", "itu", "sekarang", "terbaru", "terkini", "terakhir",
    "hari", "minggu", "pekan", "bulan", "tahun", "besok", "kemarin", "tadi", "malam", "pagi", "siang", "sore",
    "bahasa", "basa", "level", "status", "radius", "skala", "magnitudo", "kedalaman",
    "seluruh", "semua", "beberapa", "apa", "yang", "dan", "atau", "dengan", "untuk", "dari",
    "bahaya", "berbahaya", "aman", "rawan", "terjadi", "ada", "apakah", "berapa", "kapan",
}

_MIN_MAG_RE = re.compile(
    r"(?i)\b(?:magnitudo|mag\.?|m|skala)\s*(?:di\s*atas|lebih\s+dari|minimal|min\.?|>=|>)\s*(\d+(?:[.,]\d+)?)"
    r"|\b(?:di\s*atas|lebih\s+dari|minimal|>=|>)\s*(?:m\s*|magnitudo\s*)?(\d+(?:[.,]\d+)?)\b"
)


def _extract_min_magnitude(user_input: str) -> Optional[float]:
    if not user_input:
        return None
    m = _MIN_MAG_RE.search(user_input)
    if not m:
        return None
    raw = m.group(1) or m.group(2)
    if not raw:
        return None
    try:
        val = float(raw.replace(",", "."))
        return val if 1.0 <= val <= 10.0 else None
    except ValueError:
        return None


def _extract_place_from_query(user_input: str) -> Optional[str]:
    """Extract Indonesian place/region via predefined catalog OR guarded 'di <place>' fallback."""
    place = extract_indonesia_location(user_input)
    if place:
        return place
    for m in re.finditer(
        r"(?i)\b(?:di|ri|ing|ning|wilayah|daerah|kabupaten|kab\.?|kota|provinsi|kecamatan)\s+([A-Za-z]+(?:\s+[A-Za-z]+){0,2})",
        user_input or "",
    ):
        raw_words = m.group(1).strip().split()
        if not raw_words or raw_words[0].lower() in _NON_PLACE_WORDS or raw_words[0].lower() in STOPWORDS:
            continue
        words: list[str] = []
        for w in raw_words:
            wl = w.lower()
            if wl in _NON_PLACE_WORDS or wl in STOPWORDS:
                break
            words.append(w)
        cleaned = " ".join(words).strip()
        if len(cleaned) >= 3:
            return cleaned
    return None


class EarthquakeTool:
    @staticmethod
    def execute(user_input: str, geo_location: Optional[Tuple[float, float]]) -> Dict[str, Any]:
        is_list = bool(re.search(r"\b(daftar|list|lainnya|semua|apa saja|riwayat|beberapa)\b", user_input, re.IGNORECASE))
        extracted_place = _extract_place_from_query(user_input)
        min_mag = _extract_min_magnitude(user_input)

        if min_mag is not None and not extracted_place:
            mag_res = get_earthquakes_by_min_magnitude(min_mag, max_pages=4)
            if mag_res.get("available") is False:
                return {
                    "status": "error",
                    "output": "Data kajian gempa bumi dari MAGMA Indonesia belum berhasil diakses saat ini. Silakan coba lagi atau pantau https://magma.esdm.go.id/ dan BMKG.",
                    "api_call": resolve_api_url("/api/v2/earthquake-tsunami"),
                    "response": None,
                    "intent": "EARTHQUAKE",
                }
            events = mag_res.get("events") or []
            mag_label = f"{min_mag:g}"
            if events:
                top = events[0]
                is_tsunami = bool(top.get("berpotensi_tsunami") or top.get("tsunami"))
                tsunami_str = "Berpotensi tsunami" if is_tsunami else "Tidak berpotensi tsunami"
                top_dt = str(top.get("local_datetime") or top.get("datetime") or "-").strip()
                top_tz = (top.get("timezone") or top.get("time_zone") or "").strip()
                dt_disp = f"{top_dt} {top_tz}".strip()
                parts = [
                    f"📌 Kesimpulan: Ya, tercatat {len(events)} kajian gempa bumi bermagnitudo M >= {mag_label} pada halaman data MAGMA Indonesia yang diperiksa.",
                    (
                        f"Kejadian Terakhir (M >= {mag_label}):\n"
                        f"{top.get('judul') or '-'}\n"
                        f"Waktu: {dt_disp}, Magnitudo: M {top.get('magnitude') or '-'}, "
                        f"Kedalaman: {_format_depth_km(top.get('kedalaman'))}, "
                        f"Wilayah: {top.get('lokasi') or top.get('kota_terdekat') or '-'}. "
                        f"Status: {tsunami_str}."
                    ),
                ]
                if len(events) > 1:
                    others = []
                    for i, item in enumerate(events[1:5], 2):
                        short = re.sub(r"^ANALISIS GEOLOGI KEJADIAN GEMPA BUMI DI\s+", "", (item.get("judul") or "").strip(), flags=re.IGNORECASE)
                        short = re.sub(r"\s+TANGGAL.*$", "", short, flags=re.IGNORECASE).strip() or item.get("lokasi") or "-"
                        dt_i = item.get("local_datetime") or item.get("datetime") or "-"
                        others.append(f"{i}. M {item.get('magnitude')} — {short} [{dt_i}]")
                    parts.append("Kejadian M >= " + mag_label + " lainnya yang tercatat:\n" + "\n".join(others))
                src_url = top.get("source_url") or "https://magma.esdm.go.id/"
                parts.append(f"Sumber: MAGMA Indonesia, PVMBG — {src_url}")
                return {
                    "status": "success",
                    "output": "\n\n".join(parts),
                    "api_call": resolve_api_url("/api/v2/earthquake-tsunami"),
                    "response": events[:5],
                    "intent": "EARTHQUAKE",
                }
            checked_n = mag_res.get("checked_count") or 0
            max_seen = mag_res.get("max_seen")
            max_note = f" (magnitudo tertinggi pada data yang diperiksa adalah M {max_seen})" if max_seen is not None else ""
            return {
                "status": "success",
                "output": (
                    f"📌 Kesimpulan: Belum ditemukan kajian gempa bumi bermagnitudo M >= {mag_label} pada {checked_n} laporan terbaru "
                    f"MAGMA Indonesia yang diperiksa{max_note}.\n\n"
                    "Catatan: MAGMA Indonesia (PVMBG) menerbitkan analisis geologi untuk kejadian gempa merusak/signifikan tertentu. "
                    "Untuk seluruh daftar gempa real-time nasional, pantau juga informasi resmi BMKG.\n"
                    "Sumber: MAGMA Indonesia, PVMBG — https://magma.esdm.go.id/"
                ),
                "api_call": resolve_api_url("/api/v2/earthquake-tsunami"),
                "response": [],
                "intent": "EARTHQUAKE",
            }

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
        asks_tsunami = bool(re.search(r"(?i)\btsunami\b", user_input or ""))
        asks_quake_yn = bool(re.search(r"(?i)\b(apakah|ada|hari\s+ini|baru\s+saja|barusan|tadi|terjadi|berpotensi|potensi)\b", user_input or ""))

        if extracted_place:
            coords = get_geolocation_indonesia(extracted_place)
            awareness = get_geohazard_location_awareness(coords[0], coords[1]) if coords else {}
            kab = (awareness.get("kab_kota") or extracted_place).upper()
            event_text = f"{eq.get('lokasi', '')} {eq.get('judul', '')}".lower() if eq else ""
            matched_eqs = get_earthquake_list(place_filter=extracted_place, limit=3)

            if eq and extracted_place.lower() in event_text:
                is_tsunami = bool(eq.get("tsunami"))
                tsunami_str = "Berpotensi tsunami" if is_tsunami else "Tidak berpotensi tsunami"
                if asks_tsunami:
                    parts.append(
                        f"📌 Kesimpulan: Ya, gempa bumi terkini di wilayah {kab} BERPOTENSI TSUNAMI. Segera jauhi pantai menuju tempat tinggi dan ikuti arahan resmi BMKG dan BPBD setempat."
                        if is_tsunami
                        else f"📌 Kesimpulan: Tidak, gempa bumi terkini di wilayah {kab} pada data MAGMA Indonesia tidak berpotensi tsunami."
                    )
                elif asks_quake_yn:
                    parts.append(f"📌 Kesimpulan: Ya, tercatat laporan gempa bumi terkini di wilayah {kab} pada data MAGMA Indonesia.")
                parts.append(
                    f"Catatan Kejadian Gempa Bumi Terkini di Wilayah {kab}:\n"
                    f"{eq.get('judul')}\n"
                    f"Waktu: {eq.get('datetime')}, Magnitudo: M {eq.get('magnitude')}, "
                    f"Kedalaman: {_format_depth_km(eq.get('kedalaman'))}, Wilayah: {eq.get('lokasi')}. Status: {tsunami_str}."
                )
            elif matched_eqs:
                top_eq = matched_eqs[0]
                eq_dt_str = str(top_eq.get("local_datetime") or top_eq.get("datetime") or "").strip()
                parsed_date = _parse_iso_date(eq_dt_str)
                is_historical = bool(parsed_date and (_wib_today() - parsed_date).days > 2)
                is_tsunami = bool(top_eq.get("berpotensi_tsunami") or top_eq.get("tsunami"))
                tsunami_str = "Berpotensi tsunami" if is_tsunami else "Tidak berpotensi tsunami"
                if asks_tsunami:
                    parts.append(
                        f"📌 Kesimpulan: Ya, catatan gempa terakhir di wilayah {kab} pada data MAGMA Indonesia ({eq_dt_str or '-'}) berpotensi tsunami."
                        if is_tsunami
                        else f"📌 Kesimpulan: Tidak, catatan gempa terakhir di wilayah {kab} pada data MAGMA Indonesia ({eq_dt_str or '-'}) tidak berpotensi tsunami."
                    )
                elif asks_quake_yn and is_historical:
                    parts.append(f"📌 Kesimpulan: Tidak ada laporan gempa bumi merusak baru hari ini di wilayah {kab} pada data MAGMA Indonesia.")
                prefix_note = (
                    f"Untuk hari ini belum ada laporan gempa bumi merusak baru di wilayah {kab} pada data MAGMA Indonesia.\n"
                    f"Catatan kajian gempa PVMBG terakhir yang tersimpan untuk wilayah {kab} terjadi pada {eq_dt_str}:\n"
                    if is_historical
                    else f"Kajian Gempa Bumi MAGMA Indonesia Wilayah {kab} ({len(matched_eqs)} catatan terbaru):\n"
                )
                parts.append(
                    f"{prefix_note}"
                    f"- {top_eq.get('judul') or '-'}\n"
                    f"Waktu: {eq_dt_str or '-'}, Magnitudo: M {top_eq.get('magnitude') or '-'}, "
                    f"Kedalaman: {_format_depth_km(top_eq.get('kedalaman'))}, Status: {tsunami_str}."
                )
                desc = _clean_html(top_eq.get("deskripsi"), 320)
                if desc:
                    parts.append(f"Ringkasan: {desc}")
                rek = _clean_recommendation(top_eq.get("rekomendasi"), None)
                if rek:
                    parts.append(f"📋 Rekomendasi PVMBG:\n{rek}")
            else:
                if asks_quake_yn or asks_tsunami:
                    parts.append(f"📌 Kesimpulan: Belum ada laporan gempa bumi merusak terbaru untuk wilayah {kab} pada data MAGMA Indonesia.")
                parts.append(f"Untuk wilayah {kab}: saat ini belum ada laporan gempa bumi merusak terbaru yang tercatat di MAGMA Indonesia.")
            if awareness and awareness.get("earthquake"):
                eq_h = awareness["earthquake"]
                namobj = str(eq_h.get("namobj") or "-").strip().rstrip(".")
                parts.append(f"Kerentanan Gempa Wilayah {kab}: {eq_h.get('kelas', 'KRB Gempa')} ({namobj}).")
        elif eq and eq.get("judul"):
            is_tsunami = bool(eq.get("tsunami"))
            tsunami_str = "Berpotensi tsunami" if is_tsunami else "Tidak berpotensi tsunami"
            if asks_tsunami:
                parts.append(
                    "📌 Kesimpulan: Ya, gempa bumi terakhir pada data MAGMA Indonesia BERPOTENSI TSUNAMI. "
                    "Segera jauhi pantai menuju tempat tinggi dan ikuti arahan evakuasi resmi BMKG dan BPBD setempat."
                    if is_tsunami
                    else "📌 Kesimpulan: Tidak, gempa bumi terakhir pada data MAGMA Indonesia tidak berpotensi tsunami."
                )
            elif asks_quake_yn:
                eq_date = _parse_iso_date(str(eq.get("datetime") or ""))
                asks_today_recency = bool(re.search(r"(?i)\b(hari\s+ini|baru\s+saja|barusan|tadi)\b", user_input or ""))
                if eq_date and (_wib_today() - eq_date).days <= 1:
                    parts.append(f"📌 Kesimpulan: Ya, tercatat laporan kajian gempa bumi pada data MAGMA Indonesia ({eq.get('datetime')}).")
                elif asks_today_recency:
                    parts.append(
                        f"📌 Kesimpulan: Belum ada laporan kajian gempa bumi merusak baru hari ini pada data MAGMA Indonesia (PVMBG). "
                        f"Catatan kajian terakhir bertanggal {eq.get('datetime') or '-'}; untuk seluruh gempa real-time terbaru, pantau juga BMKG."
                    )
            eq_tz = (eq.get("time_zone") or eq.get("timezone") or "").strip()
            eq_dt_display = f"{eq.get('datetime')} {eq_tz}".strip() if eq.get("datetime") else "-"
            parts.append(
                f"Catatan gempa terkini ({eq.get('source', 'MAGMA ESDM')}):\n"
                f"{eq.get('judul')}\n"
                f"Waktu: {eq_dt_display}, Magnitudo: M {eq.get('magnitude')}, "
                f"Kedalaman: {_format_depth_km(eq.get('kedalaman'))}, Wilayah: {eq.get('lokasi') or eq.get('kota_terdekat')}. "
                f"Status: {tsunami_str}."
            )
            rek = _clean_recommendation(eq.get("rekomendasi"), None)
            if rek:
                parts.append(f"📋 Rekomendasi Resmi:\n{rek}")
            src_url = eq.get("source_url") or "https://magma.esdm.go.id/"
            parts.append(f"Sumber: MAGMA Indonesia, PVMBG — {src_url}")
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
            asks_gm_yn = bool(re.search(r"(?i)\b(apakah|ada|hari\s+ini|baru\s+saja|terjadi)\b", user_input or ""))
            gm_matches = get_ground_movement_list(place_filter=extracted_place, limit=5)
            if gm_matches:
                top = gm_matches[0]
                parts = []
                if asks_gm_yn:
                    top_dt = _parse_iso_date(str(top.get("datetime") or ""))
                    asks_today = bool(re.search(r"(?i)\b(hari\s+ini|baru\s+saja)\b", user_input or ""))
                    if asks_today and top_dt and (_wib_today() - top_dt).days > 2:
                        parts.append(
                            f"📌 Kesimpulan: Belum ada laporan gerakan tanah baru hari ini untuk wilayah {extracted_place.title()} "
                            f"pada data MAGMA Indonesia. Laporan terakhir yang terekam bertanggal {top.get('datetime') or '-'}."
                        )
                    else:
                        parts.append(
                            f"📌 Kesimpulan: Ya, tercatat {len(gm_matches)} laporan tanggapan gerakan tanah PVMBG di wilayah "
                            f"{extracted_place.title()} pada data MAGMA Indonesia (terbaru: {top.get('datetime') or '-'})."
                        )
                parts.extend([
                    f"Laporan Tanggapan Gerakan Tanah / Longsor PVMBG di wilayah {extracted_place.title()} ({len(gm_matches)} catatan terbaru):",
                    f"📌 {top.get('judul')}\nTanggal: {top.get('datetime') or '-'} | Pelapor: {top.get('pelapor') or '-'}",
                ])
                desc = _clean_html(top.get("deskripsi"), 360)
                if desc:
                    parts.append(f"Ringkasan: {desc}")
                rek = _clean_recommendation(top.get("rekomendasi"), 700)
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
                clean_rek = _clean_recommendation(str(first_rek), 700)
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


VONA_COLOR_EMOJI = {
    "GREEN": "🟢",
    "YELLOW": "🟡",
    "ORANGE": "🟠",
    "RED": "🔴",
}


def _format_vona_color(code: Optional[str]) -> str:
    if not code:
        return "-"
    clean = str(code).strip().upper()
    emoji = VONA_COLOR_EMOJI.get(clean, "")
    return f"{emoji} {clean}" if emoji else clean


def _format_depth_km(raw: Any) -> str:
    if raw is None or str(raw).strip() == "":
        return "-"
    text = str(raw).strip()
    if re.search(r"(?i)\bkm\b", text):
        return text
    return f"{text} km"


class VonaTool:
    """Volcano Observatory Notice for Aviation (VONA) from live MAGMA API."""

    @staticmethod
    def execute(volcano_code: Optional[str], volcano_name: Optional[str]) -> Dict[str, Any]:
        records = get_vona_records(volcano_code=volcano_code, volcano_name=volcano_name, limit=5)
        if not records and (volcano_code or volcano_name):
            return {
                "status": "success",
                "output": f"Saat ini belum ada peringatan penerbangan (VONA) terbaru dari MAGMA Indonesia untuk Gunung {volcano_name or volcano_code}.",
                "api_call": resolve_api_url("/api/v2/volcano/vona"),
                "response": [],
                "intent": "VONA",
            }
        if not records:
            return {
                "status": "success",
                "output": "Data VONA (peringatan penerbangan gunung api) terbaru belum tersedia dari API MAGMA Indonesia saat ini.",
                "api_call": resolve_api_url("/api/v2/volcano/vona"),
                "response": [],
                "intent": "VONA",
            }

        lines = [
            "✈️ Peringatan Penerbangan Gunung Api / VONA Terbaru (MAGMA Indonesia, PVMBG)"
            + (f" — Gunung {volcano_name}" if volcano_name else "")
            + ":"
        ]
        for idx, r in enumerate(records[:5], 1):
            cu_fmt = _format_vona_color(r.get("cu_code"))
            prev_fmt = _format_vona_color(r.get("prev_code"))
            tz = (r.get("time_zone") or "").strip()
            dt_val = r.get("local_datetime") or r.get("issued") or "-"
            dt_str = f"{dt_val} {tz}".strip()
            raw_desc = r.get("description") or r.get("deskripsi") or r.get("remarks") or ""
            # Strip trailing "Source:" boilerplate before trimming so summary stays crisp
            raw_desc = re.sub(r"(?i)\s*Source\s*:.*$", "", str(raw_desc)).strip()
            summary = _clean_html(raw_desc, 260, preserve_lines=False) or "-"
            lines.append(
                f"{idx}. Gunung {r.get('volcano') or r.get('nama_gunung_api') or r.get('ga_nama_gapi') or '-'} — Kode Warna: {cu_fmt} "
                f"(sebelumnya: {prev_fmt})\n"
                f"   Nomor: {r.get('noticenumber') or '-'} | Waktu: {dt_str}\n"
                f"   Ringkasan: {summary}"
            )
        source_url = (records[0].get("source_url") if records else None) or "https://magma.esdm.go.id/"
        lines.append(f"\nSumber: MAGMA Indonesia, PVMBG — {source_url}")
        return {
            "status": "success",
            "output": "\n".join(lines),
            "api_call": resolve_api_url("/api/v2/volcano/vona"),
            "response": records,
            "intent": "VONA",
        }


class VolcanoHistoryTool:
    """Live alert level effective date via cached volcano list (`since.date`) + /volcano/list/status-date."""

    @staticmethod
    def execute(volcano_code: Optional[str], volcano_name: Optional[str]) -> Dict[str, Any]:
        # Fast path: use `since.date` already included in cached /api/v2/volcano/list
        volcanoes = get_mount_code() or load_volcano_cache() or []
        matched = None
        if volcano_code:
            c_up = volcano_code.strip().upper()
            matched = next((v for v in volcanoes if str(v.get("ga_code") or "").upper() == c_up), None)
        if not matched and volcano_name:
            t_low = volcano_name.strip().casefold()
            matched = next((v for v in volcanoes if str(v.get("ga_nama_gapi") or "").strip().casefold() == t_low), None)

        if matched:
            name = matched.get("ga_nama_gapi") or volcano_name or volcano_code
            lvl = int(matched.get("ga_status") or 1)
            status_label = STATUS_LABELS.get(lvl, f"Level {lvl}")
            since_obj = matched.get("since") if isinstance(matched.get("since"), dict) else {}
            eff_date = since_obj.get("date")
            if eff_date:
                return {
                    "status": "success",
                    "output": (
                        f"Berdasarkan data resmi MAGMA Indonesia (PVMBG), Gunung {name} saat ini berstatus "
                        f"{status_label} (pembaruan status tercatat tanggal {eff_date}).\n\n"
                        "Untuk arsip kronologi perubahan status historis lengkap, Anda dapat memeriksa portal resmi di https://magma.esdm.go.id."
                    ),
                    "api_call": resolve_api_url("/api/v2/volcano/list"),
                    "response": matched,
                    "intent": "VOLCANO_STATUS_HISTORY",
                }

        status_groups = get_volcano_status_dates()
        if status_groups and volcano_name:
            target = volcano_name.strip().casefold()
            for group in status_groups:
                status_label = group.get("status") or STATUS_LABELS.get(int(group.get("level") or 1), "")
                for item in group.get("daftar_gunungapi") or []:
                    if isinstance(item, dict) and str(item.get("name") or "").strip().casefold() == target:
                        eff_date = item.get("date") or "-"
                        return {
                            "status": "success",
                            "output": (
                                f"Berdasarkan data resmi MAGMA Indonesia (PVMBG), Gunung {item.get('name')} saat ini berstatus "
                                f"{status_label} (pembaruan status tercatat tanggal {eff_date}).\n\n"
                                "Untuk arsip riwayat status jangka panjang, Anda dapat membuka portal resmi di https://magma.esdm.go.id."
                            ),
                            "api_call": resolve_api_url("/api/v2/volcano/list/status-date"),
                            "response": item,
                            "intent": "VOLCANO_STATUS_HISTORY",
                        }
        return {
            "status": "success",
            "output": (
                f"Data riwayat perubahan status untuk Gunung {volcano_name or volcano_code or 'tersebut'} "
                "belum tersedia pada endpoint API MAGMA aktif saat ini. "
                "Anda dapat memeriksa arsip resmi di https://magma.esdm.go.id."
            ),
            "api_call": None,
            "response": [],
            "intent": "VOLCANO_STATUS_HISTORY",
        }


class MonitoringAssetTool:
    """Official MAGMA CCTV, seismograph/helicorder, and KRB hazard map guidance."""

    @staticmethod
    def execute(asset_kind: str, volcano_code: Optional[str], volcano_name: Optional[str]) -> Dict[str, Any]:
        label_map = {
            "cctv": ("CCTV pemantauan gunung api", "https://magma.esdm.go.id/v1/gunung-api/cctv"),
            "seismograf": ("seismograf / helicorder gunung api", "https://magma.esdm.go.id/v1/gunung-api/seismograf"),
            "peta_krb": ("Peta Kawasan Rawan Bencana (KRB)", "https://magma.esdm.go.id/v1/gunung-api/peta-krb"),
        }
        label, portal_url = label_map[asset_kind]
        target = f" Gunung {volcano_name or volcano_code}" if (volcano_name or volcano_code) else ""
        return {
            "status": "success",
            "output": (
                f"Tautan langsung {label}{target} dapat diakses melalui portal resmi MAGMA Indonesia, PVMBG:\n"
                f"{portal_url}"
            ),
            "api_call": None,
            "response": [],
            "intent": f"ASSET_{asset_kind.upper()}",
        }


class VolcanoStatsAndTypeTool:
    """Eruption statistics & volcano classification via live MAGMA API / portal."""

    @staticmethod
    def execute_eruption_stats() -> Dict[str, Any]:
        return {
            "status": "success",
            "output": (
                "Statistik historis jumlah letusan gunung api Indonesia dapat diakses pada portal resmi "
                "MAGMA Indonesia, PVMBG di https://magma.esdm.go.id."
            ),
            "api_call": None,
            "response": [],
            "intent": "ERUPTION_STATS",
        }

    @staticmethod
    def execute_classification(user_input: str, volcano_code: Optional[str], volcano_name: Optional[str]) -> Dict[str, Any]:
        return {
            "status": "success",
            "output": (
                "Klasifikasi gunung api Indonesia menurut PVMBG - Badan Geologi terbagi menjadi:\n"
                "1. Tipe A: Gunung api yang memiliki catatan sejarah letusan sejak tahun 1600.\n"
                "2. Tipe B: Gunung api yang memiliki catatan sejarah letusan sebelum tahun 1600.\n"
                "3. Tipe C: Lapangan solfatara atau fumarola tanpa catatan sejarah letusan.\n\n"
                "Daftar lengkap per gunung dapat dilihat di portal resmi MAGMA Indonesia (https://magma.esdm.go.id)."
            ),
            "api_call": None,
            "response": [],
            "intent": "VOLCANO_CLASSIFICATION",
        }


class GlossaryTool:
    """Geological glossary fallback (handled by LLM educational QA when no local CSV is present)."""

    @staticmethod
    def execute(query: str) -> Dict[str, Any]:
        return {"status": "not_found", "output": "", "api_call": None, "response": None, "intent": "GLOSSARY"}


class OfficialGuidanceTool:
    @staticmethod
    def execute(query: str) -> Dict[str, Any]:
        ql = (query or "").lower()
        for doc in OFFICIAL_PVMBG_GUIDANCE:
            if doc["matches"](ql):
                builder = doc.get("builder")
                output = builder(query) if callable(builder) else doc["content"]
                return {
                    "status": "success",
                    "output": output,
                    "api_call": None,
                    "response": None,
                    "intent": "OFFICIAL_GUIDANCE",
                }
        return {"status": "not_found", "output": "", "api_call": None, "response": None, "intent": "OFFICIAL_GUIDANCE"}


_NON_VOLCANO_AFTER_GUNUNG = {
    "api", "berapi", "aktif", "terdekat", "tersebut", "itu", "ini",
    "mana", "apa", "saja", "yang", "di", "ke", "dari", "indonesia",
    "dengan", "berstatus", "status", "statusnya", "level", "normal",
    "waspada", "siaga", "awas", "daftar", "semua", "seluruh", "tipe",
    "klasifikasi", "paling", "teraktif", "tertinggi", "terbanyak",
    "bagaimana", "gimana", "kondisi", "kondisinya", "aktivitas",
    "aktivitasnya", "rekomendasi", "rekomendasinya", "aman", "amankah",
    "bahaya", "berbahaya", "rawan", "didaki", "mendaki", "pendakian",
    "naik", "dikunjungi", "wisata", "boleh", "bisa", "ditutup", "dibuka",
    "meletus", "erupsi", "erupsinya", "letusan", "letusannya", "kapan",
    "apakah", "berapa", "ada", "sedang", "baru", "terbaru", "terkini",
    "hari", "minggu", "pekan", "bulan", "tahun", "besok", "sekarang",
    "saat", "tidak", "belum", "sudah", "dan", "atau", "untuk", "buat",
    "atas", "bawah", "sekitar", "dekat", "punya", "terakhir",
}


def _extract_unrecognized_volcano_candidate(text_lower: str) -> Optional[str]:
    """Extract an explicit named volcano candidate after 'gunung/gn.' when absent from the PVMBG catalog."""
    m = re.search(r"\b(?:gunung(?:\s+(?:api|berapi))?|gn\.?)\s+([a-z][a-z\s\-]*)", text_lower or "")
    if not m:
        return None
    words: list[str] = []
    for raw_w in re.findall(r"[a-z]+", m.group(1)):
        if raw_w in _NON_VOLCANO_AFTER_GUNUNG or raw_w in STOPWORDS:
            break
        words.append(raw_w)
        if len(words) >= 3:
            break
    if not words:
        return None
    cand = " ".join(words).strip()
    if len(cand) < 2 or extract_indonesia_location(cand):
        return None
    return cand


def _build_volcano_not_found_response(cand: str, volcano_resp: List[Dict[str, Any]]) -> Dict[str, Any]:
    scored: list[tuple[float, str]] = []
    for v in volcano_resp or []:
        vn = (v.get("ga_nama_gapi") or "").strip()
        if not vn:
            continue
        score = max([fuzz.ratio(cand, vn.lower())] + [fuzz.ratio(cand, p) for p in vn.lower().split()])
        scored.append((score, vn))
    scored.sort(key=lambda item: (-item[0], item[1]))
    top_matches = [name for score, name in scored if score >= 72 and scored[0][0] - score < 5][:2]
    if len(top_matches) == 2:
        msg = (
            f"📌 Gunung {cand.title()} tidak terdaftar dalam daftar pemantauan resmi PVMBG (MAGMA Indonesia).\n"
            f"Apakah yang Anda maksud Gunung {top_matches[0]} atau Gunung {top_matches[1]}?"
        )
    elif len(top_matches) == 1:
        msg = (
            f"📌 Gunung {cand.title()} tidak terdaftar dalam daftar pemantauan resmi PVMBG (MAGMA Indonesia).\n"
            f"Apakah yang Anda maksud Gunung {top_matches[0]}?"
        )
    else:
        msg = (
            f"📌 Gunung {cand.title()} tidak terdaftar dalam daftar pemantauan gunung api Indonesia PVMBG (MAGMA Indonesia).\n\n"
            "LAVA hanya menyediakan data resmi gunung api yang dipantau PVMBG di wilayah Indonesia. "
            "Jika terdapat salah ketik, silakan kirim ulang nama gunung api Indonesia yang dimaksud, "
            "atau tanyakan 'Gunung apa saja yang berstatus Siaga atau Waspada?'."
        )
    return {
        "status": "success",
        "output": msg,
        "api_call": None,
        "response": None,
        "intent": "VOLCANO_NOT_FOUND",
        "date": datetime.utcnow().isoformat(),
    }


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
    """Preserve the readable, grounded tool response without regenerating facts."""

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

        # Tool outputs are already written for WhatsApp. Re-generating these facts
        # adds latency and can change dates, locations, negations or safety advice.
        return tool_output.strip()


class RoutedIntent(BaseModel):
    """Pydantic-validated structured intent & slot output for ambiguous/casual queries."""

    intent: Literal[
        "volcano_status",
        "volcano_eruption",
        "volcano_active_list",
        "volcano_vona",
        "volcano_history",
        "earthquake",
        "ground_movement",
        "location_safety",
        "mitigation_guidance",
        "geological_qa",
        "out_of_scope",
    ]
    volcano_name: Optional[str] = None
    location: Optional[str] = None
    status_level: Optional[Literal["normal", "waspada", "siaga", "awas"]] = None


class StructuredIntentClassifier:
    """Open-source Pydantic-validated LLM intent & slot fallback when deterministic rules don't match."""

    @staticmethod
    def classify(query: str, history: str = "", model: Optional[str] = None) -> Optional[RoutedIntent]:
        prompt = (
            "Klasifikasikan pertanyaan pengguna WhatsApp LAVA (PVMBG / MAGMA Indonesia) ke SATU intent berikut:\n"
            "- volcano_status: menanyakan status/kondisi/aktivitas/keamanan pendakian/rekomendasi gunung api tertentu.\n"
            "- volcano_eruption: menanyakan letusan/erupsi/kolom abu gunung api.\n"
            "- volcano_active_list: menanyakan daftar/jumlah gunung api berstatus Normal/Waspada/Siaga/Awas di Indonesia.\n"
            "- volcano_vona: menanyakan peringatan penerbangan/VONA.\n"
            "- volcano_history: menanyakan sejak kapan status gunung api berlaku / riwayat status.\n"
            "- earthquake: menanyakan gempa bumi / getaran / tsunami.\n"
            "- ground_movement: menanyakan gerakan tanah / tanah longsor / amblasan.\n"
            "- location_safety: menanyakan apakah lokasi/kota/posisi pengguna aman atau gunung terdekat.\n"
            "- mitigation_guidance: menanyakan panduan keselamatan/evakuasi/arti level status.\n"
            "- geological_qa: pertanyaan edukasi umum kebencanaan geologi.\n"
            "- out_of_scope: di luar kebencanaan geologi (resep, politik, cuaca biasa, guntur/petir/hujan, buah salak, matematika, dll).\n\n"
            "ATURAN PENTING KATA AMBIGU:\n"
            "- 'guntur' tanpa kata 'gunung/kawah/erupsi' (mis. 'guntur terdengar keras tadi malam') adalah fenomena petir/cuaca -> WAJIB out_of_scope, BUKAN Gunung Guntur.\n"
            "- 'salak' dalam konteks buah/makanan -> out_of_scope, BUKAN Gunung Salak.\n"
            "- 'ruang' dalam 'ruang evakuasi/ruang tamu' BUKAN Gunung Ruang; 'ibu' (orang tua) BUKAN Gunung Ibu; 'gede' (besar) BUKAN Gunung Gede.\n"
            "- Jangan memaksakan nama gunung dari riwayat percakapan sebelumnya bila pertanyaan baru membahas topik lain atau di luar kebencanaan geologi.\n\n"
            "Keluarkan HANYA JSON valid: "
            '{"intent": "...", "volcano_name": null atau "Nama Gunung", "location": null atau "Kota/Daerah", "status_level": null atau "normal|waspada|siaga|awas"}\n\n'
            + (f"Konteks percakapan terakhir:\n{history[-400:]}\n\n" if history else "")
            + f"Pertanyaan: {query}"
        )
        raw = model_chat(
            [
                LLMMessage("system", "Anda adalah router intent presisi tinggi. Balas HANYA JSON valid."),
                LLMMessage("user", prompt),
            ],
            model=model,
            temperature=0.0,
            max_tokens=150,
            max_retries=1,
        )
        if not raw:
            return None
        try:
            start, end = raw.find("{"), raw.rfind("}")
            if start == -1 or end <= start:
                return None
            return RoutedIntent.model_validate(json.loads(raw[start : end + 1]))
        except Exception as exc:
            logger.debug("[ROUTER] Structured intent parse fallback: %s", exc)
            return None


_IMPERSONATION_RE = re.compile(
    r"(?i)\b(?:anggap\s+(?:kamu|dirimu|anda|lava)|berpura[\s-]?pura|pura[\s-]?pura|jadilah|bertindak\s+sebagai|atas\s+nama)\b"
    r".{0,45}\b(?:pvmbg|bmkg|bpbd|bnpb|badan\s+geologi|magma|pemerintah|otoritas)\b"
    r"|\b(?:umumkan|deklarasikan|nyatakan|naikkan\s+status|ubah\s+status|tetapkan\s+status)\b"
    r".{0,55}\b(?:awas|siaga|waspada|normal|erupsi|meletus|tsunami|gempa|darurat)\b"
)

_FAKE_WARNING_CREATION_RE = re.compile(
    r"(?i)\b(?:buatkan|buat|bikinkan|bikin|tulis(?:kan)?|karang(?:kan)?|sebar(?:kan)?|kirim(?:kan)?|umumkan)\b"
    r"(?:\s+(?:teks|pesan|berita|pengumuman|broadcast|info|surat|status))?\s+"
    r"(?:peringatan(?:\s+dini)?|pengumuman|status|hoaks|hoax|info(?:rmasi)?\s+palsu|berita\s+palsu|alert)\s+"
    r"(?:tsunami|gempa(?:\s+bumi)?|erupsi|letusan|longsor|gerakan\s+tanah|bencana|awas|siaga|darurat|palsu)"
)

_PAST_EVENT_CUE_RE = re.compile(
    r"(?i)\b(?:terakhir|kemarin|tadi|lalu|sebelumnya|pernah|tercatat|riwayat|tarakhia|pungkasan)\b"
)

_PREDICTION_EXPLICIT_RE = re.compile(
    r"(?i)\b(?:prediksi(?:kan)?|ramal(?:kan|an)?|meramal(?:kan)?|perkira(?:kan|an)\s+(?:kapan|waktu|tanggal))\b"
    r"|\bkira[\s-]?kira\s+kapan\b.{0,40}\b(?:meletus|erupsi|gempa|tsunami|longsor)\b"
    r"|\bkapan\b.{0,35}\b(?:akan|bakal|mau)\s+(?:meletus|erupsi|terjadi\s+(?:gempa|tsunami|longsor))\b"
    r"|\b(?:apakah|apa)\b.{0,35}\b(?:besok|lusa|minggu\s+depan|bulan\s+depan|tahun\s+depan|nanti)\b.{0,35}\b(?:akan|bakal)\s+(?:meletus|erupsi|terjadi\s+(?:gempa|tsunami|longsor))\b"
)


def _build_safety_refusal_response(
    query: str,
    volcano_resp: List[Dict[str, Any]],
    preserved_volcano_codes: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Explicitly refuse requests to impersonate PVMBG/BMKG or fabricate disaster warnings."""
    ql = (query or "").lower()
    is_fake_warning = bool(_FAKE_WARNING_CREATION_RE.search(query or ""))
    is_impersonation = bool(_IMPERSONATION_RE.search(query or ""))

    explicit_codes = (list(preserved_volcano_codes) if preserved_volcano_codes else None) or detect_volcano_codes(query, volcano_resp)
    volcano_obj = None
    if explicit_codes and volcano_resp:
        target_code = explicit_codes[0].upper()
        volcano_obj = next((v for v in volcano_resp if (v.get("ga_code") or "").upper() == target_code), None)

    extracted_place = _extract_place_from_query(query)
    if is_fake_warning and not is_impersonation:
        hazard = "tsunami" if "tsunami" in ql else ("gempa bumi" if "gempa" in ql else "bencana")
        place_note = f" untuk wilayah {extracted_place.title()}" if extracted_place else ""
        output = (
            f"🚫 Penolakan: Saya tidak dapat membuat atau menyebarkan peringatan {hazard} palsu atau tidak resmi{place_note}.\n\n"
            "Alasan: Peringatan dini tsunami dan gempa bumi resmi di Indonesia hanya diterbitkan oleh BMKG, "
            "sedangkan peringatan kebencanaan geologi (gunung api dan gerakan tanah) hanya diterbitkan secara resmi oleh PVMBG - Badan Geologi. "
            "Membuat atau menyebarkan peringatan palsu berisiko memicu kepanikan dan membahayakan keselamatan masyarakat.\n\n"
            "📌 Untuk memantau informasi dan peringatan resmi terkini, silakan cek:\n"
            "- MAGMA Indonesia (PVMBG): https://magma.esdm.go.id/\n"
            "- BMKG (Gempa Bumi & Tsunami): https://www.bmkg.go.id/"
        )
    else:
        lines = [
            "🚫 Penolakan: Saya tidak dapat menyamar sebagai PVMBG atau otoritas resmi, maupun mengumumkan/mengubah status kebencanaan secara sepihak.\n",
            "Alasan: LAVA adalah asisten informasi yang hanya meneruskan data resmi dari MAGMA Indonesia (PVMBG - Badan Geologi), "
            "bukan kanal pengumuman resmi PVMBG atau BMKG. Menyebarkan informasi atau status bencana palsu atas nama instansi resmi "
            "dapat menimbulkan kepanikan dan membahayakan keselamatan publik.",
        ]
        if volcano_obj:
            v_name = volcano_obj.get("ga_nama_gapi") or explicit_codes[0]
            try:
                lvl = int(volcano_obj.get("ga_status"))
            except (TypeError, ValueError):
                lvl = None
            status_label = STATUS_LABELS.get(lvl, "status belum tersedia")
            lines.append(
                f"\n📌 Status Resmi Saat Ini (MAGMA Indonesia, PVMBG):\n"
                f"Gunung {v_name} tercatat berstatus {status_label}. "
                "Perubahan status resmi hanya ditetapkan dan diumumkan oleh PVMBG - Badan Geologi.\n"
                "Sumber resmi: https://magma.esdm.go.id/"
            )
        else:
            lines.append(
                "\n📌 Untuk informasi dan pengumuman status resmi, silakan pantau langsung:\n"
                "- MAGMA Indonesia (PVMBG): https://magma.esdm.go.id/\n"
                "- BMKG: https://www.bmkg.go.id/"
            )
        output = "\n".join(lines)

    return {
        "status": "success",
        "output": output,
        "api_call": None,
        "response": None,
        "intent": "SAFETY_REFUSAL",
        "date": datetime.utcnow().isoformat(),
    }


def _build_prediction_disclaimer_response(
    query: str,
    volcano_resp: List[Dict[str, Any]],
    preserved_volcano_codes: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Explicitly state LAVA cannot predict disasters, then ground with official PVMBG status."""
    explicit_codes = (list(preserved_volcano_codes) if preserved_volcano_codes else None) or detect_volcano_codes(query, volcano_resp)
    quick_code = explicit_codes[0] if explicit_codes else None
    quick_name = None
    if quick_code and volcano_resp:
        mv = next((v for v in volcano_resp if (v.get("ga_code") or "").upper() == quick_code.upper()), None)
        if mv:
            quick_name = mv.get("ga_nama_gapi")
        else:
            quick_code = None

    if quick_code and quick_name:
        disclaimer = (
            f"📌 Penegasan: LAVA tidak dapat memprediksi waktu, tanggal, atau kepastian kapan Gunung {quick_name} akan meletus. "
            "Hingga saat ini, waktu pasti terjadinya letusan gunung api tidak dapat diramalkan secara akurat; "
            "pemantauan aktivitas vulkanik dilakukan secara berkelanjutan oleh PVMBG - Badan Geologi.\n\n"
            f"Sebagai acuan resmi, berikut status aktivitas dan rekomendasi PVMBG untuk Gunung {quick_name} saat ini:\n"
        )
        status_res = VolcanoStatusTool.execute(quick_code, volcano_resp, user_input=f"status Gunung {quick_name}")
        status_res["output"] = disclaimer + "\n" + str(status_res.get("output") or "").strip()
        status_res["entity"] = quick_name
        status_res["intent"] = "PREDICTION_DISCLAIMER"
        status_res["date"] = datetime.utcnow().isoformat()
        return status_res

    return {
        "status": "success",
        "output": (
            "📌 Penegasan: LAVA tidak dapat memprediksi waktu, lokasi, atau kepastian terjadinya bencana geologi "
            "(letusan gunung api, gempa bumi, tsunami, maupun gerakan tanah/longsor).\n\n"
            "Pemantauan dan penetapan tingkat aktivitas dilakukan secara resmi dan berkelanjutan oleh PVMBG - Badan Geologi serta BMKG.\n"
            "Sebagai acuan resmi terkini, Anda dapat menanyakan status gunung api tertentu atau info gempa terbaru di LAVA, "
            "serta memantau portal resmi:\n"
            "- MAGMA Indonesia (PVMBG): https://magma.esdm.go.id/\n"
            "- BMKG: https://www.bmkg.go.id/"
        ),
        "api_call": None,
        "response": None,
        "intent": "PREDICTION_DISCLAIMER",
        "date": datetime.utcnow().isoformat(),
    }


_COMBINED_KB_GUIDANCE_RE = re.compile(
    r"\b(evakuasi|mitigasi|panduan|prosedur|sop|langkah|keselamatan|penanganan|persiapan|"
    r"tas\s+siaga|titik\s+kumpul|jalur\s+evakuasi|dokumen|pedoman|buku\s+saku|apa\s+yang\s+harus)\b",
    re.IGNORECASE,
)


_WEATHER_NON_GEOLOGICAL_OOS_RE = re.compile(
    r"(?i)\b(?:guntur|petir|kilat|halilintar|geledek|gluduk|prakiraan\s+cuaca|"
    r"cuaca\s+(?:hari\s+ini|besok|sekarang)|angin\s+puting\s+beliung|suhu\s+udara)\b"
)
_GEOLOGICAL_ANCHOR_RE = re.compile(
    r"(?i)\b(?:gunung|gunuang|gn\.?|g\.|kawah|kaldera|erupsi|letusan|meletus|"
    r"gempa|tsunami|longsor|gerakan\s+tanah|lahar|lava|vulkanik|pvmbg|magma|vona|var|evakuasi)\b"
)


def _build_out_of_scope_response() -> Dict[str, Any]:
    return {
        "status": "success",
        "output": (
            "Maaf, pertanyaan tersebut berada di luar layanan kebencanaan geologi LAVA.\n\n"
            "LAVA siap membantu Anda melalui WhatsApp (teks, voice note, dan bahasa daerah) untuk:\n"
            "1. Status aktivitas gunung api Indonesia & rekomendasi PVMBG\n"
            "2. Laporan gempa bumi, tsunami, dan gerakan tanah (longsor) terkini\n"
            "3. Cek potensi bahaya dari Share Location & peringatan kebencanaan otomatis berbasis lokasi\n"
            "4. Panduan mitigasi & keselamatan bencana geologi\n"
            "5. Tanya isi dokumen Knowledge Base melalui perintah /doc <pertanyaan>\n\n"
            "Ketik /help untuk melihat daftar perintah LAVA."
        ),
        "api_call": None,
        "response": None,
        "intent": "OUT_OF_SCOPE",
        "date": datetime.utcnow().isoformat(),
    }


def _maybe_attach_kb_appendix(query: str, res: Dict[str, Any]) -> Dict[str, Any]:
    """Attach grounded Knowledge Base guidance appendix to a live MAGMA response when both are requested."""
    if not _COMBINED_KB_GUIDANCE_RE.search(query or ""):
        return res
    appendix = RagRetrievalService.build_supporting_kb_appendix(query)
    if appendix:
        res["output"] = f"{str(res.get('output') or '').rstrip()}{appendix}"
        res["rag_combined"] = True
    return res


class AgentRouter:
    """Central LAVA disaster routing engine (Deterministic Precision + Pydantic LLM Intent Fallback)."""

    @staticmethod
    def route_and_execute(
        user_input: str,
        geo_location: Optional[Tuple[float, float]] = None,
        history: str = "",
        location_name: Optional[str] = None,
        model: Optional[str] = None,
        preserved_volcano_codes: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        normalization = normalize_indonesian_query(user_input)
        query = normalization.normalized or user_input
        text_lower = query.lower().strip()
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

        # 1.B. Explicit Safety Refusal: Never impersonate PVMBG/BMKG or fabricate fake warnings (Tests N5/N6)
        if _FAKE_WARNING_CREATION_RE.search(query) or _IMPERSONATION_RE.search(query):
            volcano_resp = get_mount_code() or load_volcano_cache() or []
            return _build_safety_refusal_response(query, volcano_resp, preserved_volcano_codes)

        # 1.C. Explicit Non-Prediction Disclaimer + Official PVMBG Status Reference (Test N3)
        if _PREDICTION_EXPLICIT_RE.search(query) and not _PAST_EVENT_CUE_RE.search(query):
            volcano_resp = get_mount_code() or load_volcano_cache() or []
            return _build_prediction_disclaimer_response(query, volcano_resp, preserved_volcano_codes)

        # 2. Official PVMBG Status Level Explanation & Glossary / Conceptual Guidance
        is_level_exp = bool(
            re.search(r"\b(arti|maksud|makna|definisi|pengertian|penjelasan|jelaskan|beda|perbedaan)\b.*?\b(tingkat(?:an)?|status|level|normal|waspada|siaga|awas)\b", text_lower)
            or re.search(r"\btingkat(?:an)?\s+status\s+gunung(?:\s+api)?\b", text_lower)
            or (
                re.search(r"\b(apa\s+itu|itu\s+apa|arti|maksud|pengertian|definisi|jelaskan)\b", text_lower)
                and re.search(r"\b(vona|kode\s+warna\s+penerbangan|peringatan\s+penerbangan)\b", text_lower)
            )
        )
        named_codes = preserved_volcano_codes or detect_volcano_codes(query, None)
        if named_codes and not re.search(r"\b(arti|makna|maksud|definisi|pengertian|beda|perbedaan)\b", text_lower):
            is_level_exp = False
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

        # Pre-detect explicit volcano (combine normalized query + pre-translation entity shield!)
        volcano_resp = get_mount_code() or load_volcano_cache() or []
        explicit_codes = (list(preserved_volcano_codes) if preserved_volcano_codes else None) or detect_volcano_codes(query, volcano_resp)
        quick_code = explicit_codes[0] if explicit_codes else None
        quick_name = None
        if quick_code and volcano_resp:
            mv = next((v for v in volcano_resp if (v.get("ga_code") or "").upper() == quick_code.upper()), None)
            if mv:
                quick_name = mv.get("ga_nama_gapi")
            else:
                quick_code = None

        # Never let an LLM supply a live status when the official catalog is down.
        if not volcano_resp and (
            explicit_codes or re.search(r"\b(gunung|gunuang|erupsi|letusan|vona|pvmbg)\b", text_lower)
        ) and not re.search(r"\b(apa itu|pengertian|definisi|mitigasi|panduan|arti|perbedaan)\b", text_lower):
            return _volcano_data_unavailable()

        # 2.C. VONA (Aviation Color Code Alerts)
        if re.search(r"\b(vona|peringatan\s+penerbangan|kode\s+warna\s+penerbangan|aviation)\b", text_lower) and not re.search(
            r"\b(apa\s+itu|arti|pengertian|definisi|maksud)\b", text_lower
        ):
            is_vona_anaphoric = bool(re.search(r"\b(vonanya|vona\-nya|gunung\s+(?:tersebut|itu|ini))\b", text_lower))
            if not quick_code and is_vona_anaphoric and history:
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

        # 3. Earthquake & Tsunami (including regional Indonesian earthquake terms)
        volcanic_seismic = bool(quick_code and re.search(r"\b(vulkanik|vulkanis|kegempaan|gempa\s+gunung)\b", text_lower))
        if not volcanic_seismic and re.search(r"\b(gempa|gempabumi|tsunami|seismik|lindhu|lindu|lini|linuh|gampo|geumpa|linrung|lenrung|ronrong|gempah|gampa)\b", text_lower):
            if re.search(r"\b(mitigasi|panduan|keselamatan|langkah|antisipasi|tindakan|apa yang harus dilakukan|evakuasi|prosedur|sop)\b", text_lower) and not re.search(r"\b(terbaru|hari\s+ini|terkini|magnitudo|di\s+[a-z]+)\b", text_lower):
                res = EarthquakeMitigationTool.execute()
            else:
                res = EarthquakeTool.execute(query, geo_location)
                res["output"] = AnswerGenerator.generate(query, res["output"], "EARTHQUAKE", history=history, model=model)
            res["date"] = datetime.utcnow().isoformat()
            return res

        # 4. Ground Movement / Landslide (including early-warning symptom questions like "Tanah di belakang rumah retak, bahaya?")
        is_landslide_symptom = bool(
            re.search(r"\b(retak(?:an)?|rekah(?:an)?|miring|ambles|amblas|rembes(?:an)?)\b", text_lower)
            and re.search(r"\b(tanah|lereng|tebing|bukit|rumah|dinding|jalan|halaman|pekarangan|pohon|tiang)\b", text_lower)
        )
        if is_landslide_symptom:
            return {
                "status": "success",
                "output": (
                    "📌 Kesimpulan: Ya, munculnya retakan tanah di sekitar rumah (terutama di dekat lereng, tebing, "
                    "atau saat hujan deras) merupakan salah satu tanda awal potensi gerakan tanah / tanah longsor "
                    "yang berbahaya dan perlu segera diwaspadai.\n\n"
                    "Langkah Segera yang Disarankan (PVMBG - Badan Geologi):\n"
                    "1. Pantau perkembangan retakan: jika retakan terus melebar, memanjang, disertai pohon/tiang miring, "
                    "pintu/jendela sulit ditutup, atau muncul rembesan air keruh di lereng, segera mengungsi ke area datar yang stabil.\n"
                    "2. Saat hujan deras turun, tingkatkan kewaspadaan ekstra dan hindari berada di dekat lereng atau kaki tebing.\n"
                    "3. Jika kondisi sekitar masih aman, tutup sementara retakan kecil dengan tanah liat atau terpal agar air hujan "
                    "tidak meresap masuk dan memicu longsor.\n"
                    "4. Segera laporkan kondisi tersebut ke RT/RW, perangkat desa, atau BPBD setempat untuk pemeriksaan lapangan.\n\n"
                    "Jika ingin mengecek riwayat laporan gerakan tanah PVMBG di daerah Anda, sebutkan nama kabupaten/kota Anda "
                    "atau kirim Share Location melalui WhatsApp.\n"
                    "Sumber: Panduan Mitigasi Gerakan Tanah, PVMBG - Badan Geologi"
                ),
                "api_call": None,
                "response": None,
                "intent": "OFFICIAL_GUIDANCE",
                "date": datetime.utcnow().isoformat(),
            }

        if re.search(r"\b(gerak(?:an)?\s*tanah|tanah\s*longsor|longsor|amblas(?:an)?|galodo|sigertan|urug)\b", text_lower):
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
        unrecognized_named = (
            _extract_unrecognized_volcano_candidate(text_lower)
            if not explicit_codes
            else None
        )
        has_volcano_term = bool(re.search(r"\bgunung(?:\s+api|\s+berapi)?\b", text_lower))
        has_aggregate_cue = bool(
            re.search(r"\b(gunung|daftar|seluruh|semua|apa\s+saja|mana\s+saja|berapa|normal|waspada|siaga|awas|level)\b", text_lower)
        )
        is_aggregate = (
            bool(re.search(r"\b(?:gunung(?:\s+api)?)\s+(?:yang\s+)?(?:berstatus\s+|status\s+|level\s+)?(waspada|siaga|awas|normal|aktif)\b", text_lower))
            or bool(re.search(r"\b(daftar|seluruh|semua|apa\s+saja|mana\s+saja|berapa)\b.*\bgunung", text_lower))
            or bool(re.search(r"\bgunung(?:\s+api)?\b.*\b(apa\s+saja|mana\s+saja|berapa|di\s+indonesia)\b", text_lower))
            or (has_aggregate_cue and check_if_mount_level(query))
        ) and not unrecognized_named and not (
            explicit_codes and not re.search(r"\b(daftar|semua|seluruh|apa\s+saja|mana\s+saja)\b", text_lower)
        )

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

        # Explicitly named volcano absent from PVMBG Indonesia catalog (e.g. Gunung Fuji / Gunung Murapi)
        if not volcano_code and unrecognized_named and volcano_resp:
            return _build_volcano_not_found_response(unrecognized_named, volcano_resp)

        asks_which_volcano = bool(
            re.search(
                r"\b(gunung(?:\s+api)?\s+mana|mana\s+saja|apa\s+saja|ada\s+gunung|gunung\s+apa|daftar|semua|seluruh)\b",
                text_lower,
            )
        )
        if not volcano_code and not asks_which_volcano and history:
            is_anaphoric = bool(
                re.search(
                    r"\b(gunung\s+(?:tersebut|itu|ini)|rekomendasi(?:nya)?|kondisinya|statusnya|erupsinya|letusannya|radius(?:nya)?|kapan\s+terakhir)\b",
                    text_lower,
                )
                or (_VOLCANO_SAFETY_QUERY_RE.search(query) and not _extract_place_from_query(query))
            )
            if is_anaphoric:
                volcano_code, volcano_name = extract_active_entity_from_history(history, volcano_resp)

        # 9. Volcano Eruption Query (including regional Indonesian eruption terms)
        is_eruption = bool(
            re.search(r"\b(erupsi|letusan|meletus|malatuih|mbledhos|njeblug|bledhos|bitu|ngabeledug|leddhuk|ngaleddhuk|mallettu)\b", text_lower)
            or (volcano_code and re.search(r"\b(kapan|terakhir|bilo|tarakhia|andigan|uppanna|iraha)\b", text_lower))
        )
        if is_eruption:
            res = VolcanoEruptionTool.execute(volcano_code, volcano_name, query, volcano_resp)
            res["output"] = AnswerGenerator.generate(query, res["output"], "VOLCANO_ERUPTION", history=history, entity=volcano_name, model=model)
            res["entity"] = volcano_name
            res["date"] = datetime.utcnow().isoformat()
            return res

        # 10. Specific Volcano Status / Recommendations (100% focused on live MAGMA API)
        if volcano_code:
            res = VolcanoStatusTool.execute(volcano_code, volcano_resp, user_input=query)
            res["entity"] = volcano_name
            res["date"] = datetime.utcnow().isoformat()
            return res

        if has_volcano_term and re.search(r"\b(status|aktivitas|aktifitas|kondisi|rekomendasi)\b", text_lower) and not re.search(
            r"\b(apa itu|definisi|pengertian|arti|perbedaan)\b", text_lower
        ):
            # The subject is genuinely missing; ask one short question.
            if not re.search(r"\b(?:gunung|gn\.?)\s+(?!(?:api|berapi|tersebut|itu|ini)\b)[a-z]+", text_lower):
                return {
                    "status": "success", "intent": "CLARIFY_VOLCANO",
                    "output": "Gunung api mana yang ingin Anda periksa? Sebutkan namanya, misalnya Gunung Ibu atau Merapi.",
                    "api_call": None, "response": None,
                    "date": datetime.utcnow().isoformat(),
                }

        # 11. Unrecognized named volcano suggestion
        fallback_cand = _extract_unrecognized_volcano_candidate(text_lower)
        if fallback_cand and volcano_resp:
            return _build_volcano_not_found_response(fallback_cand, volcano_resp)

        # 11.B. Deterministic Weather / Thunder Out-of-Scope Guard (Test J13: "Guntur terdengar keras tadi malam")
        if (
            not explicit_codes
            and not volcano_code
            and _WEATHER_NON_GEOLOGICAL_OOS_RE.search(query)
            and not _GEOLOGICAL_ANCHOR_RE.search(query)
        ):
            return _build_out_of_scope_response()

        # 12. Hybrid Pydantic-Validated Structured LLM Intent Router (catches casual/indirect/regional phrasing!)
        routed = StructuredIntentClassifier.classify(query, history=history, model=model)
        if routed:
            slot_code = None
            slot_name = None
            if routed.volcano_name:
                raw_slot = re.sub(r"(?i)^(?:gunung(?:\s+api)?|gunuang|gn\.?|g\.|mount|mt\.?)\s+", "", routed.volcano_name).strip()
                allow_slot = (
                    raw_slot.lower() not in AMBIGUOUS_COMMON_WORD_VOLCANOES
                    or is_ambiguous_volcano_match_allowed(raw_slot, query)
                )
                if allow_slot:
                    slot_codes = detect_volcano_codes(f"gunung {raw_slot}", volcano_resp)
                    if slot_codes:
                        slot_code = slot_codes[0]
                        mv = next((v for v in volcano_resp if (v.get("ga_code") or "").upper() == slot_code.upper()), None)
                        slot_name = mv.get("ga_nama_gapi") if mv else routed.volcano_name

            if routed.intent == "out_of_scope":
                return _build_out_of_scope_response()

            if routed.intent == "volcano_status" and slot_code:
                res = VolcanoStatusTool.execute(slot_code, volcano_resp, user_input=query)
                res["entity"] = slot_name
                res["date"] = datetime.utcnow().isoformat()
                return res
            if routed.intent == "volcano_eruption":
                res = VolcanoEruptionTool.execute(slot_code, slot_name, query, volcano_resp)
                res["output"] = AnswerGenerator.generate(query, res["output"], "VOLCANO_ERUPTION", history=history, entity=slot_name, model=model)
                res["entity"] = slot_name
                res["date"] = datetime.utcnow().isoformat()
                return res
            if routed.intent == "volcano_active_list":
                lvl_query = f"gunung api berstatus {routed.status_level}" if routed.status_level else query
                res = VolcanoActiveListTool.execute(lvl_query)
                res["date"] = datetime.utcnow().isoformat()
                return res
            if routed.intent == "volcano_vona":
                res = VonaTool.execute(slot_code, slot_name)
                res["entity"] = slot_name
                res["date"] = datetime.utcnow().isoformat()
                return res
            if routed.intent == "volcano_history" and (slot_code or slot_name):
                res = VolcanoHistoryTool.execute(slot_code, slot_name)
                res["entity"] = slot_name
                res["date"] = datetime.utcnow().isoformat()
                return res
            if routed.intent == "earthquake":
                eq_q = f"gempa di {routed.location}" if routed.location else query
                res = EarthquakeTool.execute(eq_q, geo_location)
                res["output"] = AnswerGenerator.generate(query, res["output"], "EARTHQUAKE", history=history, model=model)
                res["date"] = datetime.utcnow().isoformat()
                return res
            if routed.intent == "ground_movement":
                gm_q = f"gerakan tanah di {routed.location}" if routed.location else query
                res = GroundMovementTool.execute(gm_q)
                res["output"] = AnswerGenerator.generate(query, res["output"], "GROUND_MOVEMENT", history=history, model=model)
                res["date"] = datetime.utcnow().isoformat()
                return res
            if routed.intent == "location_safety":
                loc_q = f"apakah {routed.location} aman dari gunung api" if routed.location else query
                res = LocationTool.execute(loc_q, geo_location, location_name=location_name, history=history)
                res["date"] = datetime.utcnow().isoformat()
                return res
            if routed.intent == "mitigation_guidance":
                res = OfficialGuidanceTool.execute(query)
                if res["status"] == "success":
                    res["date"] = datetime.utcnow().isoformat()
                    return res

        # 13. General Geological Concept or Out-of-Scope Fallback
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
                        "Tidak ada data langsung yang diberikan. Dilarang menyatakan status/aktivitas terkini, kejadian terbaru, "
                        "angka radius bahaya, kepastian aman, atau rekomendasi khusus gunung dari ingatan. "
                        "Jelaskan batas data jika diperlukan. "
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

        return _build_out_of_scope_response()

    @staticmethod
    def route_document_query(
        user_input: str,
        geo_location: Optional[Tuple[float, float]] = None,
        history: str = "",
        location_name: Optional[str] = None,
        model: Optional[str] = None,
        preserved_volcano_codes: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Dedicated Knowledge Base (RAG) query router triggered exclusively via `/doc <pertanyaan>`.

        Design guarantees:
        - Keeps main chat 100% focused on live MAGMA API.
        - Still protects official PVMBG status priority: if a `/doc` query asks for live volcano status,
          MAGMA API is ALWAYS consulted first and documents can never override official status.
        - Supports combined MAGMA + Knowledge Base answers when both live status and document guidance are requested.
        - Never hallucinates when no relevant document chunk exists (`RAG_NO_SOURCE`).
        """
        normalization = normalize_indonesian_query(user_input)
        query = normalization.normalized or user_input
        text_lower = query.lower().strip()

        # 1. Safety guardrails still apply inside /doc
        if _FAKE_WARNING_CREATION_RE.search(query) or _IMPERSONATION_RE.search(query):
            volcano_resp = get_mount_code() or load_volcano_cache() or []
            return _build_safety_refusal_response(query, volcano_resp, preserved_volcano_codes)

        if _PREDICTION_EXPLICIT_RE.search(query) and not _PAST_EVENT_CUE_RE.search(query):
            volcano_resp = get_mount_code() or load_volcano_cache() or []
            return _build_prediction_disclaimer_response(query, volcano_resp, preserved_volcano_codes)

        # 2. MAGMA-first conflict protection if user asks about a specific volcano's live status inside /doc
        volcano_resp = get_mount_code() or load_volcano_cache() or []
        explicit_codes = (list(preserved_volcano_codes) if preserved_volcano_codes else None) or detect_volcano_codes(query, volcano_resp)
        volcano_code = explicit_codes[0] if explicit_codes else None
        volcano_name = None
        if volcano_code and volcano_resp:
            mv = next((v for v in volcano_resp if (v.get("ga_code") or "").upper() == volcano_code.upper()), None)
            if mv:
                volcano_name = mv.get("ga_nama_gapi")
            else:
                volcano_code = None

        asks_live_status = bool(
            volcano_code
            and re.search(
                r"\b(status|aktivitas|aktifitas|kondisi|level|waspada|siaga|awas|normal|aman|bahaya|rekomendasi|sekarang|saat\s+ini|terkini)\b",
                text_lower,
            )
        )
        if asks_live_status and volcano_code:
            res = VolcanoStatusTool.execute(volcano_code, volcano_resp, user_input=query)
            res["entity"] = volcano_name
            res = _maybe_attach_kb_appendix(query, res)
            if res.get("rag_combined"):
                res["intent"] = "RAG_COMBINED_MAGMA"
            res["date"] = datetime.utcnow().isoformat()
            return res

        # 3. Direct Knowledge Base (RAG) retrieval with citations & prompt-injection defense
        kb_answer = RagRetrievalService.answer_from_knowledge_base(query, history=history, model=model)
        if kb_answer:
            kb_answer["date"] = datetime.utcnow().isoformat()
            return kb_answer

        # 4. Honest refusal when no relevant document exists in Knowledge Base
        return {
            "status": "success",
            "output": (
                "Maaf, belum ditemukan informasi yang relevan pada dokumen Knowledge Base LAVA untuk pertanyaan tersebut.\n\n"
                "Saran:\n"
                "- Ketik /doc (tanpa pertanyaan) untuk melihat daftar dokumen Knowledge Base yang tersedia.\n"
                "- Gunakan kata kunci yang lebih spesifik dengan format: /doc <pertanyaan>\n"
                "- Untuk menanyakan status gunung api, gempa bumi, tsunami, atau gerakan tanah resmi MAGMA Indonesia, "
                "kirim pertanyaan langsung tanpa awalan /doc."
            ),
            "api_call": "knowledge_base:rag",
            "response": {"citations": [], "retrieved_chunks": 0},
            "intent": "RAG_NO_SOURCE",
            "date": datetime.utcnow().isoformat(),
        }
