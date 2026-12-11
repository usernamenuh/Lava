"""SQLAlchemy models for WhatsApp Admin authentication, isolated login flow, and audit logging."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, String, Text

from db.session import Base


class WhatsAppAdminPendingLogin(Base):
    """Isolated transient state for WhatsApp /login wizard (never mixed with public chat history)."""

    __tablename__ = "whatsapp_admin_pending_logins"

    phone_number = Column(String(64), primary_key=True)
    step = Column(String(32), nullable=False, default="awaiting_email")
    email = Column(String(255), nullable=True)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class WhatsAppAdminAuthToken(Base):
    """One-time, expiring HTTPS verification link token for WhatsApp /login (raw token never stored)."""

    __tablename__ = "whatsapp_admin_auth_tokens"

    id = Column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()))
    token_hash = Column(String(64), nullable=False, unique=True, index=True)
    phone_number = Column(String(64), nullable=False, index=True)
    email = Column(String(255), nullable=False, index=True)
    used = Column(Boolean, nullable=False, default=False, index=True)
    expires_at = Column(DateTime, nullable=False, index=True)
    used_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class WhatsAppAdminSession(Base):
    """Verified admin session bound to a WhatsApp phone number with strict expiry and revocation."""

    __tablename__ = "whatsapp_admin_sessions"

    id = Column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()))
    phone_number = Column(String(64), nullable=False, index=True)
    admin_user_id = Column(
        String(64),
        ForeignKey("admin_users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    admin_email = Column(String(255), nullable=False)
    admin_name = Column(String(120), nullable=False)
    is_active = Column(Boolean, nullable=False, default=True, index=True)
    expires_at = Column(DateTime, nullable=False, index=True)
    revoked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    last_activity_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class AdminAuditLog(Base):
    """Immutable audit log of admin authentication and Knowledge Base document operations."""

    __tablename__ = "admin_audit_logs"

    id = Column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()))
    actor_email = Column(String(255), nullable=True, index=True)
    actor_id = Column(String(64), nullable=True)
    channel = Column(String(24), nullable=False, default="web", index=True)  # web | whatsapp
    phone_masked = Column(String(64), nullable=True)
    action = Column(String(64), nullable=False, index=True)
    target_id = Column(String(128), nullable=True)
    status = Column(String(24), nullable=False, default="success")  # success | failed | denied
    detail = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)
