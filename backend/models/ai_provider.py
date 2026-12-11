"""Database models for AI LLM provider configuration (encrypted keys) and usage/rate-limit telemetry."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, Integer, String, Text

from db.session import Base


class AiProviderConfig(Base):
    """Per-provider AI configuration and live rate-limit snapshot (Groq, Gemini, OpenRouter)."""

    __tablename__ = "ai_provider_configs"

    provider = Column(String(32), primary_key=True)  # groq | gemini | openrouter
    is_primary = Column(Boolean, nullable=False, default=False)
    is_enabled = Column(Boolean, nullable=False, default=True)

    model_name = Column(String(128), nullable=True)
    fallback_model = Column(String(128), nullable=True)

    # Encrypted at rest (authenticated encryption); raw API key is never returned by API.
    api_key_encrypted = Column(Text, nullable=True)
    api_key_hint = Column(String(32), nullable=True)

    # Latest health & provider rate-limit header snapshot
    last_status = Column(String(32), nullable=True)  # ok | rate_limited | auth_error | error
    last_error = Column(String(255), nullable=True)
    last_latency_ms = Column(Integer, nullable=True)
    last_used_at = Column(DateTime, nullable=True)
    last_tested_at = Column(DateTime, nullable=True)

    ratelimit_limit_requests = Column(Integer, nullable=True)
    ratelimit_remaining_requests = Column(Integer, nullable=True)
    ratelimit_reset_requests = Column(String(64), nullable=True)
    ratelimit_limit_tokens = Column(Integer, nullable=True)
    ratelimit_remaining_tokens = Column(Integer, nullable=True)
    ratelimit_reset_tokens = Column(String(64), nullable=True)

    updated_by = Column(String(160), nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class AiUsageLog(Base):
    """Telemetry log of every AI request (chat, Whisper STT, connection test) for quota monitoring."""

    __tablename__ = "ai_usage_logs"

    id = Column(String(64), primary_key=True)
    provider = Column(String(32), nullable=False, index=True)
    model = Column(String(128), nullable=False)
    operation = Column(String(32), nullable=False, default="chat")  # chat | whisper_stt | connection_test
    status = Column(String(32), nullable=False)  # success | rate_limited | auth_error | error
    http_status = Column(Integer, nullable=True)

    prompt_tokens = Column(Integer, nullable=False, default=0)
    completion_tokens = Column(Integer, nullable=False, default=0)
    total_tokens = Column(Integer, nullable=False, default=0)
    latency_ms = Column(Integer, nullable=True)
    error_message = Column(String(255), nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
