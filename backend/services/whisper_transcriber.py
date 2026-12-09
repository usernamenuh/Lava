"""Voice Note Speech-to-Text service powered by Groq Cloud Whisper API (whisper-large-v3).

Configured with Indonesian & regional geological vocabulary prompting so both
Bahasa Indonesia and regional Indonesian voice notes (Jawa, Sunda, Bali, Minang, etc.)
transcribe accurately for LAVA.
"""

from __future__ import annotations

import base64
import json
import logging
import urllib.error
import urllib.request
from typing import Optional

from core.config import settings

logger = logging.getLogger(__name__)

GROQ_TRANSCRIPTION_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
VOCAB_PROMPT = (
    "LAVA, PVMBG, Badan Geologi, Kementerian ESDM, MAGMA Indonesia, Gunung Api, "
    "Merapi, Semeru, Sinabung, Bromo, Krakatau, Anak Krakatau, Lewotobi, Ruang, Marapi, "
    "Tangkuban Parahu, Slamet, Agung, Rinjani, gempa bumi, tsunami, gerakan tanah, longsor, "
    "status normal, waspada, siaga, awas, lindhu, lini, linuh, gunuang, gampo, kumaha, piye, kenken."
)


def transcribe_audio_bytes(
    audio_bytes: bytes,
    filename: str = "voice_note.ogg",
    mimetype: str = "audio/ogg",
    language: Optional[str] = None,
) -> str:
    """Transcribe voice note audio bytes via Groq Whisper API.

    Leave `language=None` for automatic detection (recommended so regional
    Indonesian languages like Javanese/Sundanese are not forced away).
    """
    api_key = settings.GROQ_API_KEY
    if not api_key:
        raise RuntimeError("GROQ_API_KEY belum dikonfigurasi di backend.")
    if not audio_bytes:
        raise ValueError("Data audio kosong.")

    boundary = "----LAVAWhisperBoundary7MA4YWxk"
    body = bytearray()

    def _add_field(name: str, value: str):
        body.extend(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode("utf-8")
        )

    _add_field("model", settings.GROQ_WHISPER_MODEL)
    if language:
        _add_field("language", language)
    _add_field("prompt", VOCAB_PROMPT)
    _add_field("temperature", "0.0")

    body.extend(
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: {mimetype}\r\n\r\n".encode("utf-8")
    )
    body.extend(audio_bytes)
    body.extend(f"\r\n--{boundary}--\r\n".encode("utf-8"))

    req = urllib.request.Request(
        GROQ_TRANSCRIPTION_URL,
        data=bytes(body),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "User-Agent": "LAVA-PVMBG/1.0",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            text = (data.get("text") or "").strip()
            logger.info("[WHISPER] Transcription success: %r", text)
            return text
    except urllib.error.HTTPError as exc:
        err_msg = exc.read().decode("utf-8", errors="replace")
        logger.error("[WHISPER] HTTP error %s: %s", exc.code, err_msg)
        raise RuntimeError(f"Gagal transkripsi suara via Groq (HTTP {exc.code})") from exc
    except Exception as exc:
        logger.error("[WHISPER] Connection error: %s", exc)
        raise RuntimeError(f"Gagal menghubungi layanan transkripsi suara: {exc}") from exc


def transcribe_base64_audio(
    base64_str: str,
    filename: str = "voice_note.ogg",
    mimetype: str = "audio/ogg",
    language: Optional[str] = None,
) -> str:
    clean_b64 = base64_str.strip()
    if clean_b64.startswith("data:") and "," in clean_b64:
        header, clean_b64 = clean_b64.split(",", 1)
        if "audio/" in header:
            extracted_mime = header.split(";", 1)[0].replace("data:", "").strip()
            if extracted_mime:
                mimetype = extracted_mime

    audio_bytes = base64.b64decode(clean_b64)
    return transcribe_audio_bytes(audio_bytes, filename=filename, mimetype=mimetype, language=language)
