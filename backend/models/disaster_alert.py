"""Models for proactive disaster alerts, delivery tracking, and volcano status snapshots."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, JSON, String, Text, UniqueConstraint

from db.session import Base


class DisasterAlert(Base):
    __tablename__ = "disaster_alerts"

    id = Column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()))
    external_event_id = Column(String(180), unique=True, index=True, nullable=False)
    disaster_type = Column(String(48), index=True, nullable=False)  # volcano_eruption, volcano_status, earthquake, ground_movement, manual
    title = Column(String(255), nullable=False)
    severity = Column(String(32), nullable=False, default="warning")  # info, advisory, warning, critical
    summary = Column(Text, nullable=False)
    recommendation = Column(Text, nullable=True)

    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    radius_km = Column(Float, nullable=False, default=50.0)
    affected_regency = Column(String(120), nullable=True)
    affected_province = Column(String(120), nullable=True)
    volcano_code = Column(String(16), nullable=True)
    volcano_name = Column(String(120), nullable=True)

    source = Column(String(64), nullable=False, default="MAGMA ESDM")
    is_simulation = Column(Boolean, nullable=False, default=False)
    raw_payload = Column(JSON, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)


class AlertDelivery(Base):
    __tablename__ = "alert_deliveries"
    __table_args__ = (
        UniqueConstraint("alert_id", "phone_number", name="uq_alert_delivery_alert_phone"),
    )

    id = Column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()))
    alert_id = Column(String(64), ForeignKey("disaster_alerts.id", ondelete="CASCADE"), index=True, nullable=False)
    user_location_id = Column(String(64), ForeignKey("user_locations.id", ondelete="SET NULL"), nullable=True)
    phone_number = Column(String(64), index=True, nullable=False)
    distance_km = Column(Float, nullable=True)
    match_reason = Column(String(64), nullable=False, default="radius")  # radius, regency, province, broadcast
    language_used = Column(String(24), nullable=False, default="id")
    message_sent = Column(Text, nullable=False)
    voice_sent = Column(Boolean, nullable=False, default=False)
    status = Column(String(24), nullable=False, default="sent")  # sent, failed, dry_run
    error_message = Column(Text, nullable=True)
    sent_at = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)


class VolcanoStatusSnapshot(Base):
    __tablename__ = "volcano_status_snapshots"

    volcano_code = Column(String(16), primary_key=True)
    volcano_name = Column(String(120), nullable=False)
    status_level = Column(Integer, nullable=False, default=1)
    province = Column(String(120), nullable=True)
    regency = Column(String(120), nullable=True)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
