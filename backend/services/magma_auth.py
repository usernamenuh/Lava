"""MAGMA Indonesia Stakeholder API authentication & persisted token manager.

Aturan panitia MAGMA API Hackathon 2026:
- Login dibatasi 1 permintaan per jam per kredensial -> token disimpan di DB dan dipakai ulang.
- Login & request hanya dari server (backend); APP_ID/SECRET_KEY hanya dari environment variable.
- Kredensial berlaku sampai 14 Desember 2026 07.00 WIB.

Alur:
1. Saat startup, token dibaca dari tabel `magma_api_tokens` (tanpa login).
2. Login ke MAGMA hanya dilakukan jika belum ada token tersimpan.
3. Setiap percobaan login dicatat; percobaan berikutnya ditolak sebelum cooldown 1 jam lewat
   (termasuk saat menerima 401), sehingga backend tidak mungkin melanggar batas login.
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from urllib.parse import urlparse

import requests

from core.config import settings

logger = logging.getLogger(__name__)

API_TOKEN: str | None = None
_TOKEN_LOADED = False
_AUTH_LOCK = threading.RLock()
_UNSET = object()
_LAST_LOGIN_ATTEMPT: dict[tuple[str, str], datetime] = {}


def _auth_config() -> tuple[str, str, str]:
    app_id = settings.MAGMA_APP_ID
    secret_key = settings.MAGMA_SECRET_KEY
    base_url = settings.MAGMA_BASE_URL

    missing = [name for name, val in (("APP_ID", app_id), ("SECRET_KEY", secret_key)) if not val]
    if missing:
        raise ValueError(f"Konfigurasi MAGMA belum lengkap: {', '.join(missing)}")

    parsed = urlparse(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("BASE_URL MAGMA tidak valid")

    return app_id, secret_key, base_url


def _parse_expiry(raw: Optional[str]) -> Optional[datetime]:
    if not raw or not isinstance(raw, str):
        return None
    cleaned = raw.strip().replace("Z", "+00:00").replace(" ", "T")
    try:
        parsed = datetime.fromisoformat(cleaned)
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
        return parsed
    except ValueError:
        return None


def _credential_expiry() -> Optional[datetime]:
    raw = settings.MAGMA_CREDENTIAL_EXPIRES_AT
    if not raw:
        return None
    parsed = _parse_expiry(raw)
    if parsed is None:
        logger.warning("[MAGMA_AUTH] MAGMA_CREDENTIAL_EXPIRES_AT tidak valid: %s", raw)
    return parsed


def _mask(token: str) -> str:
    return f"{token[:6]}...{token[-4:]}" if len(token) > 12 else "***"


# ---------------------------------------------------------------------------
# Database persistence (sync session: auth berjalan di thread worker)
# ---------------------------------------------------------------------------

def _load_row(app_id: str):
    from db.session import SessionLocal
    from models.magma_token import MagmaApiToken

    with SessionLocal() as db:
        return db.get(MagmaApiToken, app_id)


def _save_row(app_id: str, **fields) -> None:
    from db.session import SessionLocal
    from models.magma_token import MagmaApiToken

    try:
        with SessionLocal() as db:
            row = db.get(MagmaApiToken, app_id)
            if row is None:
                row = MagmaApiToken(app_id=app_id)
                db.add(row)
            for key, value in fields.items():
                setattr(row, key, value)
            row.updated_at = datetime.utcnow()
            db.commit()
    except Exception as exc:
        logger.error("[MAGMA_AUTH] Gagal menyimpan status token ke DB: %s", exc)


def load_token_from_db() -> bool:
    """Muat token tersimpan ke memori tanpa memanggil endpoint login."""
    global API_TOKEN, _TOKEN_LOADED
    try:
        app_id, _, _ = _auth_config()
    except ValueError:
        return False

    with _AUTH_LOCK:
        _TOKEN_LOADED = True
        try:
            row = _load_row(app_id)
        except Exception as exc:
            logger.warning("[MAGMA_AUTH] Tidak dapat membaca token dari DB: %s", exc)
            return False

        if not row or not row.access_token:
            preloaded = settings.MAGMA_API_TOKEN
            if preloaded:
                API_TOKEN = preloaded
                _save_row(
                    app_id,
                    access_token=API_TOKEN,
                    obtained_at=datetime.utcnow(),
                    expires_at=_credential_expiry(),
                    last_login_status="preloaded",
                )
                logger.info("[MAGMA_AUTH] Token MAGMA dimuat dari konfigurasi awal dan disimpan di DB (%s).", _mask(API_TOKEN))
                return True
            return False
        if row.expires_at and row.expires_at <= datetime.utcnow():
            logger.warning("[MAGMA_AUTH] Token tersimpan sudah kedaluwarsa (%s UTC).", row.expires_at)
            return False

        API_TOKEN = row.access_token
        logger.info("[MAGMA_AUTH] Token MAGMA dimuat dari DB (%s), tanpa login ulang.", _mask(API_TOKEN))
        return True


def seconds_until_login_allowed() -> int:
    """Sisa detik sebelum login MAGMA boleh dilakukan lagi (0 = boleh)."""
    try:
        app_id, _, base_url = _auth_config()
    except Exception:
        return 0
    last_attempt = _LAST_LOGIN_ATTEMPT.get((app_id, base_url))
    try:
        row = _load_row(app_id)
        if row and row.last_login_attempt_at:
            last_attempt = max(last_attempt, row.last_login_attempt_at) if last_attempt else row.last_login_attempt_at
    except Exception:
        pass
    if not last_attempt:
        return 0
    next_allowed = last_attempt + timedelta(seconds=settings.MAGMA_LOGIN_COOLDOWN_SECONDS)
    return max(0, int((next_allowed - datetime.utcnow()).total_seconds()))


def auto_login(failed_token: Any = _UNSET) -> bool:
    """Login ke MAGMA Stakeholder API, dibatasi maksimal 1 kali per cooldown (default 1 jam)."""
    global API_TOKEN
    try:
        app_id, secret_key, base_url = _auth_config()
    except ValueError as err:
        API_TOKEN = None
        logger.warning("[MAGMA_AUTH] Disabled: %s", err)
        return False

    expiry = _credential_expiry()
    if expiry and datetime.utcnow() >= expiry:
        logger.warning("[MAGMA_AUTH] Masa berlaku kredensial MAGMA sudah berakhir (%s UTC). Login dibatalkan.", expiry)
        return False

    with _AUTH_LOCK:
        # Jika dipanggil dari retry 401 dan thread lain baru saja memperbarui token, pakai token baru itu!
        if failed_token is not _UNSET and API_TOKEN and API_TOKEN != failed_token:
            return True

        wait = seconds_until_login_allowed()
        if wait > 0:
            logger.warning(
                "[MAGMA_AUTH] Login MAGMA ditahan: batas 1x/jam. Coba lagi dalam %d menit.",
                (wait + 59) // 60,
            )
            return False

        # Catat percobaan SEBELUM request, supaya percobaan gagal pun ikut dihitung.
        attempt_at = datetime.utcnow()
        _LAST_LOGIN_ATTEMPT[(app_id, base_url)] = attempt_at
        _save_row(app_id, last_login_attempt_at=attempt_at, last_login_status="pending")

        login_url = f"{base_url}/api/login/stakeholder"
        try:
            resp = requests.post(
                login_url,
                params={"app_id": app_id, "secret_key": secret_key},
                timeout=10,
            )
            resp.raise_for_status()
            data = resp.json()
            token = data.get("token") if isinstance(data, dict) else None
            if not isinstance(token, str) or not token.strip():
                raise ValueError("Respons login MAGMA tidak berisi token valid")

            API_TOKEN = token.strip()
            server_expiry = _parse_expiry(data.get("expired_at") if isinstance(data, dict) else None)
            effective_expiry = (
                min(expiry, server_expiry)
                if (expiry and server_expiry)
                else (server_expiry or expiry)
            )
            _save_row(
                app_id,
                access_token=API_TOKEN,
                obtained_at=attempt_at,
                expires_at=effective_expiry,
                last_login_status="success",
            )
            logger.info("[MAGMA_AUTH] Login stakeholder berhasil, token disimpan di DB (%s).", _mask(API_TOKEN))
            return True
        except requests.HTTPError as err:
            resp = err.response
            status = resp.status_code if resp is not None else "http_error"
            retry_after = resp.headers.get("Retry-After") if resp is not None else None
            server_msg = ""
            if resp is not None:
                try:
                    payload = resp.json()
                    if isinstance(payload, dict) and payload.get("message"):
                        server_msg = str(payload["message"])[:120]
                except ValueError:
                    server_msg = (resp.text or "").strip().replace("\n", " ")[:120]
            status_label = f"failed:{status}"
            if retry_after:
                status_label += f":retry_after={retry_after}"
            _save_row(app_id, last_login_status=status_label[:64])
            # PENTING: Jangan pernah log `err` mentah karena berisi URL + query secret_key!
            logger.warning(
                "[MAGMA_AUTH] Login stakeholder gagal (HTTP %s%s): %s",
                status,
                f", Retry-After={retry_after}s" if retry_after else "",
                server_msg or "tanpa detail dari server",
            )
            return False
        except (requests.RequestException, ValueError) as err:
            _save_row(app_id, last_login_status="failed:error")
            logger.warning("[MAGMA_AUTH] Login stakeholder gagal: %s", type(err).__name__)
            return False


def bootstrap_token() -> bool:
    """Dipanggil saat startup: pakai token dari DB, login hanya jika belum ada token."""
    if load_token_from_db():
        return True
    return auto_login()


def get_auth_header() -> dict[str, str]:
    if API_TOKEN is None and not _TOKEN_LOADED:
        load_token_from_db()
    return {"Authorization": f"Bearer {API_TOKEN}"} if API_TOKEN else {}


def get_token_status() -> dict:
    """Status token untuk health/admin (tanpa membocorkan token)."""
    try:
        app_id, _, _ = _auth_config()
    except ValueError:
        return {"configured": False}
    try:
        row = _load_row(app_id)
    except Exception:
        row = None
    return {
        "configured": True,
        "has_token": bool(API_TOKEN),
        "obtained_at": row.obtained_at.isoformat() if row and row.obtained_at else None,
        "expires_at": row.expires_at.isoformat() if row and row.expires_at else None,
        "last_login_attempt_at": row.last_login_attempt_at.isoformat() if row and row.last_login_attempt_at else None,
        "last_login_status": row.last_login_status if row else None,
        "next_login_allowed_in_seconds": seconds_until_login_allowed(),
    }
