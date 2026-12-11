"""Multi-provider LLM client (Groq, Google Gemini, OpenRouter) with automatic fallback.

Reads effective runtime configuration from `ai_config_service` (PostgreSQL encrypted overrides
with `.env` fallback) and records every call's token usage, latency, and provider rate-limit
headers for the Admin Dashboard.
"""

from __future__ import annotations

import logging
import re
import time
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Optional, Sequence

import requests

from core.config import settings
from services.ai_config_service import (
    SUPPORTED_PROVIDERS,
    get_effective_primary_and_order,
    get_effective_provider_runtime,
    record_ai_usage,
)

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
    return get_effective_provider_runtime(provider, override_model=override_model)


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

    _, ordered = get_effective_primary_and_order()
    for prov in ordered:
        if prov in seen_providers:
            continue
        cfg = _provider_config(prov)
        if cfg:
            candidates.append(cfg)
            seen_providers.add(prov)
            if prov == "groq":
                seen_groq_models = {cfg["model"]}
                for extra_model in ("openai/gpt-oss-20b", cfg.get("fallback_model")):
                    if extra_model and extra_model not in seen_groq_models:
                        fb_cfg = _provider_config("groq", override_model=extra_model)
                        if fb_cfg:
                            candidates.append(fb_cfg)
                            seen_groq_models.add(extra_model)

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
    timeout_seconds: Optional[float] = None,
) -> Optional[str]:
    """Try providers within one retry budget; return None for the caller's grounded fallback."""
    budget = float(timeout_seconds if timeout_seconds is not None else getattr(settings, "LLM_TOTAL_TIMEOUT_SECONDS", 15.0))
    deadline = time.monotonic() + max(0.0, budget)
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
        model_name = cfg["model"]
        for attempt in range(max(1, max_retries)):
            remaining = deadline - time.monotonic()
            if remaining <= 0.05:
                logger.warning("[LLM] Response budget exhausted; using caller fallback.")
                return None
            started = time.perf_counter()
            try:
                payload = {
                    "model": model_name,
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
                # Reserve time for another provider instead of spending minutes retrying.
                attempt_budget = min(float(cfg["timeout"]), 8.0, remaining)
                connect_timeout = min(2.0, attempt_budget / 3)
                resp = requests.post(
                    cfg["url"],
                    headers=headers,
                    json=payload,
                    timeout=(connect_timeout, attempt_budget - connect_timeout),
                )
                latency_ms = int((time.perf_counter() - started) * 1000)

                if resp.status_code == 429:
                    record_ai_usage(
                        provider=provider,
                        model=model_name,
                        operation="chat",
                        status="rate_limited",
                        http_status=429,
                        latency_ms=latency_ms,
                        error_message="Rate limit tercapai (HTTP 429)",
                        response_headers=resp.headers,
                    )
                    logger.warning("[LLM] %s rate-limited (429), switching to next provider.", provider)
                    break

                if resp.status_code in (401, 403):
                    record_ai_usage(
                        provider=provider,
                        model=model_name,
                        operation="chat",
                        status="auth_error",
                        http_status=resp.status_code,
                        latency_ms=latency_ms,
                        error_message=f"Autentikasi ditolak (HTTP {resp.status_code})",
                        response_headers=resp.headers,
                    )
                    logger.warning("[LLM] %s auth failed (%s), switching to next provider.", provider, resp.status_code)
                    break

                resp.raise_for_status()
                data = resp.json()
                usage = data.get("usage") if isinstance(data, dict) else {}
                p_tok = int((usage or {}).get("prompt_tokens") or 0)
                c_tok = int((usage or {}).get("completion_tokens") or 0)
                t_tok = int((usage or {}).get("total_tokens") or (p_tok + c_tok))

                content = (data.get("choices") or [{}])[0].get("message", {}).get("content")
                if not isinstance(content, str) or not content.strip():
                    raise RuntimeError("Empty content from LLM")
                content = content.strip().replace("\u202f", " ").replace("\u00a0", " ")
                # Strip <think>...</think> blocks if reasoning model returns them
                content = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL | re.IGNORECASE).strip()
                if not content or re.search(r"</?think\b", content, flags=re.IGNORECASE):
                    raise RuntimeError("Incomplete reasoning output from LLM")
                lower = content.lower()
                if lower.startswith(rejected_prefixes) or "safety categories:" in lower:
                    raise RuntimeError("Model returned classifier/reasoning trace")

                record_ai_usage(
                    provider=provider,
                    model=model_name,
                    operation="chat",
                    status="success",
                    http_status=resp.status_code,
                    prompt_tokens=p_tok,
                    completion_tokens=c_tok,
                    total_tokens=t_tok,
                    latency_ms=latency_ms,
                    response_headers=resp.headers,
                )
                return content
            except Exception as exc:
                latency_ms = int((time.perf_counter() - started) * 1000)
                http_status = getattr(getattr(exc, "response", None), "status_code", None)
                resp_headers = getattr(getattr(exc, "response", None), "headers", None)
                record_ai_usage(
                    provider=provider,
                    model=model_name,
                    operation="chat",
                    status="error",
                    http_status=http_status,
                    latency_ms=latency_ms,
                    error_message=type(exc).__name__,
                    response_headers=resp_headers,
                )
                logger.warning(
                    "[LLM] %s (%s) attempt %s/%s failed: %s",
                    provider,
                    model_name,
                    attempt + 1,
                    max_retries,
                    type(exc).__name__,
                )
                # Invalid models/payloads, auth failures and unavailable hosts do not
                # improve by immediately repeating the identical request.
                if (http_status is not None and 400 <= http_status < 500) or isinstance(
                    exc, (requests.Timeout, requests.ConnectionError, ValueError, RuntimeError)
                ):
                    break
                if attempt < max_retries - 1:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0.25:
                        return None
                    time.sleep(min(0.25 * (attempt + 1), remaining))

    return None


def get_llm_status() -> dict:
    """Return non-secret overview of configured LLM providers for Admin Dashboard & /health."""
    primary, order = get_effective_primary_and_order()
    providers = {}
    for p in SUPPORTED_PROVIDERS:
        cfg = get_effective_provider_runtime(p)
        providers[p] = {
            "configured": bool(cfg),
            "model": cfg["model"] if cfg else None,
        }
    return {
        "primary_provider": primary,
        "fallback_order": order,
        "providers": providers,
    }
