"""Direct WhatsApp analysis & testing endpoint for LAVA (Swagger / curl / automated testing)."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from core.security import require_admin_or_api_key
from db.session import get_db
from services.whatsapp_processor import WhatsAppProcessor

router = APIRouter()


class WhatsAppAnalyzeRequest(BaseModel):
    phone_number: str
    user_input: str = ""
    display_name: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    location_name: Optional[str] = None
    audio_base64: Optional[str] = None
    audio_mimetype: Optional[str] = None
    model: Optional[str] = None
    deliver_via_whatsapp: bool = False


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
        model=req.model,
        deliver_via_whatsapp=req.deliver_via_whatsapp,
    )
