"""Indonesian Regional Language Engine for LAVA.

Supports 13+ Indonesian regional languages (Jawa, Sunda, Bali, Minangkabau,
Madura, Bugis, Batak, Aceh, Banjar, Makassar, Betawi, Palembang, Sasak):
1. Detects explicit natural-language requests ("jelaskan pakai bahasa Jawa", "jawab dalam bahasa Sunda").
2. Detects regional vocabulary even in short 1-word regional queries ("Gunung Merapi aman teu?", "Merapi saiki piye?").
3. Translates regional queries into standard Indonesian for accurate MAGMA data routing.
4. Localizes grounded PVMBG answers & proactive alerts into natural, respectful regional language
   without altering numbers, volcano names, coordinates, or official alert levels.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Optional

from services.llm_client import LLMMessage, model_chat

logger = logging.getLogger(__name__)

SUPPORTED_LANGUAGES: dict[str, dict[str, str]] = {
    "id": {
        "name": "Bahasa Indonesia",
        "style": "Bahasa Indonesia yang jelas, ramah, tenang, dan mudah dipahami masyarakat",
        "pronoun_note": "Sapa pengguna dengan 'Anda' dan sebut asisten sebagai 'LAVA'.",
    },
    "jv": {
        "name": "Bahasa Jawa",
        "style": "Basa Jawa Krama Madya / Ngoko Alus yang sopan, hangat, dan natural seperti penutur asli Jawa",
        "pronoun_note": "PENTING: Sapa pengguna dengan 'Panjenengan' atau 'Sampeyan' (JANGAN PERNAH pakai 'kula' untuk menyebut pengguna!). Sebut asisten sebagai 'LAVA'. Contoh penutup follow-up: 'Mangga wangsuli \"nggih\" menawi kersa LAVA nglajengaken.'",
    },
    "su": {
        "name": "Bahasa Sunda",
        "style": "Basa Sunda Lemes yang sopan, ramah, dan natural seperti penutur asli Sunda",
        "pronoun_note": "Sapa pengguna dengan 'Anjeun' atau 'Sadérék' dan sebut asisten sebagai 'LAVA'. Contoh penutup: 'Mangga waler \"muhun\" upami hoyong LAVA neraskeun.'",
    },
    "ban": {
        "name": "Bahasa Bali",
        "style": "Basa Bali Alus Madia yang sopan, halus, dan mudah dipahami masyarakat Bali",
        "pronoun_note": "Sapa pengguna dengan 'Semeton' atau 'Ida Dane' dan sebut asisten sebagai 'LAVA'. Contoh penutup: 'Durusang cawis \"inggih\" yening kayun LAVA nglanturang.'",
    },
    "min": {
        "name": "Bahasa Minangkabau",
        "style": "Baso Minangkabau yang santun, hangat, dan natural seperti penutur asli Sumatera Barat",
        "pronoun_note": "Sapa pengguna dengan 'Sanak' atau 'Dunsanak' dan sebut asisten sebagai 'LAVA'. Contoh penutup: 'Silakan baleh \"iyo\" kok nio LAVA lanjuikkan.'",
    },
    "mad": {
        "name": "Bahasa Madura",
        "style": "Bhasa Madura alos/engghi-bhunten yang sopan dan mudah dipahami",
        "pronoun_note": "Sapa pengguna dengan 'Sampeyan' atau 'Panjennengan' dan sebut asisten sebagai 'LAVA'.",
    },
    "bug": {
        "name": "Bahasa Bugis",
        "style": "Basa Ugi (Bugis) yang sopan dan mudah dipahami masyarakat Sulawesi Selatan",
        "pronoun_note": "Sapa pengguna dengan 'Idi' / 'Selle' dan sebut asisten sebagai 'LAVA'.",
    },
    "bbc": {
        "name": "Bahasa Batak",
        "style": "Bahasa Batak Toba yang sopan, hangat, dan mudah dipahami",
        "pronoun_note": "Sapa pengguna dengan 'Hamu' atau 'Dongan' dan sebut asisten sebagai 'LAVA'.",
    },
    "ace": {
        "name": "Bahasa Aceh",
        "style": "Basa Aceh yang sopan, tenang, dan mudah dipahami masyarakat Aceh",
        "pronoun_note": "Sapa pengguna dengan 'Droeneuh' dan sebut asisten sebagai 'LAVA'.",
    },
    "bjn": {
        "name": "Bahasa Banjar",
        "style": "Bahasa Banjar yang sopan, ramah, dan natural",
        "pronoun_note": "Sapa pengguna dengan 'Pian' dan sebut asisten sebagai 'LAVA'.",
    },
    "mak": {
        "name": "Bahasa Makassar",
        "style": "Basa Mangkasara (Makassar) yang sopan dan jelas",
        "pronoun_note": "Sapa pengguna dengan 'Katte' / 'Daeng' dan sebut asisten sebagai 'LAVA'.",
    },
    "bew": {
        "name": "Bahasa Betawi",
        "style": "Bahasa Betawi yang ramah, santun, dan jelas",
        "pronoun_note": "Sapa pengguna dengan 'Abang/Mpok' atau 'Anda' dan sebut asisten sebagai 'LAVA'.",
    },
    "pal": {
        "name": "Bahasa Palembang",
        "style": "Bahasa Palembang (Melayu Sumsel) yang sopan dan natural",
        "pronoun_note": "Sapa pengguna dengan 'Dulur' / 'Kamu' dan sebut asisten sebagai 'LAVA'.",
    },
    "sas": {
        "name": "Bahasa Sasak",
        "style": "Basa Sasak (Lombok) halus/madia yang sopan dan jelas",
        "pronoun_note": "Sapa pengguna dengan 'Side' / 'Pelinggih' dan sebut asisten sebagai 'LAVA'.",
    },
}

LANGUAGE_ALIASES: dict[str, str] = {
    "auto": "auto",
    "otomatis": "auto",
    "id": "id",
    "indo": "id",
    "indonesia": "id",
    "bahasa indonesia": "id",
    "jv": "jv",
    "jawa": "jv",
    "jowo": "jv",
    "ngapak": "jv",
    "basa jawa": "jv",
    "bahasa jawa": "jv",
    "javanese": "jv",
    "su": "su",
    "sunda": "su",
    "basa sunda": "su",
    "bahasa sunda": "su",
    "sundanese": "su",
    "ban": "ban",
    "bali": "ban",
    "basa bali": "ban",
    "bahasa bali": "ban",
    "balinese": "ban",
    "min": "min",
    "minang": "min",
    "minangkabau": "min",
    "padang": "min",
    "mad": "mad",
    "madura": "mad",
    "bug": "bug",
    "bugis": "bug",
    "bbc": "bbc",
    "batak": "bbc",
    "batak toba": "bbc",
    "ace": "ace",
    "aceh": "ace",
    "bjn": "bjn",
    "banjar": "bjn",
    "mak": "mak",
    "makassar": "mak",
    "bew": "bew",
    "betawi": "bew",
    "pal": "pal",
    "palembang": "pal",
    "sas": "sas",
    "sasak": "sas",
    "lombok": "sas",
}

# Explicit natural-language request pattern, e.g. "jawab pakai bahasa jawa", "dalam basa sunda"
_EXPLICIT_LANG_NAMES = "|".join(
    sorted((re.escape(k) for k in LANGUAGE_ALIASES if k not in {"auto", "otomatis", "id", "indo"}), key=len, reverse=True)
)
_EXPLICIT_LANG_REQUEST_RE = re.compile(
    rf"(?i)\b(?:pakai|pake|dengan|dalam|menggunakan|ke(?:\s+dalam)?|jawab(?:\s+pakai|\s+pake|\s+dalam)?|jelaskan\s+(?:pakai|pake|dalam)|terjemahkan\s+ke)\s+"
    rf"(?:bahasa|basa|baso|bhasa)?\s*({_EXPLICIT_LANG_NAMES})\b"
)
_DIRECT_BASA_MENTION_RE = re.compile(
    rf"(?i)\b(?:bahasa|basa|baso|bhasa)\s+({_EXPLICIT_LANG_NAMES})\b"
)

# Regional vocabulary markers (even 1 strong unambiguous word triggers detection!)
_REGIONAL_MARKERS: dict[str, set[str]] = {
    "jv": {
        "piye", "kepiye", "kepriwe", "kepripun", "pripun", "kadospundi", "saiki", "sakniki", "samenika",
        "nggih", "injih", "mboten", "boten", "ora", "kula", "sampeyan", "panjenengan", "jenengan",
        "omahku", "omah", "panggonan", "panggonanku", "cedhak", "cedak", "ndelok", "pira", "piro",
        "kabare", "kabaripun", "gununge", "lindhu", "lindu", "wonten", "saged", "nyuwun", "matur",
        "nuwun", "opo", "nopo", "ingkang", "punika", "mangga", "monggo", "iso", "isoh", "dhewe",
        "endi", "ngendi", "nangdi", "sugeng", "enjang", "dalu", "sonten", "kahanan", "kahanane",
        "mbledhos", "njeblug", "aman", "pora", "apa", "piyee",
    },
    "su": {
        "kumaha", "ayeuna", "abdi", "anjeun", "urang", "teh", "mah", "atuh", "da",
        "teu", "henteu", "muhun", "sumuhun", "enya", "hatur", "nuhun", "pun", "sampurasun",
        "dieu", "didieu", "bumi", "imah", "caket", "pangcaketna", "lini", "oyag",
        "naon", "iraha", "saha", "kamana", "sabaraha", "wilujeng", "enjing", "wengi",
        "mangga", "punten", "parantos", "atos", "acan", "teuacan", "sanes", "bitu", "ngabeledug",
    },
    "ban": {
        "kenken", "punapi", "jani", "mangkin", "tiang", "ragane", "semeton", "ida", "dane",
        "sing", "ten", "inggih", "suksma", "rahajeng", "dija", "pidan", "kuda", "nyen",
        "paek", "linuh", "umah", "genah", "wenten", "nenten", "sira", "iraga", "swastyastu",
    },
    "min": {
        "baa", "bapo", "baapo", "kini", "ambo", "awak", "denai", "uda", "uni", "sanak", "dunsanak",
        "indak", "ndak", "iyo", "tarimo", "kasiah", "gunuang", "gampo", "dima", "bilo",
        "bara", "dek", "lai", "nan", "bana", "dakek", "malatuih", "galodo",
    },
    "mad": {
        "beremma", "dheremma", "sateya", "kaule", "sengko", "enggi", "sakalangkong",
        "dimma", "bila", "barampa", "semma", "bhenni", "tadek",
    },
    "bug": {
        "pekkogi", "maga", "makkokkoe", "kega", "uppanna", "siaga", "macawe", "bolaku", "tarima",
    },
    "bbc": {
        "boha", "saonari", "au", "hamu", "ndang", "olo", "mauliate", "horas", "didia",
        "andigan", "piga", "donok", "jabu", "lalo",
    },
    "ace": {
        "pakriban", "kiban", "jinoe", "lon", "droeneuh", "hana", "geunaseh", "pajan", "padum", "geumpa",
    },
    "bjn": {
        "kayapa", "wayahini", "ulun", "pian", "kada", "handak", "dimapa", "barapa", "parak",
    },
    "mak": {
        "antekamma", "kamma", "inakke", "ikatte", "tena", "kemae", "ringngapa",
    },
    "bew": {
        "gimane", "ape", "kagak", "dimane", "kenape", "nyang", "aye", "ngapa",
    },
    "pal": {
        "cakmano", "makmano", "wong", "dimano", "berapo", "dulur", "kito",
    },
    "sas": {
        "berembe", "nane", "ndeq", "embe", "tampi",
    },
}

_STRONG_MARKERS: dict[str, set[str]] = {
    "jv": {
        "piye", "kepiye", "kepriwe", "kepripun", "pripun", "kadospundi", "saiki", "sakniki", "samenika",
        "mboten", "panjenengan", "nyuwun", "lindhu", "omahku", "panggonanku", "kahanane", "kabare",
        "nggih", "injih", "ora", "opo", "nopo", "piro", "pira", "ngendi", "nangdi", "sugeng", "mbledhos", "njeblug",
    },
    "su": {
        "kumaha", "ayeuna", "henteu", "teu", "sumuhun", "muhun", "wilujeng", "sampurasun",
        "punten", "pangcaketna", "teuacan", "sabaraha", "iraha", "naon", "didieu", "caket", "parantos", "bitu",
    },
    "ban": {"kenken", "punapi", "jani", "rahajeng", "suksma", "linuh", "wenten", "nenten", "inggih", "swastyastu", "dija"},
    "min": {"baa", "baapo", "gunuang", "gampo", "tarimo", "denai", "dakek", "indak", "dima", "bilo", "malatuih"},
    "mad": {"beremma", "dheremma", "sateya", "sakalangkong", "kaule", "barampa"},
    "bug": {"pekkogi", "makkokkoe", "uppanna", "macawe"},
    "bbc": {"mauliate", "saonari", "andigan", "boha", "horas", "didia", "ndang"},
    "ace": {"pakriban", "kiban", "jinoe", "droeneuh", "geumpa"},
    "bjn": {"kayapa", "wayahini", "ulun", "pian", "kada", "dimapa"},
    "mak": {"antekamma", "inakke", "ikatte", "kemae"},
    "bew": {"gimane", "kagak", "dimane", "kenape"},
    "pal": {"cakmano", "makmano", "dimano", "berapo"},
    "sas": {"berembe", "ndeq", "nane"},
}


@dataclass
class PreparedQuery:
    original_text: str
    indonesian_query: str
    detected_language: str
    target_language: str
    was_translated: bool
    explicit_requested_language: Optional[str] = None


def parse_language_code(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    cleaned = re.sub(r"\s+", " ", raw.strip().lower())
    return LANGUAGE_ALIASES.get(cleaned)


def language_display_name(code: str) -> str:
    if code == "auto":
        return "Otomatis (deteksi bahasa pengguna)"
    return SUPPORTED_LANGUAGES.get(code, SUPPORTED_LANGUAGES["id"])["name"]


def extract_explicit_language_request(text: str) -> tuple[Optional[str], str]:
    """Detect phrases like 'jawab pakai bahasa Jawa' or 'dalam basa Sunda' and strip them from the core query."""
    if not text:
        return None, text
    match = _EXPLICIT_LANG_REQUEST_RE.search(text) or _DIRECT_BASA_MENTION_RE.search(text)
    if not match:
        return None, text
    code = parse_language_code(match.group(1))
    if not code or code == "auto":
        return None, text
    cleaned = (text[: match.start()] + " " + text[match.end() :]).strip()
    cleaned = re.sub(r"\s+([?.!,])", r"\1", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,.-")
    return code, cleaned or text


def detect_regional_language_heuristic(text: str) -> Optional[str]:
    """Fast heuristic detection of Indonesian regional languages (triggers on 1 strong word or >=2 regular markers)."""
    if not text or not text.strip():
        return None
    tokens = set(re.findall(r"[a-zA-Z']+", text.lower()))
    if not tokens:
        return None

    scores: dict[str, int] = {}
    for lang_code, markers in _REGIONAL_MARKERS.items():
        strong_hits = len(tokens & _STRONG_MARKERS.get(lang_code, set()))
        hits = len(tokens & markers)
        score = hits + (strong_hits * 3)
        if strong_hits >= 1 or score >= 2:
            scores[lang_code] = score

    if not scores:
        return None
    return max(scores, key=scores.get)


def detect_and_translate_to_indonesian(
    text: str,
    preferred_language: str = "auto",
    model: Optional[str] = None,
) -> PreparedQuery:
    """Detect regional language (explicit request or dialect) and translate query to Indonesian for MAGMA routing."""
    clean_text = (text or "").strip()
    if not clean_text:
        target = preferred_language if preferred_language in SUPPORTED_LANGUAGES else "id"
        return PreparedQuery(clean_text, clean_text, "id", target, False)

    # 1. Check explicit natural-language request ("pakai bahasa Jawa", "dalam bahasa Sunda")
    explicit_lang, stripped_query = extract_explicit_language_request(clean_text)
    if explicit_lang:
        # User explicitly asked for a specific regional language in their sentence
        query_for_routing = stripped_query
        heuristic_lang = detect_regional_language_heuristic(query_for_routing)
        if not heuristic_lang:
            return PreparedQuery(
                original_text=clean_text,
                indonesian_query=query_for_routing,
                detected_language=explicit_lang,
                target_language=explicit_lang,
                was_translated=False,
                explicit_requested_language=explicit_lang,
            )
    else:
        query_for_routing = clean_text
        heuristic_lang = detect_regional_language_heuristic(query_for_routing)

    # 2. Fast path: pure Indonesian and no regional preference set
    if heuristic_lang is None and preferred_language in ("auto", "id"):
        return PreparedQuery(
            original_text=clean_text,
            indonesian_query=query_for_routing,
            detected_language="id",
            target_language="id",
            was_translated=False,
        )

    detected_lang = heuristic_lang or (preferred_language if preferred_language in SUPPORTED_LANGUAGES else "id")
    target_lang = explicit_lang or (preferred_language if preferred_language in SUPPORTED_LANGUAGES else detected_lang)

    # If user typed Indonesian while having a regional /bahasa preference active, skip input translation
    if heuristic_lang is None and target_lang != "id":
        return PreparedQuery(
            original_text=clean_text,
            indonesian_query=query_for_routing,
            detected_language="id",
            target_language=target_lang,
            was_translated=False,
            explicit_requested_language=explicit_lang,
        )

    # 3. Translate regional query -> standard Indonesian for exact MAGMA tool execution
    supported_codes = ", ".join(f"{k} ({v['name']})" for k, v in SUPPORTED_LANGUAGES.items())
    prompt = (
        "Anda adalah penerjemah bahasa daerah Indonesia ke Bahasa Indonesia standar untuk sistem pemantauan kebencanaan geologi PVMBG (MAGMA).\n"
        f"Kode bahasa valid: {supported_codes}.\n"
        "Tugas:\n"
        "1. Deteksi kode bahasa input yang paling tepat.\n"
        "2. Terjemahkan kalimat input ke Bahasa Indonesia standar yang jelas dan singkat untuk pencarian data bencana.\n"
        "3. JANGAN mengubah nama gunung api, nama kota/kabupaten/provinsi, singkatan resmi (VAR, VEN, VONA, KRB, CCTV), atau koordinat.\n"
        "4. Balas HANYA JSON valid: {\"detected_lang\": \"...\", \"indonesian_text\": \"...\"}\n\n"
        f"Input: {query_for_routing}"
    )

    raw = model_chat(
        [
            LLMMessage(role="system", content="Keluarkan JSON valid saja tanpa penjelasan."),
            LLMMessage(role="user", content=prompt),
        ],
        model=model,
        temperature=0.0,
        max_tokens=220,
        max_retries=1,
    )

    translated = query_for_routing
    if raw:
        try:
            start, end = raw.find("{"), raw.rfind("}")
            if start != -1 and end > start:
                parsed = json.loads(raw[start : end + 1])
                llm_lang = str(parsed.get("detected_lang") or "").strip().lower()
                llm_text = str(parsed.get("indonesian_text") or "").strip()
                if llm_lang in SUPPORTED_LANGUAGES and (llm_lang != "id" or not heuristic_lang):
                    detected_lang = llm_lang
                if llm_text:
                    translated = llm_text
        except Exception as exc:
            logger.debug("[REGIONAL_LANG] Translation JSON parse fallback: %s", exc)

    if explicit_lang:
        target_lang = explicit_lang
    elif preferred_language == "auto":
        target_lang = detected_lang

    return PreparedQuery(
        original_text=clean_text,
        indonesian_query=translated,
        detected_language=detected_lang,
        target_language=target_lang,
        was_translated=(translated.casefold() != query_for_routing.casefold()),
        explicit_requested_language=explicit_lang,
    )


def localize_response(
    indonesian_text: str,
    target_language: str,
    context_kind: str = "reply",
    model: Optional[str] = None,
) -> str:
    """Translate/adapt a grounded Indonesian PVMBG response or alert into fluent regional language."""
    if not indonesian_text or not indonesian_text.strip():
        return indonesian_text
    if not target_language or target_language in ("id", "auto") or target_language not in SUPPORTED_LANGUAGES:
        return indonesian_text

    lang_info = SUPPORTED_LANGUAGES[target_language]
    urgency_note = (
        "Ini adalah PESAN PERINGATAN DINI BENCANA. Pastikan nadanya jelas, tegas, tenang, dan instruksi keselamatan sangat mudah dipahami."
        if context_kind == "alert"
        else "Ini adalah jawaban asisten WhatsApp LAVA PVMBG. Buat bahasanya hangat, sopan, alami seperti penutur asli, dan mudah dipahami masyarakat."
    )

    prompt = (
        f"Terjemahkan pesan informasi kebencanaan berikut ke dalam {lang_info['name']} ({lang_info['style']}).\n"
        f"{urgency_note}\n"
        f"{lang_info['pronoun_note']}\n\n"
        "ATURAN WAJIB:\n"
        "1. Pertahankan 100% akurasi fakta: angka, jarak km, tinggi kolom abu, magnitudo, tanggal/jam, koordinat, URL peta/CCTV/KRB, dan nama gunung/daerah.\n"
        "2. Pertahankan istilah resmi PVMBG (Level I Normal, Level II Waspada, Level III Siaga, Level IV Awas, PVMBG, MAGMA, BPBD, VONA, KRB) serta perintah slash WhatsApp (/voice, /lokasi, /bahasa, /henti-peringatan, /hapus-lokasi) apa adanya.\n"
        "3. Jangan gunakan format markdown bintang (* atau **).\n"
        "4. Jangan tambahkan fakta baru atau catatan pembuka/penutup meta. Langsung keluarkan hasil terjemahannya saja.\n\n"
        f"TEKS ASLI (Bahasa Indonesia):\n{indonesian_text}"
    )

    translated = model_chat(
        [
            LLMMessage(role="system", content=f"Anda adalah penerjemah ahli LAVA PVMBG yang fasih {lang_info['name']}."),
            LLMMessage(role="user", content=prompt),
        ],
        model=model,
        temperature=0.2,
        max_tokens=1600,
        max_retries=1,
    )

    if translated and len(translated.strip()) >= 15:
        return translated.strip()

    logger.warning("[REGIONAL_LANG] Localization to %s unavailable, returning Indonesian text.", target_language)
    return indonesian_text
