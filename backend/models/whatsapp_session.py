"""WhatsApp conversation session state model for LAVA."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, Float, JSON, String, Text

from db.session import Base


class WhatsAppSession(Base):
    __tablename__ = "whatsapp_sessions"

    session_id = Column(String(180), primary_key=True)
    phone_number = Column(String(64), index=True, nullable=False)
    display_name = Column(String(120), nullable=True)

    # Voice & Accessibility preferences
    voice_mode = Column(Boolean, nullable=False, default=False)
    auto_voice_on_audio = Column(Boolean, nullable=False, default=True)

    # Regional Indonesian language preferences ("auto", "id", "jv", "su", "ban", "min", "mad", "bug", "bbc", ...)
    preferred_language = Column(String(24), nullable=False, default="auto")
    last_detected_language = Column(String(24), nullable=False, default="id")

    # Location consent state machine
    awaiting_location_consent = Column(Boolean, nullable=False, default=False)
    pending_lat = Column(Float, nullable=True)
    pending_lon = Column(Float, nullable=True)
    pending_locality = Column(String(255), nullable=True)
    pending_regency = Column(String(120), nullable=True)
    pending_province = Column(String(120), nullable=True)

    # Conversational follow-up continuity
    pending_follow_up = Column(Text, nullable=True)
    recent_follow_ups = Column(JSON, nullable=False, default=list)

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
