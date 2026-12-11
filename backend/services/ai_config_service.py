"""AI LLM Provider configuration (encrypted API keys), live rate-limit tracking, and usage monitoring.

Allows administrators to:
- Monitor API request counts, token usage, 429 rate-limit hits, latency, and remaining quota
  parsed directly from provider HTTP rate-limit headers (Groq / OpenAI-compatible headers).
- Add or rotate API keys securely (write-only, encrypted at rest in PostgreSQL; raw keys are
  never returned by any endpoint or written to logs).
- Switch primary provider / active model and validate live connectivity before saving.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import secrets
import threading
import time
import uuid
from datetime import datetime, timedelta
from typing import Any, Mapping, Optional

import requests
from sqlalchemy import desc, func, select

from core.config import settings

logger = logging.getLogger(__name__)

SUPPORTED_PROVIDERS = ("groq", "gemini", "openrouter")

PROVIDER_METADATA: dict[str, dict[str, Any]] = {
    "groq": {
        "label": "Groq Cloud",
        "url": "https://api.groq.com/openai/v1/chat/completions",
        "default_models": [
            "qwen/qwen3.8-27b",
            "openai/gpt-oss-20b",
            "openai/gpt-oss-120b",
            "llama-3.3-70b-versatile",
            "llama-3.1-8b-instant",
        ],
    },
    "gemini": {
        "label": "Google Gemini",
        "url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        "default_models": [
            "gemini-2.5-flash",
            "gemini-2.5-pro",
            "gemini-2.0-flash",
        ],
    },
    "openrouter": {
        "label": "OpenRouter",
        "url": "https://openrouter.ai/api/v1/chat/completions",
        "default_models": [
            "openrouter/free",
            "google/gemini-2.5-flash",
            "meta-llama/llama-3.3-70b-instruct",
        ],
    },
}

_CACHE_LOCK = threading.RLock()
_CONFIG_CACHE: dict[str, dict[str, Any]] = {}
_CACHE_TS: Optional[float] = None
_CACHE_TTL_SECONDS = 15.0


# ---------------------------------------------------------------------------
# Authenticated symmetric encryption for API keys at rest (stdlib only)
# ---------------------------------------------------------------------------

def _derive_keys() -> tuple[bytes, bytes]:
    master = (settings.JWT_SECRET_KEY or "lava-fallback-key").encode("utf-8")
    enc_key = hashlib.sha256(b"lava-ai-enc-v1:" + master).digest()
    mac_key = hashlib.sha256(b"lava-ai-mac-v1:" + master).digest()
    return enc_key, mac_key


def _keystream(enc_key: bytes, nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        block = hashlib.sha256(enc_key + nonce + counter.to_bytes(4, "big")).digest()
        out.extend(block)
        counter += 1
    return bytes(out[:length])


def encrypt_secret(plaintext: str) -> str:
    raw = plaintext.encode("utf-8")
    enc_key, mac_key = _derive_keys()
    nonce = secrets.token_bytes(16)
    ks = _keystream(enc_key, nonce, len(raw))
    ct = bytes(a ^ b for a, b in zip(raw, ks))
    tag = hmac.new(mac_key, b"enc1:" + nonce + ct, hashlib.sha256).digest()
    token = base64.urlsafe_b64encode(nonce + tag + ct).decode("ascii")
    return f"enc1:{token}"


def decrypt_secret(stored: Optional[str]) -> Optional[str]:
    if not stored or not isinstance(stored, str):
        return None
    if not stored.startswith("enc1:"):
        return None
    try:
        blob = base64.urlsafe_b64decode(stored[5:].encode("ascii"))
        if len(blob) < 48:
            return None
        nonce = blob[:16]
        tag = blob[16:48]
        ct = blob[48:]
        enc_key, mac_key = _derive_keys()
        expected = hmac.new(mac_key, b"enc1:" + nonce + ct, hashlib.sha256).digest()
        if not hmac.compare_digest(tag, expected):
            logger.warning("[AI_CONFIG] Encrypted API key MAC mismatch.")
            return None
        ks = _keystream(enc_key, nonce, len(ct))
        raw = bytes(a ^ b for a, b in zip(ct, ks))
        return raw.decode("utf-8")
    except Exception as exc:
        logger.warning("[AI_CONFIG] Failed to decrypt stored API key: %s", type(exc).__name__)
        return None


def mask_api_key(api_key: Optional[str]) -> Optional[str]:
    if not api_key:
        return None
    k = api_key.strip()
    if len(k) <= 8:
        return "••••" + k[-2:] if len(k) > 2 else "••••"
    return f"{k[:4]}••••{k[-4:]}"


def invalidate_config_cache() -> None:
    global _CACHE_TS
    with _CACHE_LOCK:
        _CONFIG_CACHE.clear()
        _CACHE_TS = None


def _env_defaults(provider: str) -> dict[str, Any]:
    if provider == "groq":
        return {
            "api_key": settings.GROQ_API_KEY,
            "model": settings.GROQ_MODEL,
            "fallback_model": settings.GROQ_FALLBACK_MODEL,
            "timeout": settings.GROQ_TIMEOUT_SECONDS,
            "headers": {},
            "extra_payload": {},
        }
    if provider == "gemini":
        return {
            "api_key": settings.GEMINI_API_KEY,
            "model": settings.GEMINI_MODEL,
            "fallback_model": None,
            "timeout": settings.GEMINI_TIMEOUT_SECONDS,
            "headers": {},
            "extra_payload": {},
        }
    if provider == "openrouter":
        return {
            "api_key": settings.OPENROUTER_API_KEY,
            "model": settings.OPENROUTER_MODEL,
            "fallback_model": None,
            "timeout": settings.OPENROUTER_TIMEOUT_SECONDS,
            "headers": {
                "HTTP-Referer": settings.OPENROUTER_SITE_URL,
                "X-OpenRouter-Title": settings.OPENROUTER_APP_NAME,
            },
            "extra_payload": {"reasoning": {"exclude": True}},
        }
    raise ValueError(f"Provider tidak didukung: {provider}")


def _load_db_configs() -> dict[str, dict[str, Any]]:
    global _CACHE_TS
    now = time.monotonic()
    with _CACHE_LOCK:
        if _CACHE_TS is not None and (now - _CACHE_TS) < _CACHE_TTL_SECONDS:
            return {k: dict(v) for k, v in _CONFIG_CACHE.items()}

    rows_map: dict[str, dict[str, Any]] = {}
    try:
        from db.session import SessionLocal
        from models.ai_provider import AiProviderConfig

        with SessionLocal() as db:
            rows = db.execute(select(AiProviderConfig)).scalars().all()
            for row in rows:
                rows_map[row.provider] = {
                    "provider": row.provider,
                    "is_primary": bool(row.is_primary),
                    "is_enabled": bool(row.is_enabled),
                    "model_name": row.model_name,
                    "fallback_model": row.fallback_model,
                    "api_key": decrypt_secret(row.api_key_encrypted),
                    "api_key_hint": row.api_key_hint,
                    "has_db_key": bool(row.api_key_encrypted),
                }
    except Exception as exc:
        logger.debug("[AI_CONFIG] DB config read skipped: %s", type(exc).__name__)
        # Cache empty/error results too: resolving one request's providers must
        # not repeatedly block on an unavailable database.
        with _CACHE_LOCK:
            _CACHE_TS = now
            return {k: dict(v) for k, v in _CONFIG_CACHE.items()}

    with _CACHE_LOCK:
        _CONFIG_CACHE.clear()
        _CONFIG_CACHE.update(rows_map)
        _CACHE_TS = now
    return {k: dict(v) for k, v in rows_map.items()}


def get_effective_primary_and_order() -> tuple[str, list[str]]:
    db_map = _load_db_configs()
    primary = settings.LLM_PROVIDER.lower()
    for p, cfg in db_map.items():
        if cfg.get("is_primary") and p in SUPPORTED_PROVIDERS:
            primary = p
            break

    base_order = list(settings.llm_provider_order)
    ordered: list[str] = []
    if primary in SUPPORTED_PROVIDERS:
        ordered.append(primary)
    for p in base_order:
        if p in SUPPORTED_PROVIDERS and p not in ordered:
            ordered.append(p)
    for p in SUPPORTED_PROVIDERS:
        if p not in ordered:
            ordered.append(p)
    return primary, ordered


def _model_extra_payload(provider: str, model_name: str, base_extra: dict[str, Any]) -> dict[str, Any]:
    extra = dict(base_extra or {})
    if provider == "groq":
        ml = (model_name or "").strip().lower()
        if "qwen3" in ml:
            # Disable hidden <think> chains for fast, low-token regional translation & routing
            extra["reasoning_effort"] = "none"
        elif "gpt-oss" in ml:
            extra["reasoning_effort"] = "low"
    return extra


def get_effective_provider_runtime(provider: str, override_model: Optional[str] = None) -> Optional[dict[str, Any]]:
    p = provider.strip().lower()
    if p not in SUPPORTED_PROVIDERS:
        return None
    defaults = _env_defaults(p)
    db_row = _load_db_configs().get(p)

    if db_row and not db_row.get("is_enabled", True):
        return None

    api_key = (db_row.get("api_key") if db_row and db_row.get("api_key") else defaults["api_key"]) or ""
    api_key = api_key.strip()
    if not api_key:
        return None

    model_name = (
        override_model
        or (db_row.get("model_name") if db_row and db_row.get("model_name") else None)
        or defaults["model"]
    )
    fallback_model = (
        (db_row.get("fallback_model") if db_row and db_row.get("fallback_model") else None)
        or defaults["fallback_model"]
    )

    return {
        "provider": p,
        "url": PROVIDER_METADATA[p]["url"],
        "api_key": api_key,
        "model": model_name,
        "fallback_model": fallback_model,
        "timeout": defaults["timeout"],
        "headers": defaults["headers"],
        "extra_payload": _model_extra_payload(p, model_name, defaults["extra_payload"]),
    }


def get_effective_groq_api_key() -> str:
    """Return active Groq API key (DB override first, then .env) for Whisper STT."""
    db_row = _load_db_configs().get("groq")
    if db_row and db_row.get("api_key"):
        return str(db_row["api_key"]).strip()
    return settings.GROQ_API_KEY


# ---------------------------------------------------------------------------
# Usage & Rate-Limit Header Telemetry Recorder
# ---------------------------------------------------------------------------

def _parse_int_header(headers: Optional[Mapping[str, Any]], *names: str) -> Optional[int]:
    if not headers:
        return None
    lower_map = {str(k).lower(): v for k, v in headers.items()}
    for name in names:
        val = lower_map.get(name.lower())
        if val is not None:
            try:
                return int(str(val).strip())
            except (TypeError, ValueError):
                pass
    return None


def _parse_str_header(headers: Optional[Mapping[str, Any]], *names: str) -> Optional[str]:
    if not headers:
        return None
    lower_map = {str(k).lower(): v for k, v in headers.items()}
    for name in names:
        val = lower_map.get(name.lower())
        if val is not None and str(val).strip():
            return str(val).strip()[:64]
    return None


def _sanitize_error(msg: Optional[str]) -> Optional[str]:
    if not msg:
        return None
    clean = str(msg).replace("\n", " ").strip()
    # Never allow long bearer-like secrets in stored error messages
    if "Bearer " in clean:
        clean = clean.split("Bearer ", 1)[0] + "Bearer [REDACTED]"
    return clean[:240]


def record_ai_usage(
    *,
    provider: str,
    model: str,
    operation: str = "chat",
    status: str = "success",
    http_status: Optional[int] = None,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    total_tokens: int = 0,
    latency_ms: Optional[int] = None,
    error_message: Optional[str] = None,
    response_headers: Optional[Mapping[str, Any]] = None,
) -> None:
    """Persist AI request telemetry and update live provider rate-limit snapshot."""
    p = provider.strip().lower()
    if p not in SUPPORTED_PROVIDERS:
        return

    now = datetime.utcnow()
    sanitized_err = _sanitize_error(error_message)
    lim_req = _parse_int_header(response_headers, "x-ratelimit-limit-requests")
    rem_req = _parse_int_header(response_headers, "x-ratelimit-remaining-requests")
    rst_req = _parse_str_header(response_headers, "x-ratelimit-reset-requests")
    lim_tok = _parse_int_header(response_headers, "x-ratelimit-limit-tokens")
    rem_tok = _parse_int_header(response_headers, "x-ratelimit-remaining-tokens")
    rst_tok = _parse_str_header(response_headers, "x-ratelimit-reset-tokens")
    if status == "rate_limited" and rst_req is None:
        retry_after = _parse_str_header(response_headers, "retry-after")
        if retry_after:
            rst_req = f"{retry_after}s"

    try:
        from db.session import SessionLocal
        from models.ai_provider import AiProviderConfig, AiUsageLog

        with SessionLocal() as db:
            log = AiUsageLog(
                id=str(uuid.uuid4()),
                provider=p,
                model=model[:128],
                operation=operation[:32],
                status=status[:32],
                http_status=http_status,
                prompt_tokens=max(0, int(prompt_tokens or 0)),
                completion_tokens=max(0, int(completion_tokens or 0)),
                total_tokens=max(0, int(total_tokens or (prompt_tokens + completion_tokens))),
                latency_ms=latency_ms,
                error_message=sanitized_err,
                created_at=now,
            )
            db.add(log)

            cfg = db.get(AiProviderConfig, p)
            if cfg is None:
                cfg = AiProviderConfig(
                    provider=p,
                    is_primary=(p == settings.LLM_PROVIDER.lower()),
                    is_enabled=True,
                    updated_at=now,
                )
                db.add(cfg)

            cfg.last_status = "ok" if status == "success" else status
            cfg.last_error = None if status == "success" else sanitized_err
            if latency_ms is not None:
                cfg.last_latency_ms = latency_ms
            if operation == "connection_test":
                cfg.last_tested_at = now
            else:
                cfg.last_used_at = now

            if lim_req is not None:
                cfg.ratelimit_limit_requests = lim_req
            if rem_req is not None:
                cfg.ratelimit_remaining_requests = rem_req
            if rst_req is not None:
                cfg.ratelimit_reset_requests = rst_req
            if lim_tok is not None:
                cfg.ratelimit_limit_tokens = lim_tok
            if rem_tok is not None:
                cfg.ratelimit_remaining_tokens = rem_tok
            if rst_tok is not None:
                cfg.ratelimit_reset_tokens = rst_tok

            db.commit()
    except Exception as exc:
        logger.debug("[AI_CONFIG] Usage telemetry write skipped: %s", exc)


# ---------------------------------------------------------------------------
# Live Connection Test & Admin CRUD
# ---------------------------------------------------------------------------

def test_provider_connection(
    provider: str,
    *,
    api_key: Optional[str] = None,
    model: Optional[str] = None,
    record: bool = True,
) -> dict[str, Any]:
    """Send a minimal 1-token ping request to verify key validity, latency, and rate-limit headers."""
    p = provider.strip().lower()
    if p not in SUPPORTED_PROVIDERS:
        return {"ok": False, "status": "error", "message": f"Provider tidak dikenal: {provider}"}

    defaults = _env_defaults(p)
    db_row = _load_db_configs().get(p)
    effective_key = (
        (api_key.strip() if api_key and api_key.strip() else None)
        or (db_row.get("api_key") if db_row and db_row.get("api_key") else None)
        or defaults["api_key"]
        or ""
    ).strip()
    effective_model = (
        (model.strip() if model and model.strip() else None)
        or (db_row.get("model_name") if db_row and db_row.get("model_name") else None)
        or defaults["model"]
    )

    if not effective_key:
        return {
            "ok": False,
            "provider": p,
            "model": effective_model,
            "status": "unconfigured",
            "message": f"API key untuk {PROVIDER_METADATA[p]['label']} belum diatur.",
        }

    url = PROVIDER_METADATA[p]["url"]
    headers = {
        "Authorization": f"Bearer {effective_key}",
        "Content-Type": "application/json",
        **defaults["headers"],
    }
    payload = {
        "model": effective_model,
        "messages": [{"role": "user", "content": "Balas singkat: OK"}],
        "temperature": 0.0,
        "max_tokens": 8,
        **defaults["extra_payload"],
    }

    started = time.perf_counter()
    try:
        resp = requests.post(url, headers=headers, json=payload, timeout=15)
        latency_ms = int((time.perf_counter() - started) * 1000)
        http_status = resp.status_code

        if http_status == 429:
            err_msg = _extract_provider_error(resp) or "Rate limit tercapai (HTTP 429)."
            if record:
                record_ai_usage(
                    provider=p,
                    model=effective_model,
                    operation="connection_test",
                    status="rate_limited",
                    http_status=429,
                    latency_ms=latency_ms,
                    error_message=err_msg,
                    response_headers=resp.headers,
                )
            return {
                "ok": False,
                "provider": p,
                "model": effective_model,
                "status": "rate_limited",
                "http_status": 429,
                "latency_ms": latency_ms,
                "message": err_msg,
                "rate_limit": _extract_rate_limit_dict(resp.headers),
            }

        if http_status in (401, 403):
            err_msg = _extract_provider_error(resp) or f"API key tidak valid atau ditolak (HTTP {http_status})."
            if record:
                record_ai_usage(
                    provider=p,
                    model=effective_model,
                    operation="connection_test",
                    status="auth_error",
                    http_status=http_status,
                    latency_ms=latency_ms,
                    error_message=err_msg,
                    response_headers=resp.headers,
                )
            return {
                "ok": False,
                "provider": p,
                "model": effective_model,
                "status": "auth_error",
                "http_status": http_status,
                "latency_ms": latency_ms,
                "message": err_msg,
            }

        if http_status >= 400:
            err_msg = _extract_provider_error(resp) or f"Provider mengembalikan HTTP {http_status}."
            if record:
                record_ai_usage(
                    provider=p,
                    model=effective_model,
                    operation="connection_test",
                    status="error",
                    http_status=http_status,
                    latency_ms=latency_ms,
                    error_message=err_msg,
                    response_headers=resp.headers,
                )
            return {
                "ok": False,
                "provider": p,
                "model": effective_model,
                "status": "error",
                "http_status": http_status,
                "latency_ms": latency_ms,
                "message": err_msg,
            }

        body = resp.json()
        usage = body.get("usage") if isinstance(body, dict) else {}
        p_tok = int((usage or {}).get("prompt_tokens") or 0)
        c_tok = int((usage or {}).get("completion_tokens") or 0)
        t_tok = int((usage or {}).get("total_tokens") or (p_tok + c_tok))
        if record:
            record_ai_usage(
                provider=p,
                model=effective_model,
                operation="connection_test",
                status="success",
                http_status=http_status,
                prompt_tokens=p_tok,
                completion_tokens=c_tok,
                total_tokens=t_tok,
                latency_ms=latency_ms,
                response_headers=resp.headers,
            )
        return {
            "ok": True,
            "provider": p,
            "model": effective_model,
            "status": "ok",
            "http_status": http_status,
            "latency_ms": latency_ms,
            "total_tokens": t_tok,
            "message": f"Koneksi {PROVIDER_METADATA[p]['label']} ({effective_model}) berhasil ({latency_ms} ms).",
            "rate_limit": _extract_rate_limit_dict(resp.headers),
        }
    except requests.RequestException as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        err_msg = f"Gagal terhubung ke {PROVIDER_METADATA[p]['label']}: {type(exc).__name__}"
        if record:
            record_ai_usage(
                provider=p,
                model=effective_model,
                operation="connection_test",
                status="error",
                latency_ms=latency_ms,
                error_message=err_msg,
            )
        return {
            "ok": False,
            "provider": p,
            "model": effective_model,
            "status": "error",
            "latency_ms": latency_ms,
            "message": err_msg,
        }


def _extract_provider_error(resp: requests.Response) -> Optional[str]:
    try:
        data = resp.json()
        if isinstance(data, dict):
            err = data.get("error")
            if isinstance(err, dict) and err.get("message"):
                return _sanitize_error(str(err["message"]))
            if isinstance(err, str):
                return _sanitize_error(err)
            if data.get("message"):
                return _sanitize_error(str(data["message"]))
    except ValueError:
        pass
    return None


def _extract_rate_limit_dict(headers: Optional[Mapping[str, Any]]) -> dict[str, Any]:
    return {
        "limit_requests": _parse_int_header(headers, "x-ratelimit-limit-requests"),
        "remaining_requests": _parse_int_header(headers, "x-ratelimit-remaining-requests"),
        "reset_requests": _parse_str_header(headers, "x-ratelimit-reset-requests"),
        "limit_tokens": _parse_int_header(headers, "x-ratelimit-limit-tokens"),
        "remaining_tokens": _parse_int_header(headers, "x-ratelimit-remaining-tokens"),
        "reset_tokens": _parse_str_header(headers, "x-ratelimit-reset-tokens"),
    }


def save_provider_config(
    provider: str,
    *,
    api_key: Optional[str] = None,
    clear_saved_key: bool = False,
    model: Optional[str] = None,
    fallback_model: Optional[str] = None,
    is_primary: Optional[bool] = None,
    is_enabled: Optional[bool] = None,
    updated_by: Optional[str] = None,
) -> dict[str, Any]:
    """Persist updated AI provider settings (with encrypted API key) to PostgreSQL."""
    p = provider.strip().lower()
    if p not in SUPPORTED_PROVIDERS:
        raise ValueError(f"Provider tidak didukung: {provider}")

    from db.session import SessionLocal
    from models.ai_provider import AiProviderConfig

    now = datetime.utcnow()
    with SessionLocal() as db:
        if is_primary:
            existing_all = db.execute(select(AiProviderConfig)).scalars().all()
            for row in existing_all:
                row.is_primary = row.provider == p

        cfg = db.get(AiProviderConfig, p)
        if cfg is None:
            cfg = AiProviderConfig(
                provider=p,
                is_primary=bool(is_primary),
                is_enabled=True if is_enabled is None else bool(is_enabled),
                updated_at=now,
            )
            db.add(cfg)

        if is_primary is not None:
            cfg.is_primary = bool(is_primary)
        if is_enabled is not None:
            cfg.is_enabled = bool(is_enabled)
        if model is not None:
            cfg.model_name = model.strip() or None
        if fallback_model is not None:
            cfg.fallback_model = fallback_model.strip() or None

        if clear_saved_key:
            cfg.api_key_encrypted = None
            cfg.api_key_hint = None
        elif api_key is not None and api_key.strip():
            clean_key = api_key.strip()
            cfg.api_key_encrypted = encrypt_secret(clean_key)
            cfg.api_key_hint = mask_api_key(clean_key)
            # Clear stale error/rate-limit snapshot when rotating to a fresh API key
            cfg.last_status = None
            cfg.last_error = None
            cfg.ratelimit_remaining_requests = None
            cfg.ratelimit_remaining_tokens = None

        cfg.updated_by = updated_by
        cfg.updated_at = now
        db.commit()

    invalidate_config_cache()
    return get_ai_providers_dashboard()


def _compute_limit_status(
    *,
    configured: bool,
    is_enabled: bool,
    last_status: Optional[str],
    last_used_at: Optional[datetime],
    rate_limited_today: int,
    lim_req: Optional[int],
    rem_req: Optional[int],
    lim_tok: Optional[int],
    rem_tok: Optional[int],
) -> tuple[str, str]:
    """Return (limit_status_code, Indonesian human summary) for dashboard display."""
    if not configured:
        return "unconfigured", "API key belum dipasang."
    if not is_enabled:
        return "disabled", "Provider dinonaktifkan sementara oleh admin."
    if last_status == "auth_error":
        return "auth_error", "API key ditolak provider (401/403). Segera ganti key baru."

    now = datetime.utcnow()
    recent_429 = (
        last_status == "rate_limited"
        and last_used_at is not None
        and (now - last_used_at) < timedelta(minutes=15)
    )
    if (rem_req is not None and rem_req <= 0) or (rem_tok is not None and rem_tok <= 0) or recent_429:
        return "limit_reached", "Kuota/rate limit tercapai. Tambah API key baru atau aktifkan fallback."

    req_ratio = (rem_req / lim_req) if (lim_req and lim_req > 0 and rem_req is not None) else None
    tok_ratio = (rem_tok / lim_tok) if (lim_tok and lim_tok > 0 and rem_tok is not None) else None

    if (req_ratio is not None and req_ratio <= 0.20) or (tok_ratio is not None and tok_ratio <= 0.20):
        pct = int(min(r for r in (req_ratio, tok_ratio) if r is not None) * 100)
        return "near_limit", f"Sisa kuota tinggal sekitar {pct}%. Siapkan API key cadangan."
    if rate_limited_today > 0:
        return "near_limit", f"Tercatat {rate_limited_today}× kena rate limit (429) hari ini."

    return "healthy", "Normal dan siap digunakan."


def get_ai_providers_dashboard() -> dict[str, Any]:
    """Build complete Admin Dashboard payload: providers, masked keys, quota headers, usage, and recent logs."""
    from db.session import SessionLocal
    from models.ai_provider import AiProviderConfig, AiUsageLog

    primary, fallback_order = get_effective_primary_and_order()

    # Today boundary in WIB (UTC+7) converted to naive UTC for DB comparison
    now_utc = datetime.utcnow()
    wib_now = now_utc + timedelta(hours=7)
    wib_midnight_utc = datetime(wib_now.year, wib_now.month, wib_now.day) - timedelta(hours=7)

    db_configs: dict[str, Any] = {}
    today_stats: dict[str, dict[str, Any]] = {}
    total_stats: dict[str, dict[str, Any]] = {}
    recent_logs: list[dict[str, Any]] = []

    try:
        with SessionLocal() as db:
            for row in db.execute(select(AiProviderConfig)).scalars().all():
                db_configs[row.provider] = row

            # Aggregate today's usage per provider
            today_rows = db.execute(
                select(
                    AiUsageLog.provider,
                    AiUsageLog.status,
                    func.count(AiUsageLog.id),
                    func.coalesce(func.sum(AiUsageLog.prompt_tokens), 0),
                    func.coalesce(func.sum(AiUsageLog.completion_tokens), 0),
                    func.coalesce(func.sum(AiUsageLog.total_tokens), 0),
                    func.avg(AiUsageLog.latency_ms),
                )
                .where(AiUsageLog.created_at >= wib_midnight_utc)
                .group_by(AiUsageLog.provider, AiUsageLog.status)
            ).all()

            for prov, st, cnt, p_tok, c_tok, t_tok, avg_lat in today_rows:
                bucket = today_stats.setdefault(
                    prov,
                    {
                        "requests": 0,
                        "success": 0,
                        "rate_limited": 0,
                        "errors": 0,
                        "prompt_tokens": 0,
                        "completion_tokens": 0,
                        "total_tokens": 0,
                        "_lat_sum": 0.0,
                        "_lat_cnt": 0,
                    },
                )
                bucket["requests"] += int(cnt)
                if st == "success":
                    bucket["success"] += int(cnt)
                elif st == "rate_limited":
                    bucket["rate_limited"] += int(cnt)
                else:
                    bucket["errors"] += int(cnt)
                bucket["prompt_tokens"] += int(p_tok or 0)
                bucket["completion_tokens"] += int(c_tok or 0)
                bucket["total_tokens"] += int(t_tok or 0)
                if avg_lat is not None:
                    bucket["_lat_sum"] += float(avg_lat) * int(cnt)
                    bucket["_lat_cnt"] += int(cnt)

            # Aggregate all-time usage per provider
            all_rows = db.execute(
                select(
                    AiUsageLog.provider,
                    func.count(AiUsageLog.id),
                    func.coalesce(func.sum(AiUsageLog.total_tokens), 0),
                ).group_by(AiUsageLog.provider)
            ).all()
            for prov, cnt, t_tok in all_rows:
                total_stats[prov] = {"requests": int(cnt), "total_tokens": int(t_tok or 0)}

            logs = (
                db.execute(select(AiUsageLog).order_by(desc(AiUsageLog.created_at)).limit(15))
                .scalars()
                .all()
            )
            recent_logs = [
                {
                    "id": item.id,
                    "provider": item.provider,
                    "model": item.model,
                    "operation": item.operation,
                    "status": item.status,
                    "http_status": item.http_status,
                    "prompt_tokens": item.prompt_tokens,
                    "completion_tokens": item.completion_tokens,
                    "total_tokens": item.total_tokens,
                    "latency_ms": item.latency_ms,
                    "error_message": item.error_message,
                    "created_at": item.created_at.isoformat() if item.created_at else None,
                }
                for item in logs
            ]
    except Exception as exc:
        logger.warning("[AI_CONFIG] Dashboard aggregation error: %s", exc)

    providers_out: list[dict[str, Any]] = []
    summary = {
        "requests_today": 0,
        "tokens_today": 0,
        "rate_limited_today": 0,
        "errors_today": 0,
        "requests_total": 0,
        "tokens_total": 0,
    }

    for p in SUPPORTED_PROVIDERS:
        defaults = _env_defaults(p)
        row = db_configs.get(p)
        has_db_key = bool(row and row.api_key_encrypted)
        has_env_key = bool(defaults["api_key"])
        configured = has_db_key or has_env_key
        key_source = "database" if has_db_key else ("env" if has_env_key else "none")
        key_hint = (row.api_key_hint if has_db_key else mask_api_key(defaults["api_key"])) if configured else None
        is_enabled = True if row is None else bool(row.is_enabled)
        model_name = (row.model_name if row and row.model_name else None) or defaults["model"]
        fallback_model = (row.fallback_model if row and row.fallback_model else None) or defaults["fallback_model"]

        t_bucket = today_stats.get(p) or {}
        all_bucket = total_stats.get(p) or {}
        req_today = int(t_bucket.get("requests", 0))
        tok_today = int(t_bucket.get("total_tokens", 0))
        rl_today = int(t_bucket.get("rate_limited", 0))
        err_today = int(t_bucket.get("errors", 0))
        avg_lat = (
            int(round(t_bucket["_lat_sum"] / t_bucket["_lat_cnt"]))
            if t_bucket.get("_lat_cnt")
            else (row.last_latency_ms if row else None)
        )

        summary["requests_today"] += req_today
        summary["tokens_today"] += tok_today
        summary["rate_limited_today"] += rl_today
        summary["errors_today"] += err_today
        summary["requests_total"] += int(all_bucket.get("requests", 0))
        summary["tokens_total"] += int(all_bucket.get("total_tokens", 0))

        lim_req = row.ratelimit_limit_requests if row else None
        rem_req = row.ratelimit_remaining_requests if row else None
        lim_tok = row.ratelimit_limit_tokens if row else None
        rem_tok = row.ratelimit_remaining_tokens if row else None
        last_status = row.last_status if row else None
        last_used = row.last_used_at if row else None

        limit_status, limit_note = _compute_limit_status(
            configured=configured,
            is_enabled=is_enabled,
            last_status=last_status,
            last_used_at=last_used,
            rate_limited_today=rl_today,
            lim_req=lim_req,
            rem_req=rem_req,
            lim_tok=lim_tok,
            rem_tok=rem_tok,
        )

        providers_out.append(
            {
                "provider": p,
                "label": PROVIDER_METADATA[p]["label"],
                "configured": configured,
                "key_source": key_source,
                "key_hint": key_hint,
                "is_primary": p == primary,
                "is_enabled": is_enabled,
                "model": model_name,
                "fallback_model": fallback_model,
                "suggested_models": PROVIDER_METADATA[p]["default_models"],
                "limit_status": limit_status,
                "limit_note": limit_note,
                "last_status": last_status,
                "last_error": row.last_error if row else None,
                "last_latency_ms": row.last_latency_ms if row else None,
                "last_used_at": last_used.isoformat() if last_used else None,
                "last_tested_at": row.last_tested_at.isoformat() if row and row.last_tested_at else None,
                "updated_by": row.updated_by if row else None,
                "updated_at": row.updated_at.isoformat() if row and row.updated_at else None,
                "usage_today": {
                    "requests": req_today,
                    "success": int(t_bucket.get("success", 0)),
                    "rate_limited": rl_today,
                    "errors": err_today,
                    "prompt_tokens": int(t_bucket.get("prompt_tokens", 0)),
                    "completion_tokens": int(t_bucket.get("completion_tokens", 0)),
                    "total_tokens": tok_today,
                    "avg_latency_ms": avg_lat,
                },
                "usage_total": {
                    "requests": int(all_bucket.get("requests", 0)),
                    "total_tokens": int(all_bucket.get("total_tokens", 0)),
                },
                "rate_limit": {
                    "limit_requests": lim_req,
                    "remaining_requests": rem_req,
                    "reset_requests": row.ratelimit_reset_requests if row else None,
                    "limit_tokens": lim_tok,
                    "remaining_tokens": rem_tok,
                    "reset_tokens": row.ratelimit_reset_tokens if row else None,
                },
            }
        )

    return {
        "status": "success",
        "generated_at": now_utc.isoformat(),
        "primary_provider": primary,
        "fallback_order": fallback_order,
        "summary": summary,
        "providers": providers_out,
        "recent_logs": recent_logs,
    }
