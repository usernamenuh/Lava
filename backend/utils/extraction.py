"""Lightweight volcano entity extraction & status intent detection (no heavy ML deps)."""

from __future__ import annotations

import re
from typing import Optional

from rapidfuzz import fuzz

STOPWORDS = {
    "apa", "saja", "yang", "tidak", "aman", "didaki", "status", "aktivitas",
    "info", "hari", "ini", "terakhir", "kapan", "berapa", "dimana", "mengapa",
    "tampilkan", "laporan", "global", "terkini", "kondisi", "keadaan",
}

VOLCANO_COMMON_ALIASES = {
    "lewotolo": "LEW",
    "ili lewotolok": "LEW",
    "lewotolok": "LEW",
    "krakatau": "KRA",
    "anak krakatau": "KRA",
    "marapi": "MAR",
    "merapi": "MER",
    "lewotobi laki-laki": "LBI",
    "lewotobi laki laki": "LBI",
    "lewotobi lakilaki": "LBI",
    "lewotobi perempuan": "LBP",
    "tangkuban perahu": "TPR",
    "tangkuban parahu": "TPR",
    "tangkuban": "TPR",
    "tandikat": "TAN",
    "dieng": "DIE",
    "ijen": "IJN",
    "raung": "RAU",
    "kelud": "KEL",
    "bromo": "BRO",
    "semeru": "SMR",
    "sinabung": "SIN",
    "kerinci": "KER",
    "soputan": "SOP",
    "lokon": "LOK",
    "karangetang": "KAR",
    "ruang": "RUA",
    "ibu": "IBU",
    "gamalama": "GAM",
    "dukono": "DUK",
    "awu": "AWU",
    "gamkonora": "GMR",
    "slamet": "SLA",
    "agung": "AGU",
    "rinjani": "RIN",
    "gede": "GED",
    "salak": "SAL",
    "papandayan": "PAP",
    "galunggung": "GAL",
    "guntur": "GUN",
    "ciremai": "CER",
}

ERUPTION_KEYWORDS = (
    "erupsi", "letusan", "meletus", "ven", "kolom abu", "awan panas", "eruption",
)

MOUNT_LEVEL_QUERIES = [
    "status gunung api saat ini",
    "daftar gunung api aktif di indonesia",
    "gunung apa saja yang berstatus waspada siaga awas",
    "gunung mana yang aman didaki",
    "gunung yang ditutup untuk pendakian",
    "berapa gunung yang statusnya siaga",
    "berapa gunung yang statusnya waspada",
    "berapa gunung yang statusnya awas",
    "gunung berapi status normal",
    "kondisi gunung api indonesia",
]


def _normalize_text(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"(.)\1{2,}", r"\1", text)
    return text.strip()


def check_if_mount_level(user_input: str, threshold: int = 72) -> bool:
    if not user_input:
        return False
    text = _normalize_text(user_input)
    if any(kw in text for kw in ERUPTION_KEYWORDS):
        return False
    status_keywords = (
        "status", "tingkat", "level", "normal", "waspada", "siaga", "awas",
        "aman", "pendakian", "ditutup", "kondisi",
    )
    if not any(k in text for k in status_keywords):
        return False
    max_score = max(fuzz.token_set_ratio(text, q) for q in MOUNT_LEVEL_QUERIES)
    return max_score >= threshold


def detect_volcano_codes(text: str, volcano_list: list[dict] | None) -> Optional[list[str]]:
    if not text:
        return None
    text_low = text.lower()
    text_norm = re.sub(r"\b(gunung|gn|g|mount|mt)\.?\b", "", text_low)
    text_norm = re.sub(r"[^\w\s]", " ", text_norm)
    text_norm = re.sub(r"\s+", " ", text_norm).strip()
    tokens = [t for t in re.findall(r"\b[a-z]+\b", text_norm) if t not in STOPWORDS]

    generic_words = {
        "api", "berapi", "gunungapi", "gunung", "aktif", "keaktifan", "daftar",
        "list", "semua", "apa", "saja", "mana", "indonesia", "nasional", "daerah",
        "provinsi", "wilayah", "terkini", "terbaru", "bencana",
    }

    # 1. Exact phrase match against live volcano list first (respects live code e.g. KAR vs KRG)
    def _v_name(v: dict) -> str:
        return str(v.get("ga_nama_gapi") or v.get("name") or "").lower()

    def _v_code(v: dict) -> str:
        return str(v.get("ga_code") or v.get("code") or "")

    detected = []
    if volcano_list:
        for v in volcano_list:
            clean_name = re.sub(r"\b(gunung|gn|g|mount|mt)\.?\b", "", _v_name(v)).strip()
            if clean_name and clean_name not in generic_words and re.search(rf"\b{re.escape(clean_name)}\b", text_norm):
                detected.append(v)
        if detected:
            return [_v_code(v) for v in detected if _v_code(v)]

    # 2. Known aliases fallback (exact word boundary)
    for alias, code in sorted(VOLCANO_COMMON_ALIASES.items(), key=lambda x: len(x[0]), reverse=True):
        if re.search(rf"\b{re.escape(alias)}\b", text_norm):
            return [code]

    if not volcano_list:
        return None

    # 3. Token intersection match
    filtered_tokens = [t for t in tokens if t not in generic_words and len(t) > 2]
    if filtered_tokens:
        for v in volcano_list:
            name_tokens = set(_v_name(v).split()) - {"gunung", "g.", "gn.", "api", "berapi", "gunungapi"}
            if set(filtered_tokens) & name_tokens:
                detected.append(v)
    if detected:
        return [_v_code(v) for v in detected if _v_code(v)]

    # 4. Token fuzzy match (disambiguating Merapi vs Marapi)
    best_match = None
    best_score = 0
    for token in filtered_tokens:
        if len(token) < 3:
            continue
        for v in volcano_list:
            clean_name = re.sub(r"\b(gunung|gn|g|mount|mt)\.?\b", "", _v_name(v)).strip()
            for part in clean_name.split():
                if len(part) < 3 or part in generic_words:
                    continue
                if {token, part} == {"merapi", "marapi"}:
                    continue
                score = 90 if part.startswith(token) else fuzz.ratio(token, part)
                if score > best_score:
                    best_score = score
                    best_match = v

    if best_match and best_score >= 78:
        code = _v_code(best_match)
        return [code] if code else None

    return None


def detect_volcano_name(text: str, volcano_list: list[dict] | None = None) -> Optional[str]:
    if not text:
        return None
    codes = detect_volcano_codes(text, volcano_list)
    return codes[0] if codes else None
