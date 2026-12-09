"""Consented user location subscriptions for automatic location-based disaster alerts."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, Float, String

from db.session import Base


class UserLocation(Base):
    __tablename__ = "user_locations"

    id = Column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()))
    phone_number = Column(String(64), unique=True, index=True, nullable=False)
    session_id = Column(String(180), index=True, nullable=False)
    display_name = Column(String(120), nullable=True)

    # Geographic coordinates & resolved Indonesian administrative locality
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    locality_name = Column(String(255), nullable=True)
    regency = Column(String(120), index=True, nullable=True)
    province = Column(String(120), index=True, nullable=True)

    # Explicit user consent & alert delivery preferences
    consent_given = Column(Boolean, nullable=False, default=False)
    consent_given_at = Column(DateTime, nullable=True)
    alert_active = Column(Boolean, nullable=False, default=True)
    alert_radius_km = Column(Float, nullable=False, default=50.0)
    preferred_language = Column(String(24), nullable=False, default="id")
    voice_alert_enabled = Column(Boolean, nullable=False, default=False)

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
