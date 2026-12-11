"""Direct Evolution API v2 Webhook receiver for LAVA (no n8n required)."""

from __future__ import annotations

import hmac
import logging
import time
from typing import Any, Optional

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request

from core.config import settings
from db.session import async_session
from services.evolution_client import clean_phone_number, evolution_client
from services.whatsapp_processor import WhatsAppProcessor
from services.whisper_transcriber import validate_base64_audio_payload

logger = logging.getLogger(__name__)
router = APIRouter()

# Bounded in-memory deduplication cache for Evolution webhook message IDs
_SEEN_MESSAGE_IDS: dict[str, float] = {}
_DEDUP_TTL_SECONDS = 300.0


def _is_duplicate_message(msg_id: Optional[str]) -> bool:
    if not msg_id:
        return False
    now = time.monotonic()
    # Prune expired entries occasionally
    if len(_SEEN_MESSAGE_IDS) > 500:
        expired = [k for k, ts in _SEEN_MESSAGE_IDS.items() if now - ts > _DEDUP_TTL_SECONDS]
        for k in expired:
            _SEEN_MESSAGE_IDS.pop(k, None)
    if msg_id in _SEEN_MESSAGE_IDS and (now - _SEEN_MESSAGE_IDS[msg_id]) <= _DEDUP_TTL_SECONDS:
        return True
    _SEEN_MESSAGE_IDS[msg_id] = now
    return False


def parse_evolution_payload(payload: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Parse Evolution API v2 webhook payload into normalized LAVA message dict.

    Returns None when the event should be ignored (non-message event, fromMe,
    status broadcast, or group chat when WHATSAPP_IGNORE_GROUPS=true).
    """
    event_raw = str(payload.get("event") or "").strip().lower()
    if event_raw and event_raw not in {"messages.upsert", "messages_upsert"}:
        return None

    data = payload.get("data")
    if isinstance(data, list) and data:
        data = data[0]
    if not isinstance(data, dict):
        return None

    key = data.get("key") or {}
    if key.get("fromMe") is True:
        return None

    remote_jid = str(key.get("remoteJidAlt") or key.get("remoteJid") or "").strip()
    if not remote_jid or remote_jid == "status@broadcast":
        return None
    if settings.WHATSAPP_IGNORE_GROUPS and remote_jid.endswith("@g.us"):
        return None

    phone_number = clean_phone_number(remote_jid)
    if not phone_number:
        return None

    msg = data.get("message") or {}
    if not isinstance(msg, dict) or not msg:
        return None

    # Unwrap ephemeral / viewOnce message wrappers if present
    if "ephemeralMessage" in msg and isinstance(msg["ephemeralMessage"], dict):
        msg = msg["ephemeralMessage"].get("message") or msg
    if "viewOnceMessage" in msg and isinstance(msg["viewOnceMessage"], dict):
        msg = msg["viewOnceMessage"].get("message") or msg

    loc_msg = msg.get("locationMessage") or msg.get("liveLocationMessage")
    audio_msg = msg.get("audioMessage")
    doc_msg = msg.get("documentMessage")
    if not isinstance(doc_msg, dict) and isinstance(msg.get("documentWithCaptionMessage"), dict):
        doc_msg = (msg["documentWithCaptionMessage"].get("message") or {}).get("documentMessage")

    text = (
        msg.get("conversation")
        or (msg.get("extendedTextMessage") or {}).get("text")
        or (msg.get("buttonsResponseMessage") or {}).get("selectedDisplayText")
        or (msg.get("listResponseMessage") or {}).get("title")
        or (msg.get("imageMessage") or {}).get("caption")
        or (doc_msg.get("caption") if isinstance(doc_msg, dict) else None)
        or ""
    ).strip()[:4000]

    latitude: Optional[float] = None
    longitude: Optional[float] = None
    location_name: Optional[str] = None
    if isinstance(loc_msg, dict):
        raw_lat = loc_msg.get("degreesLatitude")
        raw_lon = loc_msg.get("degreesLongitude")
        try:
            if raw_lat is not None and raw_lon is not None:
                f_lat, f_lon = float(raw_lat), float(raw_lon)
                if -90.0 <= f_lat <= 90.0 and -180.0 <= f_lon <= 180.0:
                    latitude, longitude = f_lat, f_lon
        except (TypeError, ValueError):
            latitude, longitude = None, None
        location_name = (loc_msg.get("name") or loc_msg.get("address") or "").strip()[:255] or None

    is_audio = isinstance(audio_msg, dict)
    audio_mimetype = (audio_msg.get("mimetype") if is_audio else None) or "audio/ogg"
    embedded_audio_b64 = msg.get("base64") if is_audio and isinstance(msg.get("base64"), str) else None

    is_document = isinstance(doc_msg, dict)
    document_filename = (doc_msg.get("fileName") or doc_msg.get("title") or "dokumen.pdf").strip()[:255] if is_document else None
    document_mimetype = (doc_msg.get("mimetype") if is_document else None) or "application/octet-stream"
    embedded_document_b64 = msg.get("base64") if is_document and isinstance(msg.get("base64"), str) else None

    if not text and latitude is None and not is_audio and not is_document:
        return None

    return {
        "message_id": key.get("id"),
        "phone_number": phone_number,
        "display_name": (data.get("pushName") or "").strip() or None,
        "text": text,
        "latitude": latitude,
        "longitude": longitude,
        "location_name": location_name,
        "is_audio": is_audio,
        "audio_mimetype": audio_mimetype,
        "embedded_audio_b64": embedded_audio_b64,
        "is_document": is_document,
        "document_filename": document_filename,
        "document_mimetype": document_mimetype,
        "embedded_document_b64": embedded_document_b64,
        "raw_data": data,
    }


async def _process_webhook_in_background(parsed: dict[str, Any]) -> None:
    audio_base64: Optional[str] = parsed.get("embedded_audio_b64")
    audio_mimetype: Optional[str] = parsed.get("audio_mimetype")
    document_base64: Optional[str] = parsed.get("embedded_document_b64")
    document_filename: Optional[str] = parsed.get("document_filename")
    document_mimetype: Optional[str] = parsed.get("document_mimetype")

    if parsed.get("is_audio") and not audio_base64:
        audio_base64, downloaded_mime = await evolution_client.download_media_base64(parsed["raw_data"])
        if downloaded_mime:
            audio_mimetype = downloaded_mime
        if not audio_base64:
            await evolution_client.send_text(
                parsed["phone_number"],
                "Maaf, LAVA belum berhasil mengunduh pesan suara Anda. Silakan kirim ulang atau ketik pertanyaan Anda.",
            )
            return

    if parsed.get("is_audio") and audio_base64:
        try:
            _, safe_mime = validate_base64_audio_payload(audio_base64, mimetype=audio_mimetype or "audio/ogg")
            audio_mimetype = safe_mime
        except ValueError as exc:
            logger.warning("[WEBHOOK] Rejected audio media from %s: %s", parsed["phone_number"], exc)
            await evolution_client.send_text(
                parsed["phone_number"],
                f"Maaf, pesan suara tidak dapat diproses: {exc}",
            )
            return

    if parsed.get("is_document") and not document_base64:
        document_base64, dl_doc_mime = await evolution_client.download_media_base64(parsed["raw_data"])
        if dl_doc_mime:
            document_mimetype = dl_doc_mime
        if not document_base64:
            await evolution_client.send_text(
                parsed["phone_number"],
                "❌ Dokumen Gagal Diproses\n\n"
                "LAVA gagal mengunduh file dokumen dari WhatsApp Media API. Silakan kirim ulang dokumen Anda.",
            )
            return

    try:
        async with async_session() as db:
            processor = WhatsAppProcessor(db)
            await processor.process_incoming(
                phone_number=parsed["phone_number"],
                user_input=parsed["text"],
                display_name=parsed["display_name"],
                latitude=parsed["latitude"],
                longitude=parsed["longitude"],
                location_name=parsed["location_name"],
                audio_base64=audio_base64,
                audio_mimetype=audio_mimetype,
                document_base64=document_base64,
                document_filename=document_filename,
                document_mimetype=document_mimetype,
                message_id=parsed.get("message_id"),
                process_document_inline=False,
                deliver_via_whatsapp=True,
            )
    except Exception as exc:
        logger.exception("[WEBHOOK] Background WhatsApp processing failed: %s", exc)


@router.post("/evolution")
async def evolution_webhook(request: Request, background_tasks: BackgroundTasks):
    """Receive Evolution API v2 MESSAGES_UPSERT webhooks directly (fast 200 ACK + async processing)."""
    if settings.WEBHOOK_SECRET:
        provided = (
            request.headers.get("x-webhook-secret")
            or request.headers.get("apikey")
            or request.query_params.get("token")
            or ""
        ).strip()
        if not provided or not hmac.compare_digest(provided, settings.WEBHOOK_SECRET):
            raise HTTPException(status_code=401, detail="Webhook secret tidak valid.")

    try:
        payload = await request.json()
    except Exception:
        return {"status": "ignored", "reason": "invalid_json"}

    parsed = parse_evolution_payload(payload)
    if not parsed:
        return {"status": "ignored"}

    if _is_duplicate_message(parsed.get("message_id")):
        return {"status": "duplicate_ignored", "message_id": parsed.get("message_id")}

    background_tasks.add_task(_process_webhook_in_background, parsed)
    return {
        "status": "accepted",
        "phone_number": parsed["phone_number"],
        "is_audio": parsed["is_audio"],
        "is_document": parsed.get("is_document", False),
        "has_location": parsed["latitude"] is not None,
    }
