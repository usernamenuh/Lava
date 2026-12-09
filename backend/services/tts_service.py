"""Text-to-Speech (TTS) service using Microsoft Edge Neural Voice (edge-tts) for LAVA accessibility."""

from __future__ import annotations

import logging
import re
from typing import Optional

import edge_tts

from core.config import settings
from services.evolution_client import evolution_client

logger = logging.getLogger(__name__)


def select_voice_for_language(language: Optional[str] = None) -> str:
    """Pick Edge TTS neural voice suited to language (Javanese/Sundanese have native Azure/Edge neural voices!)."""
    lang = (language or "id").strip().lower()
    voice_map = {
        "jv": "jv-ID-SitiNeural",
        "su": "su-ID-TutiNeural",
        "id": settings.TTS_DEFAULT_VOICE,
    }
    return voice_map.get(lang, settings.TTS_DEFAULT_VOICE)


def prepare_text_for_speech(text: str, max_chars: int = 650) -> str:
    """Convert WhatsApp text into natural, clear spoken Indonesian/regional text."""
    if not text or not text.strip():
        return ""

    # Strip voice transcript quote header
    t = re.sub(r'🎙️\s*Pesan Suara:\s*"[^"]*"\s*', "", text)
    # Strip follow-up prompt footer so audio stays concise
    t = re.sub(r"💬[\s\S]*$", "", t)
    # Strip URLs & raw coordinate label noise
    t = re.sub(r"https?://\S+", "", t)
    t = re.sub(r"(?:Link Peta|Titik Koordinat):\s*[^\n]*", "", t, flags=re.I)
    # Strip emojis & pictographs
    t = re.sub(r"[\U00010000-\U0010ffff]", "", t)
    t = re.sub(r"[\u2600-\u27bf]", "", t)

    # Expand disaster abbreviations for clear pronunciation
    t = re.sub(r"\bPVMBG\b", "P V M B G", t)
    t = re.sub(r"\bBPBD\b", "B P B D", t)
    t = re.sub(r"\bBMKG\b", "B M K G", t)
    t = re.sub(r"\bESDM\b", "E S D M", t)
    t = re.sub(r"\bKRB\b", "Kawasan Rawan Bencana", t)
    level_names = {"I": "satu", "II": "dua", "III": "tiga", "IV": "empat"}
    t = re.sub(
        r"\bLevel\s+(IV|III|II|I)\b",
        lambda m: f"Level {level_names[m.group(1).upper()]}",
        t,
        flags=re.I,
    )
    t = re.sub(r"\bkm\b", " kilometer", t, flags=re.I)
    t = re.sub(r"(\d+)\s*m\b", r"\1 meter", t)

    # Strip markdown artifacts
    t = re.sub(r"[*#_`~]", "", t)
    t = re.sub(r"^\s*[-•]\s*", "", t, flags=re.MULTILINE)
    t = re.sub(r"\n+", ". ", t)
    t = re.sub(r"\s+", " ", t).strip()

    if len(t) > max_chars:
        sentences = re.split(r"(?<=[.!?])\s+", t)
        shortened: list[str] = []
        curr_len = 0
        for s in sentences:
            if curr_len + len(s) > max_chars and shortened:
                break
            shortened.append(s)
            curr_len += len(s)
        t = " ".join(shortened).strip()
        if t and not t.endswith("."):
            t += "."
        t += " Rincian lengkap dapat dibaca pada pesan teks."

    return t


async def generate_speech_audio(
    text: str,
    voice: Optional[str] = None,
    language: Optional[str] = None,
) -> bytes:
    """Generate MP3 audio bytes using Microsoft Edge Neural Voice."""
    clean_text = prepare_text_for_speech(text)
    if not clean_text:
        return b""

    chosen_voice = voice or select_voice_for_language(language)
    try:
        communicate = edge_tts.Communicate(clean_text, voice=chosen_voice)
        audio_data = bytearray()
        async for chunk in communicate.stream():
            if chunk.get("type") == "audio":
                audio_data.extend(chunk.get("data", b""))
        if audio_data:
            return bytes(audio_data)
    except Exception as exc:
        logger.warning("[TTS] Voice %s failed (%s), falling back to %s", chosen_voice, exc, settings.TTS_DEFAULT_VOICE)
        if chosen_voice != settings.TTS_DEFAULT_VOICE:
            communicate = edge_tts.Communicate(clean_text, voice=settings.TTS_DEFAULT_VOICE)
            audio_data = bytearray()
            async for chunk in communicate.stream():
                if chunk.get("type") == "audio":
                    audio_data.extend(chunk.get("data", b""))
            return bytes(audio_data)
    return b""


async def send_whatsapp_voice_note(
    number: str,
    text: str,
    voice: Optional[str] = None,
    language: Optional[str] = None,
    delay: int = 500,
) -> bool:
    """Synthesize speech and deliver as native WhatsApp Voice Note (PTT) via Evolution API."""
    try:
        audio_bytes = await generate_speech_audio(text, voice=voice, language=language)
        if not audio_bytes:
            logger.warning("[TTS] Empty audio bytes generated")
            return False
        res = await evolution_client.send_voice_note(number=number, audio_bytes=audio_bytes, delay=delay)
        if res.get("ok"):
            logger.info("[TTS] Sent voice note to %s (lang=%s)", number, language or "id")
            return True
        logger.warning("[TTS] Failed sending voice note to %s: %s", number, res.get("error"))
        return False
    except Exception as exc:
        logger.error("[TTS] Error sending voice note to %s: %s", number, exc)
        return False
