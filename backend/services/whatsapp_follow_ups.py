"""State-aware, urgency-first, grounded follow-up menu generator for LAVA WhatsApp channel.

Design principles:
- 100% deterministic and instant (zero LLM latency or hallucinated tools).
- Every suggested option maps to a verified MAGMA API tool or LAVA slash command.
- Urgency-First ordering: Siaga/Awas volcanoes and landslide hazards lead with safety/mitigation.
- Facet Tracking: answered facets (current turn + prior conversation turns) are never re-suggested.
- Compact 1–3 numbered menu (`1`, `2`, `3`) with full backwards compatibility for replying `ya`/`nggih`/`muhun`.
- Zero DB schema migration: serialized as JSON array inside `WhatsAppSession.pending_follow_up` (`Text`).
"""

from __future__ import annotations

import json
import re
from difflib import SequenceMatcher
from typing import Optional

from services.magma_client import load_volcano_cache
from utils.extraction import VOLCANO_COMMON_ALIASES
from utils.follow_ups import AFFIRM_RE, GRATITUDE_RE

_SELECT_OPTION_RE = re.compile(
    r"^\s*(?:(?:nomor|no\.?|pilih|opsi|pilihan|angka)\s*)?([1-9])\s*[.)!?]*\s*$",
    re.IGNORECASE,
)

_OUTAGE_OR_EMPTY_RE = re.compile(
    r"(?i)tidak ditemukan|tidak terdaftar|periksa kembali ejaan|belum tersedia|"
    r"belum berhasil|belum dapat|tidak ada data|terjadi kesalahan"
)

# Official Indonesian provinces (longest first) for reliable extraction from MAGMA `Lokasi:` headers.
_INDONESIAN_PROVINCES: tuple[str, ...] = tuple(
    sorted(
        {
            "Daerah Istimewa Yogyakarta",
            "DI Yogyakarta",
            "DKI Jakarta",
            "Nusa Tenggara Timur",
            "Nusa Tenggara Barat",
            "Sumatera Utara",
            "Sumatera Barat",
            "Sumatera Selatan",
            "Kepulauan Bangka Belitung",
            "Kepulauan Riau",
            "Jawa Barat",
            "Jawa Tengah",
            "Jawa Timur",
            "Kalimantan Barat",
            "Kalimantan Tengah",
            "Kalimantan Selatan",
            "Kalimantan Timur",
            "Kalimantan Utara",
            "Sulawesi Utara",
            "Sulawesi Tengah",
            "Sulawesi Selatan",
            "Sulawesi Tenggara",
            "Sulawesi Barat",
            "Maluku Utara",
            "Papua Barat Daya",
            "Papua Barat",
            "Papua Tengah",
            "Papua Pegunungan",
            "Papua Selatan",
            "Aceh",
            "Riau",
            "Jambi",
            "Bengkulu",
            "Lampung",
            "Banten",
            "Bali",
            "Gorontalo",
            "Maluku",
            "Papua",
        },
        key=len,
        reverse=True,
    )
)


def _normalized(value: str) -> str:
    return " ".join(re.findall(r"[\w]+", (value or "").casefold()))


_DISTINCT_INTENT_GROUPS: tuple[set[str], ...] = (
    {"vona", "penerbangan", "aviation"},
    {"erupsi", "letusan", "meletus"},
    {"mitigasi", "evakuasi", "keselamatan"},
    {"rekomendasi", "imbauan", "radius"},
    {"status", "aktivitas", "kondisi"},
    {"gempa", "gempabumi", "tsunami"},
    {"longsor", "gerakan"},
    {"arti", "definisi", "perbedaan", "beda"},
)


def _intent_tags(norm_text: str) -> set[int]:
    words = set(norm_text.split())
    return {idx for idx, group in enumerate(_DISTINCT_INTENT_GROUPS) if words & group}


def _repeats(query: str, previous: list[str]) -> bool:
    current = _normalized(query)
    if not current:
        return True
    cur_tags = _intent_tags(current)
    for item in previous:
        old = _normalized(item)
        if not old:
            continue
        if current == old:
            return True
        old_tags = _intent_tags(old)
        # Never treat two queries with disjoint intent keywords (e.g. "status Gunung Merapi" vs
        # "vona Gunung Merapi") as duplicates solely because they share a long volcano name.
        if cur_tags and old_tags and not (cur_tags & old_tags):
            continue
        if SequenceMatcher(None, current, old).ratio() >= 0.78:
            return True
        c_words, o_words = set(current.split()), set(old.split())
        if len(c_words & o_words) >= 4 and len(c_words & o_words) / min(len(c_words), len(o_words)) >= 0.8:
            return True
    return False


def serialize_pending_follow_ups(options: list[dict[str, str]]) -> str | None:
    """Serialize multi-option follow-ups into compact JSON for `WhatsAppSession.pending_follow_up`."""
    cleaned: list[dict[str, str]] = []
    for idx, opt in enumerate(options or []):
        query = str(opt.get("query") or "").strip()
        if not query:
            continue
        label = str(opt.get("label") or query).strip()
        opt_id = str(opt.get("id") or f"opt_{idx + 1}").strip()
        cleaned.append({"id": opt_id, "label": label, "query": query})
    if not cleaned:
        return None
    return json.dumps(cleaned, ensure_ascii=False)


def parse_pending_follow_ups(raw: str | None) -> list[dict[str, str]]:
    """Parse stored `pending_follow_up` (supports both new JSON arrays and legacy plain strings)."""
    text = (raw or "").strip()
    if not text:
        return []
    if text.startswith("["):
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list):
                options: list[dict[str, str]] = []
                for idx, item in enumerate(parsed):
                    if isinstance(item, dict) and str(item.get("query") or "").strip():
                        query = str(item["query"]).strip()
                        options.append({
                            "id": str(item.get("id") or f"opt_{idx + 1}").strip(),
                            "label": str(item.get("label") or query).strip(),
                            "query": query,
                        })
                    elif isinstance(item, str) and item.strip():
                        options.append({"id": f"opt_{idx + 1}", "label": item.strip(), "query": item.strip()})
                return options
        except (ValueError, TypeError):
            pass
    # Legacy single-string format (e.g. from whatsapp_location.py or older sessions)
    return [{"id": "legacy", "label": text, "query": text}]


def match_follow_up_selection(
    message: str,
    options: list[dict[str, str]],
) -> Optional[dict[str, str]]:
    """Match a user's reply (`1`/`2`/`3`, `nomor 2`, `pilih 1`, or `ya`/`nggih`/`muhun`) to an option."""
    if not options or not message or not message.strip():
        return None
    clean = message.strip()
    num_match = _SELECT_OPTION_RE.fullmatch(clean)
    if num_match:
        idx = int(num_match.group(1)) - 1
        if 0 <= idx < len(options):
            return options[idx]
        return None
    # Polite closing phrases like "Iya terima kasih", "ya makasih", "nggih matur nuwun"
    # express gratitude rather than confirming follow-up option 1.
    if GRATITUDE_RE.search(clean):
        return None
    if AFFIRM_RE.fullmatch(clean):
        return options[0]
    return None


def _cached_volcano_index() -> tuple[dict[str, str], dict[str, str]]:
    """Return `(norm_name -> clean_name, norm_name -> first_province)` from the MAGMA volcano cache."""
    names_by_norm: dict[str, str] = {}
    provs_by_norm: dict[str, str] = {}
    for volcano in load_volcano_cache() or []:
        if not isinstance(volcano, dict):
            continue
        raw_name = str(volcano.get("ga_nama_gapi") or volcano.get("name") or "").strip()
        if not raw_name:
            continue
        clean_name = re.sub(r"^gunung\s+", "", raw_name, flags=re.I).strip()
        norm = _normalized(clean_name)
        if not norm:
            continue
        names_by_norm[norm] = clean_name
        raw_prov = str(volcano.get("ga_prov_gapi") or "").strip()
        if raw_prov and raw_prov.lower() != "none":
            parts = [p.strip() for p in re.split(r",\s*|\s+dan\s+", raw_prov, flags=re.I) if p.strip()]
            if parts:
                provs_by_norm[norm] = parts[0]
    return names_by_norm, provs_by_norm


def _resolve_known_volcano_name(raw: str, cached_names: dict[str, str]) -> str | None:
    words = re.findall(r"[A-Za-z][A-Za-z\-]*", raw or "")[:4]
    for length in range(len(words), 0, -1):
        candidate = " ".join(words[:length])
        norm = _normalized(candidate)
        if norm in cached_names:
            return cached_names[norm]
        if norm in VOLCANO_COMMON_ALIASES:
            return " ".join(w.capitalize() for w in words[:length])
    return None


def _known_volcano_from_question(text: str) -> str | None:
    cached_names, _ = _cached_volcano_index()
    for match in re.finditer(r"\b(?:gunung(?:\s+api)?|mount)\s+([^?.!,;\n]+)", text or "", re.I):
        resolved = _resolve_known_volcano_name(match.group(1), cached_names)
        if resolved:
            return resolved
    return None


def _extract_listed_volcano_names(answer: str, cached_names: dict[str, str], limit: int = 2) -> list[str]:
    """Extract verified volcano names from numbered list answers (regional, ranked, or active list)."""
    found: list[str] = []
    seen: set[str] = set()
    patterns = (
        r"(?m)^\d+\.\s+([^\n—]+?)\s+—\s+Level\s+(?:IV|III|II|I|[1-4])\b",
        r"(?m)^\d+\.\s+([A-Z][A-Za-z\s\-]+?)\s+-\s+[A-Z]",
    )
    for pat in patterns:
        for raw_name in re.findall(pat, answer or ""):
            resolved = _resolve_known_volcano_name(raw_name.strip(), cached_names)
            if resolved and resolved.casefold() not in seen:
                seen.add(resolved.casefold())
                found.append(resolved)
                if len(found) >= limit:
                    return found
    return found


def _extract_alert_level(answer: str) -> int | None:
    """Extract the volcano's current alert level (1–4) from a single-volcano answer header."""
    if not answer:
        return None
    # Inspect status-bearing lines only so 4-level educational summaries never trigger Awas.
    target_lines: list[str] = []
    for line in answer.splitlines()[:10]:
        if re.search(r"(?i)status\s+(?:aktivitas|gunung|pada\s+daftar\s+magma)|kesimpulan:|rekomendasi\s+resmi\s+pvmbg\s+untuk\s+gunung", line):
            target_lines.append(line)
    scope = "\n".join(target_lines) if target_lines else answer[:260]
    # Avoid misreading multi-level comparison lists ("Level I ... Level IV") as Level IV.
    if len(re.findall(r"(?i)\blevel\s+(?:iv|iii|ii|i|[1-4])\b", scope)) >= 3:
        return None
    if re.search(r"(?i)\blevel\s*(?:iv|4)\b|\bstatus\s+awas\b|\(awas\)", scope):
        return 4
    if re.search(r"(?i)\blevel\s*(?:iii|3)\b|\bstatus\s+siaga\b|\(siaga\)", scope):
        return 3
    if re.search(r"(?i)\blevel\s*(?:ii|2)\b|\bstatus\s+waspada\b|\(waspada\)", scope):
        return 2
    if re.search(r"(?i)\blevel\s*(?:i|1)\b|\bstatus\s+normal\b|\(normal\)", scope):
        return 1
    return None


def _extract_volcano_province(
    volcano_name: str | None,
    answer: str,
    provs_by_norm: dict[str, str],
) -> str | None:
    if volcano_name:
        cached_prov = provs_by_norm.get(_normalized(volcano_name))
        if cached_prov:
            return cached_prov
    loc_match = re.search(r"(?i)\bLokasi:\s*([^\n.]+)", answer or "")
    if loc_match:
        loc_text = loc_match.group(1)
        for prov in _INDONESIAN_PROVINCES:
            if re.search(rf"(?i)(?<!\w){re.escape(prov)}(?!\w)", loc_text):
                return prov
    return None


def _detect_answer_facets(text: str) -> set[str]:
    """Identify which disaster information facets are already present in an answer text."""
    low = (text or "").casefold()
    facets: set[str] = set()
    if re.search(r"\b(?:status\s+aktivitas\s+gunung|status\s+gunung\s+.+?\blevel\s+(?:iv|iii|ii|i|[1-4])\b|tingkat\s+aktivitas\s+gunung)", low):
        facets.add("volcano_status")
    if re.search(r"rekomendasi\s+(?:resmi\s+)?pvmbg|radius\s+(?:rekomendasi\s+)?bahaya", low):
        facets.add("volcano_recommendation")
    if re.search(r"catatan\s+erupsi|erupsi\s+terakhir|letusan\s+terakhir|erupsi\s+7\s+hari|belum\s+ada\s+catatan\s+erupsi", low):
        facets.add("volcano_eruption")
    if re.search(
        r"peringatan\s+penerbangan\s+(?:gunung\s+api\s*/\s*vona|\(vona\))|"
        r"kode\s+warna:\s*(?:🟢|🟡|🟠|🔴)?\s*(?:green|yellow|orange|red)",
        low,
    ):
        facets.add("volcano_vona")
    if re.search(r"volcano\s+observatory\s+notice\s+for\s+aviation|4\s+kode\s+warna\s+standar\s+penerbangan", low):
        facets.add("vona_definition")
    if re.search(r"panduan\s+mitigasi\s*&\s*keselamatan\s+erupsi\s+gunung\s+api|tas\s+siaga\s+bencana", low):
        facets.add("volcano_mitigation")
    if re.search(r"definisi/arti|tingkat\s+dasar|inti\s+perbedaan|standar\s+tingkat\s+aktivitas|urutan\s+lengkap:", low):
        facets.add("volcano_status_levels")
    if (
        re.search(r"berikut\s+status\s+aktivitas|daftar\s+gunung|gunung\s+api\s+di\s+.+?menurut\s+data\s+pvmbg|tingkat\s+kewaspadaan\s+tertinggi", low)
        and re.search(r"waspada|siaga|awas|normal", low)
    ):
        facets.add("volcano_active_list")
    if re.search(r"catatan\s+gempa\s+terkini|analisis\s+geologi\s+kejadian\s+gempa|magnitudo:\s*m\s*\d", low):
        facets.add("earthquake_latest")
    if re.search(r"daftar\s+kejadian\s+gempa\s+bumi", low):
        facets.add("earthquake_list")
    if re.search(r"panduan\s+mitigasi\s*&\s*keselamatan\s+gempa\s+bumi|drop,\s*cover,\s*hold\s*on", low):
        facets.add("earthquake_mitigation")
    if re.search(r"laporan\s+tanggapan\s+gerakan\s+tanah|laporan\s+gerakan\s+tanah\s+terbaru", low):
        facets.add("ground_movement_latest")
    if re.search(r"daftar\s+laporan\s+tanggapan\s+gerakan\s+tanah", low):
        facets.add("ground_movement_list")
    if re.search(r"panduan\s+mitigasi\s+bencana\s+gerakan\s+tanah|tanda\s+awal\s+potensi\s+gerakan\s+tanah", low):
        facets.add("ground_movement_mitigation")
    if re.search(r"berdasarkan\s+lokasi\s+anda|gunung\s+api\s+terdekat\s+adalah", low):
        facets.add("location_check")
    return facets


def _detect_prior_facets(
    history_answers: list[str] | None,
    active_volcano_name: str | None,
) -> set[str]:
    """Track already-covered facets from prior assistant turns (entity-scoped for volcano facets)."""
    prior: set[str] = set()
    volcano_facets = {"volcano_status", "volcano_recommendation", "volcano_eruption", "volcano_vona"}
    volcano_pat = (
        re.compile(rf"(?i)\bgunung\s+{re.escape(active_volcano_name)}\b")
        if active_volcano_name
        else None
    )
    for msg in history_answers or []:
        if not msg:
            continue
        # Strip any prior follow-up menu footer so unchosen options never look like answered facets.
        body = msg.split("💬", 1)[0].strip()
        if not body:
            continue
        msg_facets = _detect_answer_facets(body)
        for facet in msg_facets:
            if facet in volcano_facets:
                if volcano_pat and volcano_pat.search(msg):
                    prior.add(facet)
            else:
                prior.add(facet)
    return prior


def _build_candidates(
    *,
    question: str,
    answer: str,
    intent: str | None = None,
    history_answers: list[str] | None = None,
    has_saved_location: bool = False,
) -> list[dict[str, str]]:
    text = f"{question} {answer}".casefold()
    asked_lower = (question or "").casefold()
    cached_names, provs_by_norm = _cached_volcano_index()

    answered = _detect_answer_facets(answer)
    # Also recognize short single-line status answers used in unit tests ("Status aktivitas Gunung Ibu: Level II")
    if re.search(r"(?i)\blevel\s+(?:iv|iii|ii|i|[1-4])\b", answer) and not answered & {"volcano_status_levels", "volcano_active_list"}:
        if re.search(r"(?i)status\s+(?:aktivitas\s+)?gunung", answer):
            answered.add("volcano_status")

    is_list_answer = "volcano_active_list" in answered or intent in {"VOLCANO_ACTIVE_LIST", "VOLCANO_LOOKUP"}
    listed_names = _extract_listed_volcano_names(answer, cached_names, limit=2) if is_list_answer else []

    name = (
        _known_volcano_from_question(question)
        or (None if is_list_answer else _known_volcano_from_question(answer))
    )
    prior_facets = _detect_prior_facets(history_answers, name)
    covered = answered | prior_facets

    candidates: list[dict[str, str]] = []

    def add(opt_id: str, label: str, query: str) -> None:
        if opt_id in covered:
            return
        if any(existing["id"] == opt_id for existing in candidates):
            return
        candidates.append({"id": opt_id, "label": label, "query": query})

    def add_location_action() -> None:
        if has_saved_location:
            add(
                "location_check",
                "Cek keamanan lokasi terdaftar Anda saat ini",
                "Apakah lokasi saya aman?",
            )
        else:
            add(
                "location_optin",
                "Aktifkan peringatan dini otomatis berbasis lokasi",
                "/lokasi",
            )

    # 1. Named Volcano flow (with Urgency-First ordering for Siaga / Awas!)
    if name:
        alert_level = _extract_alert_level(answer)
        province = _extract_volcano_province(name, answer, provs_by_norm)

        if "volcano_vona" in answered:
            add(
                "volcano_status",
                f"Cek status & rekomendasi resmi Gunung {name}",
                f"Bagaimana status aktivitas Gunung {name} saat ini?",
            )
            add(
                "volcano_eruption",
                f"Cek catatan erupsi terakhir Gunung {name}",
                f"Kapan erupsi terakhir Gunung {name}?",
            )
            add(
                "vona_definition",
                "Pahami arti 4 kode warna penerbangan VONA",
                "Apa itu VONA?",
            )
            if province:
                add(
                    "volcano_province",
                    f"Cek daftar gunung api di {province}",
                    f"Gunung api di {province}",
                )
            add_location_action()
        elif alert_level in (3, 4):
            # Urgency-First: elevated hazard (Siaga/Awas) leads with mitigation & evacuation!
            add(
                "volcano_mitigation",
                "Panduan keselamatan & evakuasi erupsi gunung api",
                "Bagaimana panduan mitigasi dan evakuasi erupsi gunung api?",
            )
            if not re.search(r"erupsi|letusan", asked_lower):
                add(
                    "volcano_eruption",
                    f"Cek catatan erupsi terakhir Gunung {name}",
                    f"Kapan erupsi terakhir Gunung {name}?",
                )
            add(
                "volcano_vona",
                f"Lihat peringatan penerbangan (VONA) Gunung {name}",
                f"Peringatan penerbangan VONA Gunung {name}",
            )
            if not re.search(r"rekomendasi|imbauan|radius", asked_lower):
                add(
                    "volcano_recommendation",
                    f"Lihat rekomendasi resmi PVMBG Gunung {name}",
                    f"Apa rekomendasi resmi PVMBG untuk Gunung {name}?",
                )
            if not re.search(r"status|kondisi|bagaimana", asked_lower):
                add(
                    "volcano_status",
                    f"Cek status aktivitas Gunung {name} saat ini",
                    f"Bagaimana status aktivitas Gunung {name} saat ini?",
                )
            add_location_action()
            if province:
                add(
                    "volcano_province",
                    f"Cek daftar gunung api di {province}",
                    f"Gunung api di {province}",
                )
        else:
            # Level I Normal / Level II Waspada / Eruption / Rec-only
            if not re.search(r"erupsi|letusan", asked_lower):
                add(
                    "volcano_eruption",
                    f"Cek catatan erupsi terakhir Gunung {name}",
                    f"Kapan erupsi terakhir Gunung {name}?",
                )
            if not re.search(r"rekomendasi|imbauan|radius", asked_lower):
                add(
                    "volcano_recommendation",
                    f"Lihat rekomendasi resmi PVMBG Gunung {name}",
                    f"Apa rekomendasi resmi PVMBG untuk Gunung {name}?",
                )
            if not re.search(r"status|kondisi|bagaimana", asked_lower):
                add(
                    "volcano_status",
                    f"Cek status aktivitas Gunung {name} saat ini",
                    f"Bagaimana status aktivitas Gunung {name} saat ini?",
                )
            add(
                "volcano_vona",
                f"Lihat peringatan penerbangan (VONA) Gunung {name}",
                f"Peringatan penerbangan VONA Gunung {name}",
            )
            if province:
                add(
                    "volcano_province",
                    f"Cek daftar gunung api di {province}",
                    f"Gunung api di {province}",
                )
            add_location_action()

    # 2. Volcano List / Regional / Ranked List flow
    if is_list_answer:
        for idx, list_name in enumerate(listed_names[:1]):
            add(
                f"regional_status_{idx}",
                f"Cek status & rekomendasi lengkap Gunung {list_name}",
                f"Bagaimana status dan rekomendasi resmi untuk Gunung {list_name} saat ini?",
            )
        add(
            "volcano_weekly_eruption",
            "Cek gunung mana yang erupsi minggu ini",
            "Gunung mana yang erupsi minggu ini?",
        )
        if not re.search(r"arti|makna|maksud|definisi|beda|perbedaan", asked_lower):
            add(
                "volcano_status_levels",
                "Pahami arti 4 tingkat status gunung api PVMBG",
                "Apa arti tiap tingkat status aktivitas gunung api?",
            )
        add_location_action()

    # 3. General VONA (without specific volcano)
    if "volcano_vona" in answered and not name:
        add(
            "vona_definition",
            "Pahami arti 4 kode warna penerbangan VONA",
            "Apa itu VONA?",
        )
        add(
            "volcano_active_list",
            "Lihat daftar gunung berstatus Waspada, Siaga, atau Awas",
            "Gunung apa saja yang berstatus Waspada, Siaga, atau Awas saat ini?",
        )
        add(
            "volcano_weekly_eruption",
            "Cek gunung mana yang erupsi minggu ini",
            "Gunung mana yang erupsi minggu ini?",
        )

    # 4. Ground Movement / Landslide (Safety-First: mitigation & signs lead when symptoms/report shown)
    if (
        intent == "GROUND_MOVEMENT"
        or bool(answered & {"ground_movement_latest", "ground_movement_list", "ground_movement_mitigation"})
        or re.search(r"longsor|gerakan\s+tanah|retak(?:an)?\s+tanah", text)
    ):
        add(
            "ground_movement_mitigation",
            "Panduan mitigasi & tanda awal tanah longsor",
            "Bagaimana panduan mitigasi gerakan tanah dan tanda awal longsor?",
        )
        if not re.search(r"terbaru|terkini|terakhir", asked_lower):
            add(
                "ground_movement_latest",
                "Cek laporan gerakan tanah terbaru di MAGMA",
                "Apa laporan gerakan tanah terbaru?",
            )
        add(
            "ground_movement_list",
            "Lihat daftar laporan gerakan tanah terbaru",
            "Daftar laporan gerakan tanah terbaru",
        )
        add_location_action()

    # 5. Earthquake / Tsunami
    if (
        intent in {"EARTHQUAKE", "EARTHQUAKE_MITIGATION"}
        or bool(answered & {"earthquake_latest", "earthquake_list", "earthquake_mitigation"})
        or (not name and re.search(r"\b(?:gempa|gempabumi|tsunami)\b", text))
    ):
        if not re.search(r"terbaru|terkini|terakhir", asked_lower):
            add(
                "earthquake_latest",
                "Cek rincian gempa bumi terbaru",
                "Info gempa bumi terbaru",
            )
        add(
            "earthquake_list",
            "Lihat daftar kejadian gempa bumi terbaru lainnya",
            "Daftar kejadian gempa bumi terbaru",
        )
        add(
            "earthquake_mitigation",
            "Panduan keselamatan & mitigasi saat gempa bumi",
            "Bagaimana panduan mitigasi saat terjadi gempa bumi?",
        )
        add(
            "ground_movement_latest",
            "Cek laporan gerakan tanah / longsor terbaru",
            "Apa laporan gerakan tanah terbaru?",
        )
        add_location_action()

    # 6. Official Guidance (Status Levels, VONA Definition, Volcano Mitigation) & General Volcano fallback
    if (
        intent == "OFFICIAL_GUIDANCE"
        or bool(answered & {"volcano_status_levels", "vona_definition", "volcano_mitigation"})
        or re.search(r"gunung|vulkan|erupsi|status|siaga|waspada|awas", text)
    ):
        if "vona_definition" in answered:
            add(
                "volcano_vona_latest",
                "Lihat peringatan penerbangan (VONA) terbaru",
                "VONA terbaru",
            )
        if not re.search(r"daftar|berapa|apa saja|mana saja", asked_lower):
            add(
                "volcano_active_list",
                "Lihat daftar gunung berstatus Waspada, Siaga, atau Awas",
                "Gunung apa saja yang berstatus Waspada, Siaga, atau Awas saat ini?",
            )
        add(
            "volcano_weekly_eruption",
            "Cek gunung mana yang erupsi minggu ini",
            "Gunung mana yang erupsi minggu ini?",
        )
        if not re.search(r"arti|makna|maksud|definisi|tingkat|beda|perbedaan", asked_lower):
            add(
                "volcano_status_levels",
                "Pahami arti 4 tingkat status gunung api PVMBG",
                "Apa arti tiap tingkat status aktivitas gunung api?",
            )
        if "volcano_status_levels" in answered:
            add(
                "vona_definition",
                "Pahami arti peringatan penerbangan (VONA)",
                "Apa itu VONA?",
            )
        if "volcano_mitigation" in answered:
            add_location_action()

    return candidates


def format_lava_follow_up(question: str) -> str:
    """Format a single grounded follow-up offer for WhatsApp."""
    phrase = question.strip().rstrip("?. ")
    if phrase.casefold().startswith("apa ") and not phrase.casefold().startswith("apa saja "):
        phrase = phrase[4:]
    if phrase:
        phrase = phrase[0].lower() + phrase[1:]
    return (
        f"💬 Apakah Anda ingin tahu {phrase}? LAVA bisa bantu mencari jawabannya.\n"
        "Balas ya jika ingin LAVA lanjutkan."
    )


def format_lava_follow_up_menu(options: list[dict[str, str]]) -> str:
    """Format 1–3 state-aware numbered follow-up actions cleanly for WhatsApp."""
    if not options:
        return ""
    if len(options) == 1:
        only = options[0]
        if str(only.get("query") or "").startswith("/"):
            return (
                f"💬 Langkah lanjutan yang bisa LAVA bantu:\n"
                f"1. {only['label']}\n"
                "Balas 1 atau ya jika ingin LAVA lanjutkan."
            )
        return format_lava_follow_up(only["query"])

    count = len(options)
    if count == 2:
        hint = "balas angka 1 atau 2"
    else:
        nums = ", ".join(str(i) for i in range(1, count))
        hint = f"balas angka {nums}, atau {count}"

    lines = [f"💬 Langkah lanjutan yang bisa LAVA bantu ({hint}):"]
    for idx, opt in enumerate(options, 1):
        lines.append(f"{idx}. {opt['label']}")
    return "\n".join(lines)


class DynamicFollowUpGenerator:
    """Select 1–3 grounded, urgency-first, non-repeating follow-up actions for LAVA."""

    @staticmethod
    async def generate_options(
        *,
        question: str,
        answer: str,
        previous: list[str],
        intent: str | None = None,
        history_answers: list[str] | None = None,
        has_saved_location: bool = False,
        max_options: int = 3,
        model: str | None = None,
    ) -> list[dict[str, str]]:
        clean_answer = (answer or "").strip()
        if not clean_answer or _OUTAGE_OR_EMPTY_RE.search(clean_answer):
            return []

        raw_candidates = _build_candidates(
            question=question,
            answer=clean_answer,
            intent=intent,
            history_answers=history_answers,
            has_saved_location=has_saved_location,
        )
        seen_previous = [item for item in (previous or []) if item] + [question]
        filtered: list[dict[str, str]] = []
        for item in raw_candidates:
            if _repeats(item["query"], seen_previous):
                continue
            filtered.append(item)
            if len(filtered) >= max(1, max_options):
                break
        return filtered

    @staticmethod
    async def generate(
        *,
        question: str,
        answer: str,
        previous: list[str],
        model: str | None = None,
    ) -> str | None:
        options = await DynamicFollowUpGenerator.generate_options(
            question=question,
            answer=answer,
            previous=previous,
            max_options=1,
            model=model,
        )
        return options[0]["query"] if options else None
