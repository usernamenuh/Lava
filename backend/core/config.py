"""Centralized configuration for LAVA Backend."""

from __future__ import annotations

import os
import secrets
from pathlib import Path
from dotenv import load_dotenv

# Load backend/.env if present
_ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(_ENV_PATH, override=False)


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


class Settings:
    APP_NAME: str = os.getenv("APP_NAME", "LAVA - Asisten Kebencanaan Geologi PVMBG")
    APP_ENV: str = os.getenv("APP_ENV", "development")

    # Database (configured via environment variables; local SQLite fallback avoids hardcoded credentials)
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./lava_local.db")
    SYNC_DATABASE_URL: str = os.getenv("SYNC_DATABASE_URL", "sqlite:///./lava_local.db")

    # MAGMA Indonesia Stakeholder API
    MAGMA_BASE_URL: str = os.getenv("BASE_URL", "https://vsi.esdm.go.id/data").strip().rstrip("/")
    MAGMA_APP_ID: str = os.getenv("APP_ID", "").strip()
    MAGMA_SECRET_KEY: str = os.getenv("SECRET_KEY", "").strip()
    # Opsional: jika tim sudah memiliki Bearer token aktif (mis. dari Postman), bisa di-seed ke DB tanpa login ulang.
    MAGMA_API_TOKEN: str = os.getenv("MAGMA_API_TOKEN", "").strip()
    # Login MAGMA dibatasi 1x per jam per kredensial; token disimpan di DB dan dipakai ulang.
    MAGMA_LOGIN_COOLDOWN_SECONDS: int = int(os.getenv("MAGMA_LOGIN_COOLDOWN_SECONDS", "3600"))
    # Kredensial hackathon berlaku sampai 14 Desember 2026 07.00 WIB (= 00.00 UTC).
    MAGMA_CREDENTIAL_EXPIRES_AT: str = os.getenv("MAGMA_CREDENTIAL_EXPIRES_AT", "2026-12-14T00:00:00").strip()

    # Multi-Provider LLM
    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "groq").strip().lower()
    LLM_FALLBACK_ORDER: str = os.getenv("LLM_FALLBACK_ORDER", "groq,gemini,openrouter")
    LLM_TOTAL_TIMEOUT_SECONDS: float = float(os.getenv("LLM_TOTAL_TIMEOUT_SECONDS", "15"))
    CHAT_QUERY_TIMEOUT_SECONDS: float = float(os.getenv("CHAT_QUERY_TIMEOUT_SECONDS", "35"))
    REGIONAL_DEEP_TRANSLATOR_FALLBACK: bool = _as_bool(
        os.getenv("REGIONAL_DEEP_TRANSLATOR_FALLBACK"), False
    )

    GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "").strip()
    GROQ_MODEL: str = os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b").strip()
    GROQ_FALLBACK_MODEL: str = os.getenv("GROQ_FALLBACK_MODEL", "openai/gpt-oss-120b").strip()
    GROQ_WHISPER_MODEL: str = os.getenv("GROQ_WHISPER_MODEL", "whisper-large-v3").strip()
    GROQ_TIMEOUT_SECONDS: float = float(os.getenv("GROQ_TIMEOUT_SECONDS", "30"))

    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
    GEMINI_TIMEOUT_SECONDS: float = float(os.getenv("GEMINI_TIMEOUT_SECONDS", "30"))

    OPENROUTER_API_KEY: str = os.getenv("OPENROUTER_API_KEY", "").strip()
    OPENROUTER_MODEL: str = os.getenv("OPENROUTER_MODEL", "openrouter/free").strip()
    OPENROUTER_SITE_URL: str = os.getenv("OPENROUTER_SITE_URL", "http://localhost:8005").strip()
    OPENROUTER_APP_NAME: str = os.getenv("OPENROUTER_APP_NAME", "LAVA PVMBG").strip()
    OPENROUTER_TIMEOUT_SECONDS: float = float(os.getenv("OPENROUTER_TIMEOUT_SECONDS", "30"))

    # Evolution API (Direct WhatsApp Gateway)
    EVOLUTION_API_URL: str = os.getenv("EVOLUTION_API_URL", "http://localhost:8085").strip().rstrip("/")
    EVOLUTION_API_KEY: str = os.getenv("EVOLUTION_API_KEY", "").strip()
    EVOLUTION_INSTANCE: str = os.getenv("EVOLUTION_INSTANCE", "lava-assistant").strip()
    WEBHOOK_CALLBACK_URL: str = os.getenv(
        "WEBHOOK_CALLBACK_URL",
        "http://lava-backend:8000/api/v1/webhook/evolution",
    ).strip()
    WEBHOOK_SECRET: str = os.getenv("WEBHOOK_SECRET", "").strip()
    WHATSAPP_IGNORE_GROUPS: bool = _as_bool(os.getenv("WHATSAPP_IGNORE_GROUPS"), True)

    # Voice & Accessibility (+ Upload Security Limits)
    TTS_DEFAULT_VOICE: str = os.getenv("TTS_DEFAULT_VOICE", "id-ID-GadisNeural").strip()
    TTS_MALE_VOICE: str = os.getenv("TTS_MALE_VOICE", "id-ID-ArdiNeural").strip()
    AUTO_VOICE_REPLY_ON_AUDIO: bool = _as_bool(os.getenv("AUTO_VOICE_REPLY_ON_AUDIO"), True)
    MAX_AUDIO_UPLOAD_BYTES: int = int(os.getenv("MAX_AUDIO_UPLOAD_BYTES", str(10 * 1024 * 1024)))

    # RAG Knowledge Base & WhatsApp Admin Auth
    RAG_STORAGE_DIR: str = os.getenv("RAG_STORAGE_DIR", "./storage/rag_documents").strip()
    MAX_DOCUMENT_UPLOAD_BYTES: int = int(os.getenv("MAX_DOCUMENT_UPLOAD_BYTES", str(10 * 1024 * 1024)))
    RAG_CHUNK_SIZE_CHARS: int = int(os.getenv("RAG_CHUNK_SIZE_CHARS", "900"))
    RAG_CHUNK_OVERLAP_CHARS: int = int(os.getenv("RAG_CHUNK_OVERLAP_CHARS", "150"))
    RAG_TOP_K: int = int(os.getenv("RAG_TOP_K", "4"))
    RAG_MIN_SCORE: float = float(os.getenv("RAG_MIN_SCORE", "0.24"))
    RAG_EMBEDDING_PROVIDER: str = os.getenv("RAG_EMBEDDING_PROVIDER", "local").strip().lower()
    RAG_EMBEDDING_MODEL: str = os.getenv("RAG_EMBEDDING_MODEL", "lava-multilingual-hash-384").strip()
    RAG_JOB_TIMEOUT_SECONDS: int = int(os.getenv("RAG_JOB_TIMEOUT_SECONDS", "120"))
    PUBLIC_DASHBOARD_URL: str = os.getenv("PUBLIC_DASHBOARD_URL", "http://127.0.0.1:5175").strip().rstrip("/")
    WHATSAPP_AUTH_LINK_TTL_MINUTES: int = int(os.getenv("WHATSAPP_AUTH_LINK_TTL_MINUTES", "10"))
    WHATSAPP_ADMIN_SESSION_MINUTES: int = int(os.getenv("WHATSAPP_ADMIN_SESSION_MINUTES", "480"))

    # Proactive Location-Based Alert Monitor
    ALERT_MONITOR_ENABLED: bool = _as_bool(os.getenv("ALERT_MONITOR_ENABLED"), True)
    ALERT_POLL_INTERVAL_SECONDS: int = int(os.getenv("ALERT_POLL_INTERVAL_SECONDS", "120"))
    DEFAULT_VOLCANO_ALERT_RADIUS_KM: float = float(os.getenv("DEFAULT_VOLCANO_ALERT_RADIUS_KM", "50"))
    DEFAULT_EARTHQUAKE_ALERT_RADIUS_KM: float = float(os.getenv("DEFAULT_EARTHQUAKE_ALERT_RADIUS_KM", "150"))
    DEFAULT_EARTHQUAKE_MIN_MAGNITUDE: float = float(os.getenv("DEFAULT_EARTHQUAKE_MIN_MAGNITUDE", "5.0"))
    DEFAULT_LANDSLIDE_ALERT_RADIUS_KM: float = float(os.getenv("DEFAULT_LANDSLIDE_ALERT_RADIUS_KM", "40"))

    # Security & Admin Dashboard Auth (zero hardcoded secrets/passwords in source code)
    CORS_ALLOW_ORIGINS: str = os.getenv(
        "CORS_ALLOW_ORIGINS",
        "http://localhost:5175,http://127.0.0.1:5175",
    ).strip()
    MS_KEY: str = os.getenv("MS_KEY", "").strip()
    JWT_SECRET_KEY: str = os.getenv("JWT_SECRET_KEY", "").strip() or secrets.token_urlsafe(32)
    JWT_ALGORITHM: str = os.getenv("JWT_ALGORITHM", "HS256").strip()
    JWT_EXPIRATION_MINUTES: int = int(os.getenv("JWT_EXPIRATION_MINUTES", "480"))
    AUTH_LOGIN_MAX_ATTEMPTS: int = int(os.getenv("AUTH_LOGIN_MAX_ATTEMPTS", "10"))
    AUTH_LOGIN_WINDOW_SECONDS: int = int(os.getenv("AUTH_LOGIN_WINDOW_SECONDS", "300"))

    DEFAULT_ADMIN_NAME: str = os.getenv("DEFAULT_ADMIN_NAME", "Admin PVMBG").strip()
    DEFAULT_ADMIN_EMAIL: str = os.getenv("DEFAULT_ADMIN_EMAIL", "").strip()
    DEFAULT_ADMIN_PASSWORD: str = os.getenv("DEFAULT_ADMIN_PASSWORD", "").strip()

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ALLOW_ORIGINS.split(",") if origin.strip()]

    @property
    def llm_provider_order(self) -> list[str]:
        providers = [p.strip().lower() for p in self.LLM_FALLBACK_ORDER.split(",") if p.strip()]
        primary = self.LLM_PROVIDER.lower()
        ordered: list[str] = []
        if primary:
            ordered.append(primary)
        for p in providers:
            if p not in ordered:
                ordered.append(p)
        return ordered or ["groq", "gemini", "openrouter"]


settings = Settings()
