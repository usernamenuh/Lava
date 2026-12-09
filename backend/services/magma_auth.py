"""MAGMA Indonesia Stakeholder API authentication & token manager."""

from __future__ import annotations

import logging
import threading
from urllib.parse import urlparse

import requests

from core.config import settings

logger = logging.getLogger(__name__)

API_TOKEN: str | None = None
_AUTH_LOCK = threading.Lock()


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


def auto_login() -> bool:
    """Authenticate against MAGMA Stakeholder API and keep bearer token in memory."""
    global API_TOKEN
    try:
        app_id, secret_key, base_url = _auth_config()
    except ValueError as err:
        API_TOKEN = None
        logger.warning("[MAGMA_AUTH] Disabled: %s", err)
        return False

    login_url = f"{base_url}/api/login/stakeholder"
    with _AUTH_LOCK:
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
            logger.info("[MAGMA_AUTH] Stakeholder login successful.")
            return True
        except (requests.RequestException, ValueError) as err:
            API_TOKEN = None
            logger.warning("[MAGMA_AUTH] Stakeholder login failed: %s", err)
            return False


def get_auth_header() -> dict[str, str]:
    return {"Authorization": f"Bearer {API_TOKEN}"} if API_TOKEN else {}
