"""Citizen disaster report & WhatsApp draft models for LAVA (/laporan workflow)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Column, DateTime, Float, String, Text

from db.session import Base


class CitizenReport(Base):
    """Submitted citizen disaster report created via WhatsApp `/laporan` and managed by Admin."""

    __tablename__ = "citizen_reports"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    reference_code = Column(String(32), unique=True, index=True, nullable=False)
    session_id = Column(String(180), index=True, nullable=False)
    phone_number = Column(String(64), index=True, nullable=False)
    reporter_name = Column(String(120), nullable=True)

    # volcano | landslide | earthquake | tsunami | other
    category = Column(String(32), index=True, nullable=False, default="other")
    title = Column(String(200), nullable=False)
    area = Column(String(255), nullable=False)
    regency = Column(String(120), nullable=True)
    province = Column(String(120), nullable=True)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    description = Column(Text, nullable=False)

    input_type = Column(String(20), nullable=False, default="text")
    language = Column(String(24), nullable=False, default="id")

    # Admin triage & follow-up workflow
    # new | in_progress | resolved | rejected
    status = Column(String(24), index=True, nullable=False, default="new")
    # low | normal | high | critical
    priority = Column(String(20), nullable=False, default="normal")
    admin_notes = Column(Text, nullable=True)
    handled_by = Column(String(120), nullable=True)
    handled_at = Column(DateTime, nullable=True)
    notified_reporter_at = Column(DateTime, nullable=True)

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class CitizenReportDraft(Base):
    """Persistent multi-step `/laporan` wizard state per WhatsApp session (no ALTER on whatsapp_sessions)."""

    __tablename__ = "citizen_report_drafts"

    session_id = Column(String(180), primary_key=True)
    phone_number = Column(String(64), index=True, nullable=False)
    # awaiting_category | awaiting_location | awaiting_description | awaiting_confirm
    step = Column(String(32), nullable=False, default="awaiting_category")

    category = Column(String(32), nullable=True)
    area = Column(String(255), nullable=True)
    regency = Column(String(120), nullable=True)
    province = Column(String(120), nullable=True)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    description = Column(Text, nullable=True)
    input_type = Column(String(20), nullable=False, default="text")

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
