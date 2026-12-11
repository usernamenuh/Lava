"""Province-scoped, ranked, and exact-named volcano lookup helpers for LAVA WhatsApp."""

from __future__ import annotations

import asyncio
import re

from services.magma_client import get_mount_code

STATUS_NAMES = {1: "Normal", 2: "Waspada", 3: "Siaga", 4: "Awas"}
ROMAN_LEVELS = {1: "I", 2: "II", 3: "III", 4: "IV"}


def _level_label(level: int | None) -> str:
    if level in STATUS_NAMES:
        return f"Level {ROMAN_LEVELS[level]} ({STATUS_NAMES[level]})"
    return "Belum diketahui"


def _provinces(item: dict) -> list[str]:
    location = str(item.get("ga_prov_gapi") or "")
    return [part.strip() for part in re.split(r",\s*|\s+dan\s+", location, flags=re.I) if part.strip()]


def requested_province(question: str, volcanoes: list[dict]) -> str | None:
    if not re.search(r"(?i)\b(?:gunung(?:\s+api)?|vulkan|volcano)\b", question):
        return None
    provinces = {
        province
        for item in volcanoes
        if isinstance(item, dict)
        for province in _provinces(item)
    }
    for province in sorted(provinces - {""}, key=len, reverse=True):
        if re.search(rf"(?i)(?<!\w){re.escape(province)}(?!\w)", question):
            return province
    return None


def regional_volcano_answer(question: str, volcanoes: list[dict]) -> tuple[str, list[dict]] | None:
    province = requested_province(question, volcanoes)
    if not province:
        return None
    names = [str(item.get("ga_nama_gapi") or "").strip() for item in volcanoes]
    if any(name and re.search(rf"(?i)(?<!\w){re.escape(name)}(?!\w)", question) for name in names):
        return None
    matches = [
        item for item in volcanoes
        if province.casefold() in {part.casefold() for part in _provinces(item)}
    ]
    if not matches:
        return None

    lower = question.casefold()
    level = next(
        (code for word, code in (("awas", 4), ("siaga", 3), ("waspada", 2), ("normal", 1)) if re.search(rf"\b{word}\b", lower)),
        None,
    )
    elevated = level is None and bool(re.search(r"\baktif\b|di atas normal|meningkat", lower))
    selected = (
        [item for item in matches if item.get("ga_status") == level]
        if level
        else ([item for item in matches if item.get("ga_status") in (2, 3, 4)] if elevated else matches)
    )
    selected.sort(key=lambda item: (-int(item.get("ga_status") or 0), str(item.get("ga_nama_gapi") or "")))
    criterion = f"berstatus {STATUS_NAMES[level]}" if level else (
        "berstatus di atas Normal" if elevated else "yang terpantau"
    )
    if not selected:
        answer = (
            f"Menurut daftar resmi PVMBG, tidak ada gunung api di {province} {criterion}. "
            f"Terdapat {len(matches)} gunung api terpantau di provinsi ini."
        )
        examples = sorted(matches, key=lambda item: str(item.get("ga_nama_gapi") or ""))[:3]
        answer += "\nContoh gunung yang terpantau:\n" + "\n".join(
            f"{idx}. {item.get('ga_nama_gapi')} — {_level_label(item.get('ga_status'))}"
            for idx, item in enumerate(examples, 1)
        )
    else:
        lines = [f"Gunung api di {province} {criterion} menurut data PVMBG ({len(selected)} gunung):"]
        for idx, item in enumerate(selected, 1):
            lines.append(f"{idx}. {item.get('ga_nama_gapi')} — {_level_label(item.get('ga_status'))}")
        answer = "\n".join(lines)
    return answer, selected or matches


async def answer_regional_volcano_query(question: str) -> tuple[str, list[dict]] | None:
    volcanoes = await asyncio.to_thread(get_mount_code)
    return regional_volcano_answer(question, volcanoes or [])


def ranked_volcano_answer(question: str, volcanoes: list[dict]) -> tuple[str, list[dict]] | None:
    if not re.search(r"(?i)\bgunung(?:\s+api)?\b", question) or not re.search(
        r"(?i)\btop\s*\d+\b|paling\s+aktif|teraktif", question
    ):
        return None
    requested = re.search(r"(?i)\btop\s*(\d+)\b", question)
    count = min(max(int(requested.group(1)), 1), 10) if requested else 3
    eligible = [
        item for item in volcanoes
        if isinstance(item, dict) and item.get("ga_nama_gapi") and item.get("ga_status") in (2, 3, 4)
    ]
    eligible.sort(key=lambda item: (-item["ga_status"], item["ga_nama_gapi"].casefold()))
    chosen = eligible[:count]
    if not chosen:
        return (
            "Daftar PVMBG saat ini belum menunjukkan gunung api berstatus di atas Normal. "
            "Status aktivitas tidak sama dengan jumlah kejadian erupsi.",
            [],
        )
    lines = [
        "Daftar status PVMBG yang digunakan LAVA tidak memuat peringkat 'paling aktif'. "
        f"Berikut {len(chosen)} gunung dengan tingkat kewaspadaan tertinggi saat ini:"
    ]
    for idx, item in enumerate(chosen, 1):
        prov = str(item.get("ga_prov_gapi") or "").strip()
        prov_suffix = f" ({prov})" if prov and prov.lower() != "none" else ""
        lines.append(f"{idx}. {item['ga_nama_gapi']} — {_level_label(item.get('ga_status'))}{prov_suffix}")
    lines.append("\nCatatan: Tingkat status kewaspadaan tidak sama dengan jumlah kejadian erupsi.")
    lines.append("Sumber: MAGMA Indonesia, PVMBG — https://magma.esdm.go.id/")
    return "\n".join(lines), chosen


async def answer_ranked_volcano_query(question: str) -> tuple[str, list[dict]] | None:
    if not re.search(r"(?i)\btop\s*\d+\b|paling\s+aktif|teraktif", question):
        return None
    volcanoes = await asyncio.to_thread(get_mount_code)
    if not volcanoes:
        return None
    return ranked_volcano_answer(question, volcanoes or [])


def named_volcano_answer(question: str, volcanoes: list[dict]) -> tuple[str, list[dict]] | None:
    match = re.fullmatch(
        r"(?i)(?:gunung|gn\.?)\s+([\w\s-]+?)(?:\s+(?:sekarang|saat\s+ini))?[?.!]*",
        question.strip(),
    )
    if not match:
        return None
    requested = " ".join(match.group(1).casefold().split())
    volcano = next(
        (
            item for item in volcanoes
            if isinstance(item, dict) and str(item.get("ga_nama_gapi") or "").casefold() == requested
        ),
        None,
    )
    if not volcano or volcano.get("ga_status") not in STATUS_NAMES:
        return None
    name = volcano["ga_nama_gapi"]
    level = volcano["ga_status"]
    location = ", ".join(filter(None, [volcano.get("ga_kab_gapi"), volcano.get("ga_prov_gapi")]))
    answer = f"Status Gunung {name} menurut data PVMBG: Level {level} ({STATUS_NAMES[level]})."
    if location:
        answer += f" Lokasi: {location}."
    return answer, [volcano]


async def answer_named_volcano_query(question: str) -> tuple[str, list[dict]] | None:
    if not re.match(r"(?i)^\s*(?:gunung|gn\.?)\s+", question):
        return None
    volcanoes = await asyncio.to_thread(get_mount_code)
    return named_volcano_answer(question, volcanoes or [])
