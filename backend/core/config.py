"""Centralized configuration for LAVA Backend."""

from __future__ import annotations

import os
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

    # Database
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        "postgresql+asyncpg://lava_user:lava_password@localhost:5435/lava_db",
    )
    SYNC_DATABASE_URL: str = os.getenv(
        "SYNC_DATABASE_URL",
        "postgresql+psycopg2://lava_user:lava_password@localhost:5435/lava_db",
    )

    # MAGMA Indonesia Stakeholder API
    MAGMA_BASE_URL: str = os.getenv("BASE_URL", "https://vsi.esdm.go.id/data").strip().rstrip("/")
    MAGMA_APP_ID: str = os.getenv("APP_ID", "").strip()
    MAGMA_SECRET_KEY: str = os.getenv("SECRET_KEY", "").strip()

    # Multi-Provider LLM
    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "groq").strip().lower()
    LLM_FALLBACK_ORDER: str = os.getenv("LLM_FALLBACK_ORDER", "groq,gemini,openrouter")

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
    EVOLUTION_API_KEY: str = os.getenv("EVOLUTION_API_KEY", "lava-hackathon-evolution-key").strip()
    EVOLUTION_INSTANCE: str = os.getenv("EVOLUTION_INSTANCE", "lava-assistant").strip()
    WEBHOOK_CALLBACK_URL: str = os.getenv(
        "WEBHOOK_CALLBACK_URL",
        "http://lava-backend:8000/api/v1/webhook/evolution",
    ).strip()
    WHATSAPP_IGNORE_GROUPS: bool = _as_bool(os.getenv("WHATSAPP_IGNORE_GROUPS"), True)

    # Voice & Accessibility
    TTS_DEFAULT_VOICE: str = os.getenv("TTS_DEFAULT_VOICE", "id-ID-GadisNeural").strip()
    TTS_MALE_VOICE: str = os.getenv("TTS_MALE_VOICE", "id-ID-ArdiNeural").strip()
    AUTO_VOICE_REPLY_ON_AUDIO: bool = _as_bool(os.getenv("AUTO_VOICE_REPLY_ON_AUDIO"), True)

    # Proactive Location-Based Alert Monitor
    ALERT_MONITOR_ENABLED: bool = _as_bool(os.getenv("ALERT_MONITOR_ENABLED"), True)
    ALERT_POLL_INTERVAL_SECONDS: int = int(os.getenv("ALERT_POLL_INTERVAL_SECONDS", "120"))
    DEFAULT_VOLCANO_ALERT_RADIUS_KM: float = float(os.getenv("DEFAULT_VOLCANO_ALERT_RADIUS_KM", "50"))
    DEFAULT_EARTHQUAKE_ALERT_RADIUS_KM: float = float(os.getenv("DEFAULT_EARTHQUAKE_ALERT_RADIUS_KM", "150"))
    DEFAULT_EARTHQUAKE_MIN_MAGNITUDE: float = float(os.getenv("DEFAULT_EARTHQUAKE_MIN_MAGNITUDE", "5.0"))
    DEFAULT_LANDSLIDE_ALERT_RADIUS_KM: float = float(os.getenv("DEFAULT_LANDSLIDE_ALERT_RADIUS_KM", "40"))

    # Security & Admin Dashboard Auth
    MS_KEY: str = os.getenv("MS_KEY", "lava-dev-api-key-change-me").strip()
    JWT_SECRET_KEY: str = os.getenv("JWT_SECRET_KEY", "lava-pvmbg-hackathon-jwt-secret-key-2026-change-me").strip()
    JWT_ALGORITHM: str = os.getenv("JWT_ALGORITHM", "HS256").strip()
    JWT_EXPIRATION_MINUTES: int = int(os.getenv("JWT_EXPIRATION_MINUTES", "480"))

    DEFAULT_ADMIN_NAME: str = os.getenv("DEFAULT_ADMIN_NAME", "Admin PVMBG").strip()
    DEFAULT_ADMIN_EMAIL: str = os.getenv("DEFAULT_ADMIN_EMAIL", "admin@lava.pvmbg.go.id").strip()
    DEFAULT_ADMIN_PASSWORD: str = os.getenv("DEFAULT_ADMIN_PASSWORD", "lavaadmin123").strip()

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
