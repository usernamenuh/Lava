"""Accurate volcano entity extraction, entity-shielding, and status intent detection.

Synced with official MAGMA Indonesia API v2 active volcano catalog (69 volcanoes)
using deterministic exact matching, context guards for common-word volcano names
(Ibu, Iya, Gede, Ruang, Batur, Agung, Salak, Guntur, Ambang), and RapidFuzz typo tolerance.
"""

from __future__ import annotations

import re
from typing import Optional

from rapidfuzz import fuzz

STOPWORDS = {
    "apa", "saja", "yang", "tidak", "aman", "didaki", "status", "aktivitas", "aktifitas",
    "info", "hari", "ini", "terakhir", "kapan", "berapa", "dimana", "mengapa", "bagaimana",
    "tampilkan", "laporan", "global", "terkini", "kondisi", "keadaan", "sekarang", "saat",
    "terbaru", "kumaha", "ayeuna", "piye", "saiki", "kenken", "jani", "baa", "kini", "kabar",
    "kabare", "kahanane", "gimana", "gmna", "gmn", "tolong", "cek", "jelaskan", "lihat",
}

# Verified against live GET https://vsi.esdm.go.id/data/api/v2/volcano/list (69 volcanoes)
VOLCANO_COMMON_ALIASES: dict[str, str] = {
    "agung": "AGU",
    "ambang": "AMB",
    "anak krakatau": "KRA",
    "krakatau": "KRA",
    "anak ranakah": "RAN",
    "ranakah": "RAN",
    "arjuno welirang": "WEL",
    "arjuno-welirang": "WEL",
    "arjuno": "WEL",
    "welirang": "WEL",
    "awu": "AWU",
    "banda api": "BAN",
    "batur": "BAT",
    "batutara": "TAR",
    "batu tara": "TAR",
    "bromo": "BRO",
    "bur ni telong": "TEL",
    "burni telong": "TEL",
    "ciremai": "CER",
    "ceremai": "CER",
    "colo": "COL",
    "dempo": "DEM",
    "dieng": "DIE",
    "dukono": "DUK",
    "ebulobo": "EBU",
    "egon": "EGO",
    "galunggung": "GAL",
    "gamalama": "GML",
    "gamkonora": "GMK",
    "gede": "GED",
    "gede pangrango": "GED",
    "guntur": "GUN",
    "hobal": "HOB",
    "ibu": "IBU",
    "ijen": "IJE",
    "kawah ijen": "IJE",
    "ile werung": "WER",
    "ili werung": "WER",
    "ili boleng": "BOL",
    "ile boleng": "BOL",
    "ili lewotolok": "LEW",
    "ile lewotolok": "LEW",
    "lewotolok": "LEW",
    "lewotolo": "LEW",
    "inielika": "LIK",
    "inierie": "RIE",
    "inerie": "RIE",
    "iya": "IYA",
    "kaba": "KAB",
    "karangetang": "KAR",
    "kelimutu": "KLM",
    "kelud": "KLD",
    "kelut": "KLD",
    "kerinci": "KER",
    "kie besi": "KIE",
    "makian": "KIE",
    "lamongan": "LAM",
    "lereboleng": "LER",
    "lewotobi laki-laki": "LWK",
    "lewotobi laki laki": "LWK",
    "lewotobi lakilaki": "LWK",
    "lewotobi": "LWK",
    "lewotobi perempuan": "LWP",
    "lokon": "LOK",
    "mahawu": "MAH",
    "marapi": "MAR",
    "merapi": "MER",
    "papandayan": "PAP",
    "peut sague": "PEU",
    "peuet sague": "PEU",
    "raung": "RAU",
    "rinjani": "RIN",
    "rokatenda": "ROK",
    "paluweh": "ROK",
    "ruang": "RUA",
    "salak": "SAL",
    "sangeangapi": "SAN",
    "sangeang api": "SAN",
    "semeru": "SMR",
    "seulawah agam": "SEU",
    "seulawah": "SEU",
    "sinabung": "SIN",
    "sirung": "SIR",
    "slamet": "SLA",
    "soputan": "SOP",
    "sorikmarapi": "SOR",
    "sorik marapi": "SOR",
    "sumbing": "SBG",
    "sundoro": "SUN",
    "sindoro": "SUN",
    "talang": "TAL",
    "tambora": "TAM",
    "tandikat": "TAN",
    "tangkoko": "TGK",
    "tangkuban parahu": "TPR",
    "tangkuban perahu": "TPR",
    "tangkuban": "TPR",
    "wurlali": "WUR",
}

# Volcano names that are also common Indonesian or regional words and require volcano context
AMBIGUOUS_COMMON_WORD_VOLCANOES = {
    "ibu",     # Indonesia: mother
    "iya",     # Indonesia: yes
    "gede",    # Indonesia/Sunda/Jawa: big ("gempa gede")
    "ruang",   # Indonesia: room/space
    "batur",   # Sunda: friend/other person ("batur abdi")
    "kaba",    # Minangkabau: news/how are you ("baa kaba")
    "agung",   # Indonesia: great
    "salak",   # Indonesia: snakefruit
    "guntur",  # Indonesia: thunder
    "ambang",  # Indonesia: threshold
    "colo",    # short/ambiguous
}

_VOLCANO_CONTEXT_RE = re.compile(
    r"(?i)\b(?:gunung|gunuang|gunungapi|gn\.?|g\.|mount|mt\.?|kawah|erupsi|letusan|meletus|"
    r"vona|var|ven|pvmbg|vulkan|vulkanik|puncak|status|aktivitas|aktifitas|siaga|waspada|awas|rekomendasi)\b"
)
_NON_VOLCANO_GEDE_RE = re.compile(
    r"(?i)\b(?:gempa|gampo|lindhu|lini|linuh|tsunami|ombak|gelombang|longsor|banjir|getaran|hujan)\s+(?:yang\s+)?gede\b"
)
_NON_VOLCANO_IBU_RE = re.compile(
    r"(?i)\b(?:ibu\s+(?:saya|aku|kami|kota|bapak|rumah|hamil|tiri|kandung)|orang\s+tua|bapak\s+ibu)\b"
)
_NON_VOLCANO_KABA_RE = re.compile(
    r"(?i)\b(?:baa|baapo|bapo|apo|apa|bagaimana|gimana)\s+kaba\b"
)
_NON_VOLCANO_GUNTUR_RE = re.compile(
    r"(?i)\b(?:petir|kilat|halilintar|geledek|gluduk|hujan|mendung|badai|cuaca|langit|"
    r"terdengar|menggelegar|menyambar|suara\s+guntur|bunyi\s+guntur|gemuruh\s+guntur|"
    r"guntur\s+(?:terdengar|menggelegar|keras|kencang|menyambar|tadi|semalam))\b"
)
_NON_VOLCANO_RUANG_RE = re.compile(
    r"(?i)\bruang\s+(?:evakuasi|pengungsian|aman|tunggu|tamu|kelas|rapat|publik|"
    r"terbuka|kerja|lingkup|isolasi|darurat|baca|makan|tidur|keluarga|gedung|belajar)\b"
)
_NON_VOLCANO_SALAK_RE = re.compile(
    r"(?i)\b(?:buah\s+salak|makan\s+salak|beli\s+salak|jual\s+salak|harga\s+salak|"
    r"kebun\s+salak|pohon\s+salak|keripik\s+salak|manisan\s+salak|salak\s+pondoh)\b"
)
_STRICT_VOLCANO_CONTEXT_RE = re.compile(
    r"(?i)\b(?:gunung|gunuang|gunungapi|gn\.?|g\.|mount|mt\.?|kawah|erupsi|letusan|meletus|"
    r"vona|var|ven|pvmbg|vulkan|vulkanik|puncak|siaga|waspada|awas|pendakian|mendaki|didaki)\b"
)

ERUPTION_KEYWORDS = (
    "erupsi", "letusan", "meletus", "ven", "kolom abu", "awan panas", "eruption",
    "malatuih", "mbledhos", "njeblug", "bledhos", "bitu", "ngabeledug",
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

_GENERIC_WORDS = {
    "api", "berapi", "gunungapi", "gunung", "gunuang", "aktif", "keaktifan", "daftar",
    "list", "semua", "apa", "saja", "mana", "indonesia", "nasional", "daerah",
    "provinsi", "wilayah", "terkini", "terbaru", "bencana", "gempa", "longsor", "tsunami",
}


def _normalize_text(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"(.)\1{2,}", r"\1", text)
    return text.strip()


def _ambiguous_match_allowed(name_low: str, original_low: str) -> bool:
    """Guard common-word volcano names so casual sentences don't false-trigger."""
    if name_low not in AMBIGUOUS_COMMON_WORD_VOLCANOES:
        return True
    # Explicitly preceded by gunung/gn/g./gunuang -> always allow!
    if re.search(rf"(?i)\b(?:gunung(?:\s+api)?|gunuang|gn\.?|g\.|mount|mt\.?)\s+{re.escape(name_low)}\b", original_low):
        return True
    if name_low == "gede" and _NON_VOLCANO_GEDE_RE.search(original_low):
        return False
    if name_low == "ibu" and _NON_VOLCANO_IBU_RE.search(original_low):
        return False
    if name_low == "kaba":
        if _NON_VOLCANO_KABA_RE.search(original_low):
            return False
        # Require explicit volcano prefix for Gunung Kaba so Minang "kaba" never false-triggers
        return False
    if name_low == "guntur":
        if _NON_VOLCANO_GUNTUR_RE.search(original_low):
            return False
        return bool(_STRICT_VOLCANO_CONTEXT_RE.search(original_low))
    if name_low == "ruang":
        if _NON_VOLCANO_RUANG_RE.search(original_low):
            return False
        return bool(_STRICT_VOLCANO_CONTEXT_RE.search(original_low))
    if name_low == "salak":
        if _NON_VOLCANO_SALAK_RE.search(original_low):
            return False
    # For "iya", ONLY allow if explicitly paired with gunung/gn/g./mount (never bare "iya"!)
    if name_low == "iya":
        return False
    # For "batur", require explicit volcano keyword (never casual Sundanese "batur")
    if name_low == "batur":
        return bool(re.search(r"(?i)\b(?:gunung|gn\.?|g\.|kawah|kaldera|erupsi|vona|var)\b", original_low))
    # For other ambiguous names (ibu, gede, agung, salak, ambang),
    # allow if there is volcano/activity context in the sentence.
    return bool(_VOLCANO_CONTEXT_RE.search(original_low))


def is_ambiguous_volcano_match_allowed(volcano_name: str, query: str) -> bool:
    """Public context guard for LLM/slot-extracted ambiguous volcano names."""
    bare = _bare_volcano_name(volcano_name or "").lower().strip()
    if not bare:
        return False
    return _ambiguous_match_allowed(bare, (query or "").lower())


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


def _v_name(v: dict) -> str:
    return str(v.get("ga_nama_gapi") or v.get("name") or "").strip()


def _v_code(v: dict) -> str:
    return str(v.get("ga_code") or v.get("code") or "").strip().upper()


def _bare_volcano_name(name: str) -> str:
    return re.sub(r"(?i)^(?:gunung(?:\s+api)?|gunuang|gn\.?|g\.|mount|mt\.?)\s+", "", name).strip()


def _exact_volcano_mentions(text: str, volcano_list: list[dict] | None) -> list[tuple[int, int, str, str]]:
    """Resolve longest, non-overlapping mentions, including aliases in the same query."""
    names = {code: _bare_volcano_name(_v_name(v)) for v in volcano_list or [] if (code := _v_code(v))}
    candidates = [(name, code) for code, name in names.items() if name]
    candidates.extend(VOLCANO_COMMON_ALIASES.items())
    matches: list[tuple[int, int, str, str]] = []
    for phrase, code in candidates:
        if phrase.lower() in _GENERIC_WORDS:
            continue
        pattern = re.compile(
            rf"(?i)(?<!\w)(?:(?:gunung(?:\s+api)?|gunuang|gn\.?|g\.|mount|mt\.?)\s+)?{re.escape(phrase)}(?!\w)"
        )
        for match in pattern.finditer(text):
            # Test the actual explicit mention first, so another occurrence of "ibu saya"
            # cannot hide "Gunung Ibu" elsewhere in the same question.
            explicit = bool(re.match(r"(?i)(?:gunung|gunuang|gn\b|g\.|mount|mt\b)", match.group()))
            if not explicit:
                nearby = text[max(0, match.start() - 25):match.end() + 25]
                if phrase.lower() == "ibu" and _NON_VOLCANO_IBU_RE.search(text[match.start():match.end() + 25]):
                    continue
                if phrase.lower() == "gede" and _NON_VOLCANO_GEDE_RE.search(nearby):
                    continue
                if phrase.lower() == "kaba" and _NON_VOLCANO_KABA_RE.search(nearby):
                    continue
                if phrase.lower() == "guntur" and _NON_VOLCANO_GUNTUR_RE.search(nearby):
                    continue
                if phrase.lower() == "ruang" and _NON_VOLCANO_RUANG_RE.search(nearby):
                    continue
                if phrase.lower() == "salak" and _NON_VOLCANO_SALAK_RE.search(nearby):
                    continue
            context = match.group() if explicit else text
            if not _ambiguous_match_allowed(phrase.lower(), context.lower()):
                continue
            matches.append((match.start(), match.end(), code, names.get(code) or phrase.title()))
    selected: list[tuple[int, int, str, str]] = []
    for match in sorted(matches, key=lambda item: (-(item[1] - item[0]), item[0])):
        if not any(match[0] < other[1] and other[0] < match[1] for other in selected):
            selected.append(match)
    return sorted(selected)


def _collapse_repeated_letters(text: str, *, keep_double: bool = False) -> str:
    """Collapse expressive/typo elongated letters (e.g. 'gunungg meraapiii' -> 'gunung merapi')."""
    if keep_double:
        return re.sub(r"([A-Za-z])\1{2,}", r"\1", text)
    return re.sub(r"([A-Za-z])\1+", r"\1", text)


def detect_volcano_codes(text: str, volcano_list: list[dict] | None) -> Optional[list[str]]:
    if not text:
        return None
    text_low = text.lower()
    text_norm = re.sub(r"\b(gunung|gunuang|gn|g|mount|mt)\.?\b", "", text_low)
    text_norm = re.sub(r"[^\w\s-]", " ", text_norm)
    text_norm = re.sub(r"\s+", " ", text_norm).strip()
    tokens = [t for t in re.findall(r"\b[a-z]+\b", text_norm) if t not in STOPWORDS]

    # Match the catalog and aliases together. A long name must consume its span:
    # "Lewotobi Perempuan" must not also match the alias "Lewotobi" (Laki-laki).
    detected_codes = list(dict.fromkeys(match[2] for match in _exact_volcano_mentions(text, volcano_list)))
    if detected_codes:
        return detected_codes

    # Elongated-letter typo recovery (e.g. "gunungg meraapiii", "semeruuuu", "galunggunggg")
    if re.search(r"([A-Za-z])\1", text):
        for keep_double in (True, False):
            collapsed = _collapse_repeated_letters(text, keep_double=keep_double)
            if collapsed != text:
                collapsed_codes = list(
                    dict.fromkeys(match[2] for match in _exact_volcano_mentions(collapsed, volcano_list))
                )
                if collapsed_codes:
                    return collapsed_codes

    if not volcano_list:
        return None

    # 3. Token intersection match (skipping short/ambiguous tokens without guard)
    filtered_tokens = [t for t in tokens if t not in _GENERIC_WORDS and len(t) >= 3]
    if filtered_tokens:
        for v in volcano_list:
            name_low = _v_name(v).lower()
            name_tokens = {
                tok for tok in re.findall(r"[a-z]+", name_low)
                if tok not in {"gunung", "api", "berapi", "gunungapi", "anak", "ili", "ile", "laki", "perempuan"}
            }
            overlap = set(filtered_tokens) & name_tokens
            if overlap and all(_ambiguous_match_allowed(tok, text_low) for tok in overlap):
                code = _v_code(v)
                if code and code not in detected_codes:
                    detected_codes.append(code)
    if detected_codes:
        return detected_codes

    # 4. Typo-tolerant RapidFuzz match (multi-word + single-token, disambiguating Merapi/Marapi)
    scores: dict[str, float] = {}
    for token in filtered_tokens:
        if len(token) < 4:
            continue
        for v in volcano_list:
            clean_name = re.sub(r"\b(gunung|gn|g|mount|mt)\.?\b", "", _v_name(v).lower()).strip()
            for part in re.findall(r"[a-z]+", clean_name):
                if len(part) < 4 or part in _GENERIC_WORDS or part in AMBIGUOUS_COMMON_WORD_VOLCANOES:
                    continue
                if {token, part} == {"merapi", "marapi"}:
                    continue
                if abs(len(token) - len(part)) > 2:
                    continue
                score = fuzz.ratio(token, part)
                code = _v_code(v)
                if code:
                    scores[code] = max(scores.get(code, 0.0), score)

    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    if ranked and ranked[0][1] >= 82:
        # A near tie (e.g. Merapi / Marapi) needs clarification, not a guessed volcano.
        if len(ranked) == 1 or ranked[0][1] - ranked[1][1] >= 5:
            return [ranked[0][0]]

    return None


def detect_volcano_name(text: str, volcano_list: list[dict] | None = None) -> Optional[str]:
    if not text:
        return None
    codes = detect_volcano_codes(text, volcano_list)
    return codes[0] if codes else None


# ---------------------------------------------------------------------------
# Entity Shield for Regional-Language Translation
# ---------------------------------------------------------------------------

def shield_volcano_entities(
    text: str,
    volcano_list: list[dict] | None = None,
) -> tuple[str, dict[str, str], list[str]]:
    """Lock detected volcano mentions with placeholders before LLM translation.

    Prevents LLM translators from corrupting volcano names that double as common
    words (e.g. 'gunung ibu' -> 'gunung api', 'gunung gede' -> 'gunung besar').

    Returns:
        (shielded_text, placeholder_map, detected_codes)
    """
    if not text:
        return text, {}, []

    codes = detect_volcano_codes(text, volcano_list) or []
    if not codes:
        return text, {}, []

    parts: list[str] = []
    placeholders: dict[str, str] = {}
    end = 0
    for start, stop, _, canonical in _exact_volcano_mentions(text, volcano_list):
        token = f"VOLCANO_ENTITY_{len(placeholders)}"
        placeholders[token] = f"Gunung {canonical}"
        parts.extend((text[end:start], token))
        end = stop
    parts.append(text[end:])
    return "".join(parts), placeholders, codes


def restore_volcano_entities(text: str, placeholders: dict[str, str]) -> str:
    """Restore shielded volcano placeholders back to canonical Indonesian volcano names."""
    if not text or not placeholders:
        return text
    restored = text
    for token, canonical in placeholders.items():
        restored = re.sub(rf"\b{re.escape(token)}\b", lambda _: canonical, restored, flags=re.IGNORECASE)
    # Clean accidental "Gunung Gunung Ibu" duplication if translator added "Gunung" before placeholder
    restored = re.sub(r"(?i)\bGunung\s+Gunung\s+", "Gunung ", restored)
    return restored
