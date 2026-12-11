"""Direct WhatsApp analysis & testing endpoint for LAVA (Swagger / curl / automated testing)."""

from __future__ import annotations

import re
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from core.security import require_admin_or_api_key
from db.session import get_db
from services.whatsapp_processor import WhatsAppProcessor
from services.whisper_transcriber import normalize_audio_mimetype, validate_base64_audio_payload

router = APIRouter()

_PHONE_ALLOWED_RE = re.compile(r"^[0-9A-Za-z@._:+-]{5,64}$")


class WhatsAppAnalyzeRequest(BaseModel):
    phone_number: str = Field(..., min_length=5, max_length=64)
    user_input: str = Field(default="", max_length=4000)
    display_name: Optional[str] = Field(default=None, max_length=120)
    latitude: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
    location_name: Optional[str] = Field(default=None, max_length=255)
    audio_base64: Optional[str] = Field(default=None, max_length=14_500_000)
    audio_mimetype: Optional[str] = Field(default=None, max_length=100)
    document_base64: Optional[str] = Field(default=None, max_length=15_000_000)
    document_filename: Optional[str] = Field(default=None, max_length=255)
    document_mimetype: Optional[str] = Field(default=None, max_length=120)
    message_id: Optional[str] = Field(default=None, max_length=128)
    process_document_inline: bool = True
    model: Optional[str] = Field(default=None, max_length=120)
    deliver_via_whatsapp: bool = False

    @field_validator("phone_number")
    @classmethod
    def _validate_phone(cls, value: str) -> str:
        cleaned = value.strip()
        if not _PHONE_ALLOWED_RE.fullmatch(cleaned):
            raise ValueError("Format phone_number tidak valid.")
        return cleaned

    @model_validator(mode="after")
    def _validate_coords_and_audio(self) -> "WhatsAppAnalyzeRequest":
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude dan longitude harus diisi bersamaan.")
        if self.audio_base64 and self.audio_base64.strip():
            _, safe_mime = validate_base64_audio_payload(
                self.audio_base64,
                mimetype=self.audio_mimetype or "audio/ogg",
            )
            self.audio_mimetype = safe_mime
        elif self.audio_mimetype:
            self.audio_mimetype = normalize_audio_mimetype(self.audio_mimetype)
        return self


@router.post("/analyze")
async def analyze_whatsapp_message(
    req: WhatsAppAnalyzeRequest,
    _auth: dict = Depends(require_admin_or_api_key),
    db: AsyncSession = Depends(get_db),
):
    """Synchronously process a WhatsApp message (text, voice base64, or Share Location) through LAVA."""
    if not req.phone_number or len(req.phone_number.strip()) < 5:
        raise HTTPException(status_code=400, detail="phone_number tidak valid")

    processor = WhatsAppProcessor(db)
    return await processor.process_incoming(
        phone_number=req.phone_number,
        user_input=req.user_input,
        display_name=req.display_name,
        latitude=req.latitude,
        longitude=req.longitude,
        location_name=req.location_name,
        audio_base64=req.audio_base64,
        audio_mimetype=req.audio_mimetype,
        document_base64=req.document_base64,
        document_filename=req.document_filename,
        document_mimetype=req.document_mimetype,
        message_id=req.message_id,
        process_document_inline=req.process_document_inline,
        model=req.model,
        deliver_via_whatsapp=req.deliver_via_whatsapp,
    )
