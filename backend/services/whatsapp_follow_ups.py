"""Grounded, non-repeating follow-up question offers for LAVA WhatsApp channel."""

from __future__ import annotations

import asyncio
import json
import re
from difflib import SequenceMatcher

from services.llm_client import LLMMessage, model_chat
from services.magma_client import load_volcano_cache
from utils.extraction import VOLCANO_COMMON_ALIASES


def _normalized(value: str) -> str:
    return " ".join(re.findall(r"[\w]+", (value or "").casefold()))


def _repeats(question: str, previous: list[str]) -> bool:
    current = _normalized(question)
    if not current:
        return True
    for item in previous:
        old = _normalized(item)
        if not old:
            continue
        if current == old or SequenceMatcher(None, current, old).ratio() >= 0.78:
            return True
        c_words, o_words = set(current.split()), set(old.split())
        if len(c_words & o_words) >= 4 and len(c_words & o_words) / min(len(c_words), len(o_words)) >= 0.8:
            return True
    return False


def _known_volcano_from_question(question: str) -> str | None:
    cached_names = {}
    for volcano in load_volcano_cache() or []:
        if isinstance(volcano, dict):
            name = str(volcano.get("ga_nama_gapi") or volcano.get("name") or "").strip()
            if name:
                cached_names[_normalized(re.sub(r"^gunung\s+", "", name, flags=re.I))] = name

    for match in re.finditer(r"\b(?:gunung(?:\s+api)?|mount)\s+([^?.!,;]+)", question, re.I):
        words = re.findall(r"[A-Za-z][A-Za-z\-]*", match.group(1))[:4]
        for length in range(len(words), 0, -1):
            name = " ".join(words[:length])
            norm = _normalized(name)
            if norm in cached_names:
                return re.sub(r"^gunung\s+", "", cached_names[norm], flags=re.I)
            if norm in VOLCANO_COMMON_ALIASES:
                return " ".join(w.capitalize() for w in words[:length])
    return None


def _api_candidates(question: str, answer: str) -> list[dict[str, str]]:
    text = f"{question} {answer}".casefold()
    answered_lower = (answer or "").casefold()
    asked_lower = (question or "").casefold()
    candidates: list[dict[str, str]] = []

    regional_names = re.findall(r"(?m)^\d+\.\s+(.+?)\s+—\s+Level\s+[1-4]", answer)
    for regional_name in regional_names[:2]:
        candidates.append({
            "id": f"regional_status_{len(candidates)}",
            "question": f"Bagaimana status dan rekomendasi resmi untuk Gunung {regional_name} saat ini?",
        })

    answered_status = bool(
        re.search(r"\b(?:status\s+aktivitas\s+gunung|level\s+(?:i{1,3}|iv|[1-4])\b|tingkat\s+aktivitas)", answered_lower)
    )
    answered_recommendation = bool(
        re.search(r"rekomendasi\s+(?:resmi\s+)?pvmbg|radius\s+(?:rekomendasi\s+)?bahaya", answered_lower)
    )
    answered_eruption = bool(re.search(r"erupsi\s+terakhir|letusan\s+terakhir", answered_lower))
    answered_status_meaning = bool(re.search(r"definisi/arti|tingkat\s+dasar", answered_lower))
    answered_active_list = bool(
        re.search(r"daftar\s+gunung|gunung\s+api\s+.*yang\s+berstatus", answered_lower)
        and re.search(r"waspada|siaga|awas", answered_lower)
    )
    answered_quake_latest = bool(re.search(r"magnitudo|kedalaman|pusat\s+gempa", answered_lower))
    answered_gm_latest = bool(re.search(r"laporan\s+tanggap|gerakan\s+tanah\s+terbaru", answered_lower))

    name = _known_volcano_from_question(question) or _known_volcano_from_question(answer)
    if name:
        if not answered_eruption:
            candidates.append({"id": "volcano_eruption", "question": f"Kapan erupsi terakhir Gunung {name}?"})
        if not answered_recommendation and not re.search(r"rekomendasi|imbauan|radius", asked_lower):
            candidates.append({"id": "volcano_recommendation", "question": f"Apa rekomendasi resmi PVMBG untuk Gunung {name}?"})
        if not answered_status and not re.search(r"status|kondisi|bagaimana", asked_lower):
            candidates.append({"id": "volcano_status", "question": f"Bagaimana status aktivitas Gunung {name} saat ini?"})

    if re.search(r"\bgempa|gempabumi\b", text):
        if not answered_quake_latest and not re.search(r"terbaru|terkini|terakhir", asked_lower):
            candidates.append({"id": "earthquake_latest", "question": "Apa rincian gempa bumi terbaru?"})
        candidates.append({"id": "earthquake_list", "question": "Apa saja kejadian gempa bumi terkini lainnya?"})
        candidates.append({"id": "earthquake_mitigation", "question": "Bagaimana panduan mitigasi saat terjadi gempa bumi?"})

    if re.search(r"longsor|gerakan tanah", text):
        if not answered_gm_latest and not re.search(r"terbaru|terkini|terakhir", asked_lower):
            candidates.append({"id": "ground_movement_latest", "question": "Apa laporan gerakan tanah terbaru?"})
        candidates.append({"id": "ground_movement_mitigation", "question": "Bagaimana panduan mitigasi gerakan tanah?"})

    if re.search(r"gunung|vulkan|erupsi|status|siaga|waspada|awas", text):
        if not answered_active_list and not re.search(r"daftar|berapa|apa saja|mana saja", asked_lower):
            candidates.append({"id": "volcano_active_list", "question": "Gunung apa saja yang berstatus Waspada, Siaga, atau Awas saat ini?"})
        if not answered_status_meaning and not re.search(r"arti|makna|maksud|definisi|tingkat", asked_lower):
            candidates.append({"id": "volcano_status_levels", "question": "Apa arti tiap tingkat status aktivitas gunung api?"})

    excluded = set()
    if answered_status_meaning:
        excluded.add("volcano_status_levels")
    if answered_active_list:
        excluded.add("volcano_active_list")
    if answered_quake_latest:
        excluded.add("earthquake_latest")
    if answered_eruption:
        excluded.add("volcano_eruption")
    if answered_status:
        excluded.add("volcano_status")
    if answered_recommendation:
        excluded.add("volcano_recommendation")

    return [item for item in {item["id"]: item for item in candidates}.values() if item["id"] not in excluded]


def format_lava_follow_up(question: str) -> str:
    phrase = question.strip().rstrip("?. ")
    if phrase.casefold().startswith("apa ") and not phrase.casefold().startswith("apa saja "):
        phrase = phrase[4:]
    if phrase:
        phrase = phrase[0].lower() + phrase[1:]
    return (
        f"💬 Apakah Anda ingin tahu {phrase}? LAVA bisa bantu mencari jawabannya.\n"
        "Balas ya jika ingin LAVA lanjutkan."
    )


class DynamicFollowUpGenerator:
    """Select one grounded, non-repeating follow-up question for LAVA."""

    @staticmethod
    async def generate(
        *,
        question: str,
        answer: str,
        previous: list[str],
        model: str | None = None,
    ) -> str | None:
        clean_answer = (answer or "").strip()
        if not clean_answer or re.search(
            r"(?i)tidak ditemukan|periksa kembali ejaan|belum tersedia|tidak ada data|terjadi kesalahan",
            clean_answer,
        ):
            return None

        candidates = [item for item in _api_candidates(question, clean_answer) if not _repeats(item["question"], previous + [question])]
        if not candidates:
            return None

        if len(candidates) == 1:
            return candidates[0]["question"]

        prompt = (
            "Pilih SATU pertanyaan lanjutan paling relevan setelah jawaban MAGMA PVMBG.\n"
            "Pilih hanya id dari daftar, jangan membuat pertanyaan baru.\n"
            "Jangan pilih topik yang sudah dijawab pada teks jawaban.\n"
            "Balas JSON {\"id\":\"...\"}.\n"
            f"Pertanyaan: {question[:350]}\nJawaban: {clean_answer[:1000]}\n"
            f"Pilihan: {json.dumps(candidates, ensure_ascii=False)}"
        )

        try:
            raw = await asyncio.wait_for(
                asyncio.to_thread(
                    model_chat,
                    [
                        LLMMessage(role="system", content="Anda membantu LAVA memilih pertanyaan lanjutan. Keluarkan JSON saja."),
                        LLMMessage(role="user", content=prompt),
                    ],
                    model=model,
                    temperature=0.1,
                    max_tokens=100,
                    max_retries=1,
                ),
                timeout=12,
            )
            if raw:
                start, end = raw.find("{"), raw.rfind("}")
                if start != -1 and end > start:
                    data = json.loads(raw[start : end + 1])
                    selected = next((c["question"] for c in candidates if c["id"] == data.get("id")), None)
                    if selected:
                        return selected
        except Exception:
            pass

        return candidates[0]["question"]
