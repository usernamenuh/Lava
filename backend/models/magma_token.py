"""Persisted MAGMA Stakeholder API bearer token.

Login to MAGMA is limited to 1 request per hour per credential, so the token is
stored server-side in PostgreSQL and reused across backend restarts.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Column, DateTime, String, Text

from db.session import Base


class MagmaApiToken(Base):
    __tablename__ = "magma_api_tokens"

    # One row per MAGMA credential (keyed by APP_ID).
    app_id = Column(String(128), primary_key=True)
    access_token = Column(Text, nullable=True)
    obtained_at = Column(DateTime, nullable=True)
    expires_at = Column(DateTime, nullable=True)
    last_login_attempt_at = Column(DateTime, nullable=True)
    last_login_status = Column(String(32), nullable=True)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
