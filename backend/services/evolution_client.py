"""Direct Evolution API v2 WhatsApp client (no n8n required)."""

from __future__ import annotations

import base64
import logging
from typing import Any, Optional

import httpx

from core.config import settings

logger = logging.getLogger(__name__)


def clean_phone_number(number: str) -> str:
    """Normalize WhatsApp JID/phone string to digits-only identifier."""
    clean = (number or "").strip()
    clean = clean.removeprefix("whatsapp-")
    clean = clean.replace("@s.whatsapp.net", "").replace("@lid", "").replace("@c.us", "")
    if ":" in clean:
        clean = clean.split(":", 1)[0]
    return clean.strip()


class EvolutionClient:
    """Async HTTP client wrapping Evolution API v2 endpoints."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        instance: Optional[str] = None,
    ):
        self.base_url = (base_url or settings.EVOLUTION_API_URL).rstrip("/")
        self.api_key = api_key or settings.EVOLUTION_API_KEY
        self.instance = instance or settings.EVOLUTION_INSTANCE

    @property
    def _headers(self) -> dict[str, str]:
        return {
            "apikey": self.api_key,
            "Content-Type": "application/json",
        }

    async def send_text(self, number: str, text: str, delay: int = 300) -> dict[str, Any]:
        clean_num = clean_phone_number(number)
        if not clean_num or not (text or "").strip():
            return {"ok": False, "error": "Empty number or text"}

        url = f"{self.base_url}/message/sendText/{self.instance}"
        payload = {"number": clean_num, "text": text, "delay": delay}
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(url, headers=self._headers, json=payload)
                if resp.status_code in (200, 201):
                    return {"ok": True, "status": resp.status_code, "data": resp.json()}
                return {"ok": False, "status": resp.status_code, "error": resp.text[:300]}
        except Exception as exc:
            logger.error("[EVOLUTION] send_text failed to %s: %s", clean_num, exc)
            return {"ok": False, "error": str(exc)}

    async def send_voice_note(
        self,
        number: str,
        audio_bytes: bytes,
        delay: int = 500,
    ) -> dict[str, Any]:
        clean_num = clean_phone_number(number)
        if not clean_num or not audio_bytes:
            return {"ok": False, "error": "Empty number or audio"}

        url = f"{self.base_url}/message/sendWhatsAppAudio/{self.instance}"
        payload = {
            "number": clean_num,
            "audio": base64.b64encode(audio_bytes).decode("utf-8"),
            "delay": delay,
            "encoding": True,
        }
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(url, headers=self._headers, json=payload)
                if resp.status_code in (200, 201):
                    return {"ok": True, "status": resp.status_code}
                return {"ok": False, "status": resp.status_code, "error": resp.text[:300]}
        except Exception as exc:
            logger.error("[EVOLUTION] send_voice_note failed to %s: %s", clean_num, exc)
            return {"ok": False, "error": str(exc)}

    async def send_presence(self, number: str, presence: str = "composing", delay: int = 1200) -> None:
        """Show typing/recording indicator in WhatsApp for better UX."""
        clean_num = clean_phone_number(number)
        if not clean_num:
            return
        url = f"{self.base_url}/chat/sendPresence/{self.instance}"
        payload = {"number": clean_num, "presence": presence, "delay": delay}
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                await client.post(url, headers=self._headers, json=payload)
        except Exception:
            pass

    async def download_media_base64(self, message_data: dict[str, Any]) -> tuple[Optional[str], Optional[str]]:
        """Fetch decrypted media base64 & mimetype directly from Evolution API."""
        url = f"{self.base_url}/chat/getBase64FromMediaMessage/{self.instance}"
        payload = {"message": message_data, "convertToMp4": False}
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(url, headers=self._headers, json=payload)
                resp.raise_for_status()
                body = resp.json()
                return body.get("base64"), body.get("mimetype")
        except Exception as exc:
            logger.error("[EVOLUTION] download_media_base64 failed: %s", exc)
            return None, None

    async def get_connection_state(self) -> dict[str, Any]:
        url = f"{self.base_url}/instance/connectionState/{self.instance}"
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(url, headers=self._headers)
                if resp.status_code == 200:
                    return {"ok": True, "instance": self.instance, "data": resp.json()}
                return {"ok": False, "instance": self.instance, "status": resp.status_code, "error": resp.text[:300]}
        except Exception as exc:
            return {"ok": False, "instance": self.instance, "error": str(exc)}

    async def configure_webhook(self, callback_url: Optional[str] = None) -> dict[str, Any]:
        """Set Evolution API MESSAGES_UPSERT webhook to point directly at LAVA FastAPI backend."""
        target = callback_url or settings.WEBHOOK_CALLBACK_URL
        url = f"{self.base_url}/webhook/set/{self.instance}"
        payload = {
            "webhook": {
                "enabled": True,
                "url": target,
                "byEvents": False,
                "base64": False,
                "events": ["MESSAGES_UPSERT"],
            }
        }
        if settings.WEBHOOK_SECRET:
            payload["webhook"]["headers"] = {"x-webhook-secret": settings.WEBHOOK_SECRET}
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(url, headers=self._headers, json=payload)
                if resp.status_code in (200, 201):
                    data = resp.json()
                    if isinstance(data, dict):
                        data.pop("headers", None)
                        if isinstance(data.get("webhook"), dict):
                            data["webhook"].pop("headers", None)
                    return {"ok": True, "webhook_url": target, "data": data}
                return {"ok": False, "status": resp.status_code, "error": "Evolution menolak konfigurasi webhook."}
        except Exception as exc:
            return {"ok": False, "error": type(exc).__name__}


evolution_client = EvolutionClient()
