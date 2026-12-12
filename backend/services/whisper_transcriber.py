"""Voice Note Speech-to-Text service powered by Groq Cloud Whisper API (whisper-large-v3).

Configured with Indonesian & regional geological vocabulary prompting so both
Bahasa Indonesia and regional Indonesian voice notes (Jawa, Sunda, Bali, Minang, etc.)
transcribe accurately for LAVA.
"""

from __future__ import annotations

import base64
import binascii
import io
import json
import logging
import math
import re
import struct
import time
import urllib.error
import urllib.request
import wave
from typing import Any, Optional

from core.config import settings
from services.ai_config_service import get_effective_groq_api_key, record_ai_usage

logger = logging.getLogger(__name__)

GROQ_TRANSCRIPTION_URL = "https://api.groq.com/openai/v1/audio/transcriptions"

# Strict media upload allowlist and safety limits (max 10 MB default)
ALLOWED_AUDIO_MIMETYPES: frozenset[str] = frozenset({
    "audio/ogg",
    "audio/opus",
    "audio/mpeg",
    "audio/mp3",
    "audio/mp4",
    "audio/m4a",
    "audio/x-m4a",
    "audio/wav",
    "audio/x-wav",
    "audio/webm",
    "audio/aac",
    "audio/amr",
    "audio/flac",
})

_MIME_EXTENSIONS: dict[str, str] = {
    "audio/ogg": ".ogg",
    "audio/opus": ".opus",
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/mp4": ".m4a",
    "audio/m4a": ".m4a",
    "audio/x-m4a": ".m4a",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/webm": ".webm",
    "audio/aac": ".aac",
    "audio/amr": ".amr",
    "audio/flac": ".flac",
}

_DISALLOWED_FILE_PREFIXES: tuple[bytes, ...] = (
    b"<!doctype",
    b"<html",
    b"<script",
    b"<?xml",
    b"%PDF-",
    b"MZ",
    b"\x7fELF",
    b"PK\x03\x04",
    b"\x89PNG\r\n\x1a\n",
    b"\xff\xd8\xff",
    b"GIF87a",
    b"GIF89a",
)


def normalize_audio_mimetype(mimetype: Optional[str]) -> str:
    """Strip codec parameters (e.g. 'audio/ogg; codecs=opus' -> 'audio/ogg')."""
    raw = (mimetype or "audio/ogg").split(";", 1)[0].strip().lower()
    return raw or "audio/ogg"


def sanitize_audio_filename(filename: Optional[str], mimetype: str) -> str:
    """Produce a safe basename without path traversal or header-injection characters."""
    ext = _MIME_EXTENSIONS.get(mimetype, ".ogg")
    base = re.sub(r"[^A-Za-z0-9_.-]+", "_", (filename or "voice_note").rsplit("/", 1)[-1].rsplit("\\", 1)[-1])
    stem = base.rsplit(".", 1)[0].strip("._") or "voice_note"
    return f"{stem[:48]}{ext}"


def validate_audio_bytes(audio_bytes: bytes, mimetype: Optional[str] = "audio/ogg") -> str:
    """Validate audio binary payload against MIME allowlist, size cap, and disallowed magic bytes."""
    norm_mime = normalize_audio_mimetype(mimetype)
    if norm_mime not in ALLOWED_AUDIO_MIMETYPES:
        raise ValueError(
            f"Jenis berkas audio '{norm_mime}' tidak didukung. Gunakan format audio standar (ogg, mp3, m4a, wav, webm, aac, amr, flac)."
        )
    if not audio_bytes:
        raise ValueError("Data audio kosong.")
    max_bytes = max(1024, int(settings.MAX_AUDIO_UPLOAD_BYTES))
    if len(audio_bytes) > max_bytes:
        max_mb = max_bytes / (1024 * 1024)
        raise ValueError(f"Ukuran berkas audio melebihi batas maksimal ({max_mb:.0f} MB).")
    head = audio_bytes[:32]
    head_low = head.lstrip().lower()
    for bad in _DISALLOWED_FILE_PREFIXES:
        if head.startswith(bad) or head_low.startswith(bad):
            raise ValueError("Isi berkas tidak valid sebagai audio.")
    return norm_mime


def validate_base64_audio_payload(
    base64_str: str,
    mimetype: Optional[str] = "audio/ogg",
) -> tuple[bytes, str]:
    """Decode and validate a base64 audio upload before transcription."""
    clean_b64 = (base64_str or "").strip()
    if not clean_b64:
        raise ValueError("Data audio kosong.")

    effective_mime = mimetype or "audio/ogg"
    if clean_b64.startswith("data:") and "," in clean_b64:
        header, clean_b64 = clean_b64.split(",", 1)
        extracted_mime = header.split(";", 1)[0].replace("data:", "").strip()
        if extracted_mime:
            effective_mime = extracted_mime

    norm_mime = normalize_audio_mimetype(effective_mime)
    if norm_mime not in ALLOWED_AUDIO_MIMETYPES:
        raise ValueError(
            f"Jenis berkas audio '{norm_mime}' tidak didukung. Gunakan format audio standar (ogg, mp3, m4a, wav, webm, aac, amr, flac)."
        )

    max_bytes = max(1024, int(settings.MAX_AUDIO_UPLOAD_BYTES))
    max_b64_chars = ((max_bytes + 2) // 3) * 4 + 256
    compact_b64 = re.sub(r"\s+", "", clean_b64)
    if len(compact_b64) > max_b64_chars:
        max_mb = max_bytes / (1024 * 1024)
        raise ValueError(f"Ukuran berkas audio melebihi batas maksimal ({max_mb:.0f} MB).")

    try:
        audio_bytes = base64.b64decode(compact_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("Encoding base64 audio tidak valid.") from exc

    norm_mime = validate_audio_bytes(audio_bytes, norm_mime)
    return audio_bytes, norm_mime
VOCAB_PROMPT = (
    "LAVA, PVMBG, Badan Geologi, Kementerian ESDM, MAGMA Indonesia, Gunung Api, "
    "Merapi, Semeru, Sinabung, Bromo, Krakatau, Anak Krakatau, Lewotobi, Ruang, Marapi, "
    "Tangkuban Parahu, Slamet, Agung, Rinjani, gempa bumi, tsunami, gerakan tanah, longsor, "
    "status normal, waspada, siaga, awas, lindhu, lini, linuh, gunuang, gampo, kumaha, piye, kenken."
)

# Common Whisper silence/room-noise hallucinations (YouTube subtitle artifacts on silent audio)
_WHISPER_ALWAYS_HALLUCINATIONS: frozenset[str] = frozenset({
    "thank you",
    "thank you very much",
    "thank you so much",
    "thank you all",
    "thank you for watching",
    "thanks for watching",
    "thank you for listening",
    "thanks for listening",
    "thank you for viewing",
    "thanks for viewing",
    "thanks",
    "thanks a lot",
    "you",
    "youre welcome",
    "you re welcome",
    "bye",
    "bye bye",
    "goodbye",
    "see you",
    "see you next time",
    "good night",
    "subscribe",
    "please subscribe",
    "like and subscribe",
    "dont forget to subscribe",
    "don t forget to subscribe",
    "jangan lupa subscribe",
    "jangan lupa like dan subscribe",
    "terima kasih telah menonton",
    "terima kasih sudah menonton",
    "terima kasih telah menyaksikan",
    "terima kasih sudah menyaksikan",
    "selamat menonton",
    "sampai jumpa di video selanjutnya",
    "subtitles by",
    "captioned by",
    "amara org",
    "mbc",
    "sbs",
    "kbs",
    "music",
    "musik",
    "applause",
    "silence",
    "uh",
    "um",
    "hm",
    "hmm",
    "hmmm",
    "ah",
    "oh",
})

_WHISPER_CONDITIONAL_HALLUCINATIONS: frozenset[str] = frozenset({
    "terima kasih",
    "terimakasih",
    "terima kasih banyak",
})

_VOCAB_PROMPT_ECHO_PHRASES: tuple[str, ...] = (
    "lava pvmbg badan geologi",
    "pvmbg badan geologi kementerian esdm",
    "magma indonesia gunung api",
    "status normal waspada siaga awas",
)


def _normalize_transcript_phrase(text: str) -> str:
    cleaned = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", text or "")
    cleaned = re.sub(r"[^\w\s]", " ", cleaned.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def _is_silent_wav(audio_bytes: bytes) -> bool:
    """Detect pure/near-silent uncompressed PCM WAV audio locally before calling Whisper."""
    if len(audio_bytes) < 44 or not audio_bytes.startswith(b"RIFF"):
        return False
    try:
        with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
            sampwidth = wf.getsampwidth()
            nframes = wf.getnframes()
            if nframes == 0:
                return True
            raw = wf.readframes(min(nframes, wf.getframerate() * 60))
            if not raw:
                return True
            if sampwidth == 2:
                count = len(raw) // 2
                samples = struct.unpack(f"<{count}h", raw[: count * 2])
                if not samples:
                    return True
                peak = max(abs(s) for s in samples)
                rms = math.sqrt(sum(s * s for s in samples) / len(samples))
                return peak < 260 and rms < 90.0
            if sampwidth == 1:
                samples = [b - 128 for b in raw]
                peak = max(abs(s) for s in samples)
                rms = math.sqrt(sum(s * s for s in samples) / len(samples))
                return peak < 3 and rms < 1.5
    except Exception:
        return False
    return False


def filter_whisper_transcription(data: dict[str, Any]) -> str:
    """Filter out silence hallucinations from Groq Whisper `verbose_json` or `json` payloads."""
    raw_text = (data.get("text") or "").strip()
    if not raw_text:
        return ""

    duration = float(data.get("duration") or 0.0)
    segments = data.get("segments")
    has_segments = isinstance(segments, list)

    suspicious_silence = False
    if has_segments:
        if not segments:
            logger.info("[WHISPER] Silence/hallucination filtered out (empty segments): raw=%r", raw_text)
            return ""
        kept_texts: list[str] = []
        for seg in segments:
            if not isinstance(seg, dict):
                continue
            seg_text = (seg.get("text") or "").strip()
            if not seg_text:
                continue
            no_speech = float(seg.get("no_speech_prob") or 0.0)
            avg_logprob = float(seg.get("avg_logprob") or 0.0)
            compression = float(seg.get("compression_ratio") or 1.0)
            seg_end = float(seg.get("end") or 0.0)

            overruns_duration = duration > 0.0 and seg_end > duration + 1.5
            if (
                no_speech >= 0.65
                or (no_speech >= 0.40 and avg_logprob <= -0.75)
                or compression >= 2.4
                or (overruns_duration and (no_speech >= 0.25 or avg_logprob <= -0.35))
            ):
                suspicious_silence = True
                continue
            if no_speech >= 0.35 or avg_logprob <= -0.65 or overruns_duration:
                suspicious_silence = True
            kept_texts.append(seg_text)

        if not kept_texts:
            logger.info(
                "[WHISPER] Silence/hallucination filtered out (all segments rejected, duration=%.2fs): raw=%r",
                duration,
                raw_text,
            )
            return ""
        text = " ".join(kept_texts).strip()
    else:
        text = raw_text

    norm = _normalize_transcript_phrase(text)
    if not norm:
        logger.info("[WHISPER] Non-speech punctuation/tag filtered out: raw=%r", raw_text)
        return ""

    if norm in _WHISPER_ALWAYS_HALLUCINATIONS:
        logger.info("[WHISPER] Known silence hallucination filtered out: raw=%r", raw_text)
        return ""

    if suspicious_silence and norm in _WHISPER_CONDITIONAL_HALLUCINATIONS:
        logger.info("[WHISPER] Low-confidence silence phrase filtered out: raw=%r", raw_text)
        return ""

    if any(echo in norm for echo in _VOCAB_PROMPT_ECHO_PHRASES):
        logger.info("[WHISPER] Prompt-echo hallucination filtered out: raw=%r", raw_text)
        return ""

    return text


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
    api_key = get_effective_groq_api_key()
    if not api_key:
        raise RuntimeError("GROQ_API_KEY belum dikonfigurasi di backend.")
    safe_mime = validate_audio_bytes(audio_bytes, mimetype)
    safe_filename = sanitize_audio_filename(filename, safe_mime)

    if _is_silent_wav(audio_bytes):
        logger.info("[WHISPER] Silent WAV detected locally (%d bytes); skipping transcription.", len(audio_bytes))
        return ""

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
    _add_field("response_format", "verbose_json")

    body.extend(
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{safe_filename}"\r\n'
        f"Content-Type: {safe_mime}\r\n\r\n".encode("utf-8")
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

    started = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            latency_ms = int((time.perf_counter() - started) * 1000)
            data = json.loads(resp.read().decode("utf-8"))
            text = filter_whisper_transcription(data)
            record_ai_usage(
                provider="groq",
                model=settings.GROQ_WHISPER_MODEL,
                operation="whisper_stt",
                status="success",
                http_status=resp.status,
                latency_ms=latency_ms,
                response_headers=dict(resp.headers.items()),
            )
            logger.info("[WHISPER] Transcription success: %r", text)
            return text
    except urllib.error.HTTPError as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        err_msg = exc.read().decode("utf-8", errors="replace")
        st = "rate_limited" if exc.code == 429 else ("auth_error" if exc.code in (401, 403) else "error")
        record_ai_usage(
            provider="groq",
            model=settings.GROQ_WHISPER_MODEL,
            operation="whisper_stt",
            status=st,
            http_status=exc.code,
            latency_ms=latency_ms,
            error_message=f"HTTP {exc.code}",
            response_headers=dict(exc.headers.items()) if exc.headers else None,
        )
        logger.error("[WHISPER] HTTP error %s: %s", exc.code, err_msg)
        raise RuntimeError(f"Gagal transkripsi suara via Groq (HTTP {exc.code})") from exc
    except Exception as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        record_ai_usage(
            provider="groq",
            model=settings.GROQ_WHISPER_MODEL,
            operation="whisper_stt",
            status="error",
            latency_ms=latency_ms,
            error_message=type(exc).__name__,
        )
        logger.error("[WHISPER] Connection error: %s", exc)
        raise RuntimeError(f"Gagal menghubungi layanan transkripsi suara: {exc}") from exc


def transcribe_base64_audio(
    base64_str: str,
    filename: str = "voice_note.ogg",
    mimetype: str = "audio/ogg",
    language: Optional[str] = None,
) -> str:
    audio_bytes, safe_mime = validate_base64_audio_payload(base64_str, mimetype=mimetype)
    return transcribe_audio_bytes(audio_bytes, filename=filename, mimetype=safe_mime, language=language)
