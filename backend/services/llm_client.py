"""Multi-provider LLM client (Groq, Google Gemini, OpenRouter) with automatic fallback.

Switch providers purely through `.env` (`LLM_PROVIDER`, `LLM_FALLBACK_ORDER`)
or pass an explicit `model` prefix like `groq:...`, `gemini:...`, or `openrouter:...`.
"""

from __future__ import annotations

import logging
import time
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Optional, Sequence

import requests

from core.config import settings

logger = logging.getLogger(__name__)

SELECTED_CHAT_MODEL: ContextVar[Optional[str]] = ContextVar("selected_chat_model", default=None)


@dataclass
class LLMMessage:
    role: str
    content: str


def set_chat_model(model: Optional[str]):
    return SELECTED_CHAT_MODEL.set(model)


def reset_chat_model(token) -> None:
    SELECTED_CHAT_MODEL.reset(token)


def run_with_chat_model(model: Optional[str], function, *args, **kwargs):
    token = set_chat_model(model)
    try:
        return function(*args, **kwargs)
    finally:
        reset_chat_model(token)


def _provider_config(provider: str, override_model: Optional[str] = None) -> Optional[dict]:
    p = provider.strip().lower()
    if p == "groq":
        if not settings.GROQ_API_KEY:
            return None
        return {
            "provider": "groq",
            "url": "https://api.groq.com/openai/v1/chat/completions",
            "api_key": settings.GROQ_API_KEY,
            "model": override_model or settings.GROQ_MODEL,
            "timeout": settings.GROQ_TIMEOUT_SECONDS,
            "headers": {},
            "extra_payload": {},
        }
    if p == "gemini":
        if not settings.GEMINI_API_KEY:
            return None
        return {
            "provider": "gemini",
            "url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
            "api_key": settings.GEMINI_API_KEY,
            "model": override_model or settings.GEMINI_MODEL,
            "timeout": settings.GEMINI_TIMEOUT_SECONDS,
            "headers": {},
            "extra_payload": {},
        }
    if p == "openrouter":
        if not settings.OPENROUTER_API_KEY:
            return None
        return {
            "provider": "openrouter",
            "url": "https://openrouter.ai/api/v1/chat/completions",
            "api_key": settings.OPENROUTER_API_KEY,
            "model": override_model or settings.OPENROUTER_MODEL,
            "timeout": settings.OPENROUTER_TIMEOUT_SECONDS,
            "headers": {
                "HTTP-Referer": settings.OPENROUTER_SITE_URL,
                "X-OpenRouter-Title": settings.OPENROUTER_APP_NAME,
            },
            "extra_payload": {"reasoning": {"exclude": True}},
        }
    return None


def _resolve_candidates(model: Optional[str] = None) -> list[dict]:
    selected = (SELECTED_CHAT_MODEL.get() or model or "").strip()
    candidates: list[dict] = []
    seen_providers: set[str] = set()

    if selected and ":" in selected:
        prefix, model_name = selected.split(":", 1)
        cfg = _provider_config(prefix, override_model=model_name.strip() or None)
        if cfg:
            candidates.append(cfg)
            seen_providers.add(cfg["provider"])

    for prov in settings.llm_provider_order:
        if prov in seen_providers:
            continue
        cfg = _provider_config(prov)
        if cfg:
            candidates.append(cfg)
            seen_providers.add(prov)
            if prov == "groq" and settings.GROQ_FALLBACK_MODEL and settings.GROQ_FALLBACK_MODEL != cfg["model"]:
                fb_cfg = _provider_config("groq", override_model=settings.GROQ_FALLBACK_MODEL)
                if fb_cfg:
                    candidates.append(fb_cfg)

    return candidates


def _normalize_messages(messages: Sequence[LLMMessage | dict]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for m in messages:
        if isinstance(m, dict):
            out.append({"role": str(m["role"]), "content": str(m["content"])})
        else:
            out.append({"role": str(m.role), "content": str(m.content)})
    return out


def model_chat(
    messages: Sequence[LLMMessage | dict],
    model: Optional[str] = None,
    temperature: float = 0.2,
    max_tokens: int = 1200,
    max_retries: int = 2,
) -> Optional[str]:
    """Call configured LLM provider with seamless fallback across providers."""
    candidates = _resolve_candidates(model)
    if not candidates:
        logger.warning("[LLM] No LLM provider API key configured (checked GROQ/GEMINI/OPENROUTER).")
        return None

    normalized_msgs = _normalize_messages(messages)
    rejected_prefixes = (
        "user safety:",
        "assistant safety:",
        "here's a thinking process:",
        "here is a thinking process:",
    )

    for cfg in candidates:
        provider = cfg["provider"]
        for attempt in range(max_retries):
            try:
                payload = {
                    "model": cfg["model"],
                    "messages": normalized_msgs,
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                    **cfg["extra_payload"],
                }
                headers = {
                    "Authorization": f"Bearer {cfg['api_key']}",
                    "Content-Type": "application/json",
                    **cfg["headers"],
                }
                resp = requests.post(
                    cfg["url"],
                    headers=headers,
                    json=payload,
                    timeout=cfg["timeout"],
                )
                if resp.status_code == 429:
                    logger.warning("[LLM] %s rate-limited (429), switching to next provider.", provider)
                    break
                resp.raise_for_status()
                data = resp.json()
                content = (data.get("choices") or [{}])[0].get("message", {}).get("content")
                if not isinstance(content, str) or not content.strip():
                    raise RuntimeError("Empty content from LLM")
                content = content.strip()
                # Strip <think>...</think> blocks if reasoning model returns them
                if "<think>" in content and "</think>" in content:
                    content = content.split("</think>", 1)[1].strip()
                lower = content.lower()
                if lower.startswith(rejected_prefixes) or "safety categories:" in lower:
                    raise RuntimeError("Model returned classifier/reasoning trace")
                return content
            except Exception as exc:
                logger.warning(
                    "[LLM] %s (%s) attempt %s/%s failed: %s",
                    provider,
                    cfg["model"],
                    attempt + 1,
                    max_retries,
                    exc,
                )
                if attempt < max_retries - 1:
                    time.sleep(1.0 * (attempt + 1))

    return None


def get_llm_status() -> dict:
    """Return non-secret overview of configured LLM providers for Admin Dashboard."""
    return {
        "primary_provider": settings.LLM_PROVIDER,
        "fallback_order": settings.llm_provider_order,
        "providers": {
            "groq": {"configured": bool(settings.GROQ_API_KEY), "model": settings.GROQ_MODEL},
            "gemini": {"configured": bool(settings.GEMINI_API_KEY), "model": settings.GEMINI_MODEL},
            "openrouter": {"configured": bool(settings.OPENROUTER_API_KEY), "model": settings.OPENROUTER_MODEL},
        },
    }
