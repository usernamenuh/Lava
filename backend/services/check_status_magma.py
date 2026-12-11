"""Volcano status grouping & formatting helpers backed by MAGMA API."""

from __future__ import annotations

import re

from rapidfuzz import fuzz

from services.magma_client import get_mount_code

INTENT_KEYWORDS = {
    "ACTIVE_ELEVATED": [
        "gunung api aktif", "daftar gunung api aktif", "gunung aktif", "daftar gunung aktif",
        "gunung yang aktif", "gunung yang sedang aktif", "status aktif",
    ],
    "UNSAFE_ALL": [
        "tidak aman", "tidak bisa didaki", "tidak dapat didaki", "tidak boleh didaki",
        "ditutup", "dilarang", "bahaya", "rawan", "evakuasi",
    ],
    "LEVEL_1": ["aman", "normal", "dibuka", "bisa didaki", "dapat didaki", "level 1", "level i"],
    "LEVEL_2": ["waspada", "level 2", "level ii"],
    "LEVEL_3": ["siaga", "level 3", "level iii"],
    "LEVEL_4": ["awas", "level 4", "level iv"],
    "GENERAL": [
        "bagaimana kondisi gunungapi", "bagaimana kondisi gunung api",
        "bagaimana kondisi gunung berapi", "kondisi gunung api saat ini",
        "status gunung api indonesia", "daftar gunung api indonesia",
        "daftar gunung berapi", "update gunung api", "laporan gunung api",
        "situasi gunung api", "ringkasan gunung api", "status gunung api nasional",
    ],
}

STATUS_MAP = {
    1: "Level I (Normal)",
    2: "Level II (Waspada)",
    3: "Level III (Siaga)",
    4: "Level IV (Awas)",
}

INTENT_LEVEL_LABELS = {
    "LEVEL_1": "Level I (Normal)",
    "LEVEL_2": "Level II (Waspada)",
    "LEVEL_3": "Level III (Siaga)",
    "LEVEL_4": "Level IV (Awas)",
}

STATUS_EMOJI = {1: "🟢", 2: "🟡", 3: "🟠", 4: "🔴"}


def map_user_intent(user_input: str) -> str:
    q = (user_input or "").lower().strip()
    mentioned = [lvl for lvl in ("waspada", "siaga", "awas", "normal") if lvl in q]
    if len(mentioned) == 1 and not any(x in q for x in ("di atas normal", "semua", "seluruh")):
        return {"normal": "LEVEL_1", "waspada": "LEVEL_2", "siaga": "LEVEL_3", "awas": "LEVEL_4"}[mentioned[0]]

    elevated_indicators = (
        "waspada, siaga, atau awas", "waspada, siaga", "waspada atau siaga",
        "siaga atau awas", "di atas normal", "status di atas normal",
        "status aktivitas gunung api saat ini", "kondisi gunung api saat ini",
        "aktivitas gunung api saat ini", "status gunung api saat ini",
    )
    if any(ind in q for ind in elevated_indicators) or len(mentioned) >= 2:
        return "ACTIVE_ELEVATED"

    for intent in ("ACTIVE_ELEVATED", "UNSAFE_ALL", "LEVEL_4", "LEVEL_3", "LEVEL_2", "LEVEL_1"):
        if any(kw in q for kw in INTENT_KEYWORDS[intent]):
            return intent

    for intent, keywords in INTENT_KEYWORDS.items():
        if any(fuzz.ratio(q, kw) >= 80 for kw in keywords):
            return intent

    return "GENERAL"


def process_api_response(api_response):
    if not isinstance(api_response, list):
        return None
    groups = {
        1: {"name": "Normal", "mountains": []},
        2: {"name": "Waspada", "mountains": []},
        3: {"name": "Siaga", "mountains": []},
        4: {"name": "Awas", "mountains": []},
    }
    for mount in api_response:
        status = mount.get("ga_status")
        if status in groups:
            groups[status]["mountains"].append({
                "name": mount.get("ga_nama_gapi"),
                "province": mount.get("ga_prov_gapi"),
                "regency": mount.get("ga_kab_gapi"),
                "elevation": mount.get("ga_elev_gapi"),
                "code": mount.get("ga_code"),
                "status": status,
            })
    return groups


def filter_data_by_intent(api_response, intent: str):
    grouped = process_api_response(api_response)
    if not grouped:
        return []
    if intent == "LEVEL_1":
        return grouped[1]["mountains"]
    if intent == "LEVEL_2":
        return grouped[2]["mountains"]
    if intent == "LEVEL_3":
        return grouped[3]["mountains"]
    if intent == "LEVEL_4":
        return grouped[4]["mountains"]
    if intent in ("UNSAFE_ALL", "ACTIVE_ELEVATED"):
        return grouped[4]["mountains"] + grouped[3]["mountains"] + grouped[2]["mountains"]
    return grouped


def format_volcano_status_markdown(filtered_data, intent: str | None = None, user_input: str = "") -> str:
    if not filtered_data:
        return "Tidak ditemukan gunung berapi dengan kriteria yang Anda cari."

    if isinstance(filtered_data, dict):
        flat_list = []
        for obj in filtered_data.values():
            flat_list.extend(obj.get("mountains", []))
        filtered_data = flat_list

    if not isinstance(filtered_data, list):
        return "Format data tidak valid."

    grouped: dict[int, list[dict]] = {}
    for v in filtered_data:
        status = v.get("status")
        if status is not None:
            grouped.setdefault(status, []).append(v)

    total_count = sum(len(items) for items in grouped.values())
    c4 = len(grouped.get(4, []))
    c3 = len(grouped.get(3, []))
    c2 = len(grouped.get(2, []))
    c1 = len(grouped.get(1, []))

    asks_climbing_safety = bool(
        re.search(r"(?i)\b(aman(?:kah)?|didaki|mendaki|pendakian|daki|naik|dibuka|bisa\s+didaki|dapat\s+didaki)\b", user_input or "")
    )
    verdict_prefix = ""
    if intent == "LEVEL_1" and asks_climbing_safety:
        verdict_prefix = (
            "📌 Kesimpulan: LAVA tidak dapat memastikan gunung mana yang aman didaki hanya dari status vulkanik, "
            "karena status Level I (Normal) bukan izin pendakian maupun jaminan bebas bahaya kawah atau cuaca. "
            "Sebagai referensi awal dari data MAGMA PVMBG, berikut daftar gunung api berstatus Level I (Normal) saat ini — "
            "tetap periksa rekomendasi khusus PVMBG dan izin pengelola jalur/BPBD setempat.\n\n"
        )
    elif intent == "UNSAFE_ALL":
        verdict_prefix = (
            "📌 Kesimpulan: Berikut gunung api berstatus di atas Normal (Level II–IV) dengan potensi bahaya vulkanik meningkat "
            "sehingga area kawah dan zona bahayanya harus dijauhi sesuai rekomendasi resmi PVMBG.\n\n"
        )

    if intent in ("ACTIVE_ELEVATED", "UNSAFE_ALL"):
        intro = (
            f"{verdict_prefix}"
            "Berikut daftar gunung api di Indonesia yang saat ini berstatus aktif di atas Normal "
            "berdasarkan data resmi PVMBG - Badan Geologi:\n\n"
            f"📊 Ringkasan: 🔴 Awas (Level IV): {c4} | 🟠 Siaga (Level III): {c3} | 🟡 Waspada (Level II): {c2} "
            f"(Total: {total_count} gunung berstatus ditingkatkan)."
        )
    elif intent in INTENT_LEVEL_LABELS:
        lvl_label = INTENT_LEVEL_LABELS[intent]
        intro = (
            f"{verdict_prefix}"
            f"Berikut daftar gunung api di Indonesia dengan status {lvl_label} "
            "berdasarkan data resmi PVMBG - Badan Geologi:\n\n"
            f"📊 Total: {total_count} gunung api terpantau."
        )
    else:
        intro = (
            "Berikut status aktivitas seluruh gunung api di Indonesia saat ini "
            "berdasarkan data resmi PVMBG - Badan Geologi:\n\n"
            f"📊 Ringkasan: 🔴 Awas: {c4} | 🟠 Siaga: {c3} | 🟡 Waspada: {c2} | 🟢 Normal: {c1} "
            f"(Total: {total_count} gunung api terpantau)."
        )

    lines = [intro]
    for status in sorted(grouped.keys(), reverse=True):
        title = STATUS_MAP.get(status, f"Level {status}")
        emoji = STATUS_EMOJI.get(status, "🌋")
        volcanoes = sorted(grouped[status], key=lambda x: x.get("name") or "")
        lines.append(f"\n{emoji} Status {title} ({len(volcanoes)} Gunung)")
        for idx, v in enumerate(volcanoes, 1):
            name = (v.get("name") or "Unknown").strip()
            loc_parts = [
                str(part).strip()
                for part in (v.get("province"), v.get("regency"))
                if part is not None and str(part).strip() and str(part).strip().lower() != "none"
            ]
            loc_suffix = f" - {', '.join(loc_parts)}" if loc_parts else ""
            lines.append(f"{idx}. {name}{loc_suffix}")

    lines.append("\nLevel aktivitas bukan izin pendakian. Periksa rekomendasi khusus PVMBG dan informasi pengelola jalur.")
    lines.append("Sumber: MAGMA Indonesia, PVMBG — https://magma.esdm.go.id/")
    return "\n".join(lines).strip()


def return_status(user_input: str) -> str:
    api_data = get_mount_code()
    intent = map_user_intent(user_input)
    filtered = filter_data_by_intent(api_data, intent)
    if not filtered:
        return "Tidak ditemukan gunung berapi dengan kriteria yang Anda cari."
    return format_volcano_status_markdown(filtered, intent=intent, user_input=user_input)
