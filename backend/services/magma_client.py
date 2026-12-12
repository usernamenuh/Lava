"""Live MAGMA Indonesia Stakeholder API v2 client for LAVA (PVMBG - Badan Geologi).

Aligned with official MAGMA - OPEN API v2 (Public) documentation:
- All /api/v2/** calls use server-side Bearer token from `magma_auth` (1x/hour login rule).
- /api/public/geohazard/my-location requires no auth and validates Indonesian coordinates.
- Thread-local requests sessions + server-side TTL cache on every endpoint (complies with
  PVMBG caching and >= 3s anti-rapid-polling rule).
- Fail-closed: if MAGMA API is unconfigured or unavailable, returns empty results rather
  than fabricated or expired data.
"""

from __future__ import annotations

import copy
import html
import json
import logging
import random
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional
from zoneinfo import ZoneInfo

import requests

from core.config import settings
from services.magma_auth import auto_login, bootstrap_token, get_auth_header

logger = logging.getLogger(__name__)

BASE_URL = settings.MAGMA_BASE_URL
CACHE_FILE = Path(__file__).resolve().parent.parent / "volcano_cache.json"
CACHE_TTL = timedelta(minutes=15)
MAGMA_SOURCE = "MAGMA Indonesia, PVMBG"

# Server-side TTL cache (seconds) per endpoint category
TTL_VOLCANO_LIST = 900.0        # 15 minutes
TTL_VOLCANO_VAR = 300.0         # 5 minutes
TTL_ERUPTIONS = 60.0            # 1 minute
TTL_VONA = 120.0                # 2 minutes
TTL_EARTHQUAKE = 60.0           # 1 minute
TTL_GROUND_MOVEMENT = 60.0      # 1 minute
TTL_GEOHAZARD_LOCATION = 600.0  # 10 minutes
TTL_FAILURE = 30.0             # short circuit repeated outages, never reuse stale facts
TTL_TIMEOUT_FAILURE = 5.0      # brief cooldown for transient upstream timeouts so users aren't blocked 30s

_thread_local = threading.local()
_cache_lock = threading.RLock()
_response_cache: dict[str, tuple[float, Any]] = {}


def _get_session() -> requests.Session:
    sess = getattr(_thread_local, "session", None)
    if sess is None:
        sess = requests.Session()
        sess.headers.update({"Accept": "application/json"})
        _thread_local.session = sess
    return sess


def _cache_get(key: str, ttl: float) -> tuple[bool, Any]:
    now = time.monotonic()
    with _cache_lock:
        entry = _response_cache.get(key)
        if entry is None:
            return False, None
        ts, value = entry
        if now - ts < ttl:
            return True, copy.deepcopy(value)
        _response_cache.pop(key, None)
    return False, None


def _cache_set(key: str, value: Any, age_seconds: float = 0.0) -> None:
    with _cache_lock:
        _response_cache[key] = (time.monotonic() - age_seconds, copy.deepcopy(value))


def clear_cache() -> None:
    """Clear in-memory response cache (used in tests or manual refresh)."""
    with _cache_lock:
        _response_cache.clear()


def has_stakeholder_credentials() -> bool:
    return bool(settings.MAGMA_APP_ID and settings.MAGMA_SECRET_KEY)


def resolve_api_url(api_url: str) -> str:
    base_url = settings.MAGMA_BASE_URL.rstrip("/")
    if api_url.startswith("/"):
        return f"{base_url}{api_url}"
    return api_url.replace("{{url}}", base_url)


def fix_mojibake(text: str) -> str:
    """Repair common double-encoded UTF-8 mojibake from upstream MAGMA HTML (e.g. '107,58Ã‚Â°' -> '107,58°')."""
    if not text or ("Ã" not in text and "Â" not in text):
        return text
    repaired = text
    for _ in range(2):
        if "Ã" not in repaired and "Â" not in repaired:
            break
        try:
            candidate = repaired.encode("latin1").decode("utf-8")
            if candidate != repaired:
                repaired = candidate
                continue
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
        break
    for bad, good in (
        ("Ã‚Â°", "°"),
        ("Â°", "°"),
        ("Ã‚Â±", "±"),
        ("Â±", "±"),
        ("Ã¢â‚¬â€œ", "–"),
        ("Ã¢â‚¬â€", "—"),
        ("Ã¢â‚¬â„¢", "'"),
        ("Ã¢â‚¬Å“", '"'),
        ("Ã¢â‚¬Â", '"'),
        ("\u00a0", " "),
    ):
        repaired = repaired.replace(bad, good)
    return repaired


def clean_magma_html(raw: Any) -> Optional[str]:
    """Convert MAGMA HTML paragraphs/lists into clean readable plain text."""
    if raw is None:
        return None
    if isinstance(raw, list):
        parts = [clean_magma_html(item) for item in raw]
        joined = "\n".join(p for p in parts if p)
        return joined or None
    text = str(raw)
    if not text.strip():
        return None
    # Strip MS Word conditional comments (<!-- ... -->)
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.DOTALL)
    # Preserve basic line breaks for list items and paragraphs
    text = re.sub(r"(?i)<\s*br\s*/?\s*>", "\n", text)
    text = re.sub(r"(?i)</\s*(?:p|div|li|tr|h[1-6])\s*>", "\n", text)
    text = re.sub(r"(?i)<\s*li[^>]*>", "- ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = fix_mojibake(html.unescape(text))
    lines = [re.sub(r"[ \t\r\f\v]+", " ", line).strip() for line in text.split("\n")]
    cleaned = "\n".join(line for line in lines if line)
    return cleaned or None


def _format_area_label(*parts: Optional[str]) -> Optional[str]:
    items: list[str] = []
    for p in parts:
        if not p or not str(p).strip():
            continue
        cleaned = re.sub(r"\s+", " ", str(p)).strip()
        # Title-case ALL CAPS administrative names from MAGMA
        if cleaned.isupper():
            cleaned = cleaned.title()
        if cleaned not in items:
            items.append(cleaned)
    return ", ".join(items) if items else None


def _share_url(item: dict) -> Optional[str]:
    share = item.get("share")
    if isinstance(share, dict) and isinstance(share.get("url"), str) and share["url"].strip():
        return share["url"].strip()
    return None


def _ensure_auth_header() -> dict[str, str]:
    headers = get_auth_header()
    if headers:
        return headers
    hit, _ = _cache_get("auth_unavailable", TTL_FAILURE)
    if hit:
        return {}
    if has_stakeholder_credentials() and bootstrap_token():
        return get_auth_header()
    _cache_set("auth_unavailable", True)
    return {}


def call_api(
    api_url: str,
    method: str = "GET",
    params: Optional[dict] = None,
    body: Optional[Any] = None,
    max_retries: int = 2,
    backoff: float = 0.6,
    timeout: float = 15.0,
    require_auth: bool = True,
) -> Any:
    session = _get_session()
    method = method.upper()
    params = params or {}
    connect_timeout = min(5.0, max(2.5, timeout * 0.35))
    read_timeout = max(4.0, timeout - connect_timeout)
    request_timeout = (connect_timeout, read_timeout)
    failure_key = "request_failure:" + json.dumps([method, api_url, params, body], sort_keys=True, default=str)
    hit, failed = _cache_get(failure_key, TTL_FAILURE)
    if hit:
        return failed

    if require_auth:
        headers = _ensure_auth_header()
        if not headers:
            return {"error": "magma_token_unavailable", "api_url": api_url}
    else:
        headers = {}

    for attempt in range(max_retries):
        try:
            if require_auth:
                headers = get_auth_header()
            used_token = headers.get("Authorization", "").removeprefix("Bearer ").strip() or None
            if method == "POST":
                response = session.post(api_url, json=body, params=params, headers=headers, timeout=request_timeout)
            elif method == "PUT":
                response = session.put(api_url, json=body, params=params, headers=headers, timeout=request_timeout)
            elif method == "DELETE":
                response = session.delete(api_url, params=params, headers=headers, timeout=request_timeout)
            else:
                kwargs: dict[str, Any] = {"params": params, "headers": headers, "timeout": request_timeout}
                if body not in ({}, [], None):
                    kwargs["json"] = body
                response = session.get(api_url, **kwargs)

            if require_auth and response.status_code == 401 and has_stakeholder_credentials() and auto_login(failed_token=used_token):
                headers = get_auth_header()
                if method == "POST":
                    response = session.post(api_url, json=body, params=params, headers=headers, timeout=request_timeout)
                elif method == "PUT":
                    response = session.put(api_url, json=body, params=params, headers=headers, timeout=request_timeout)
                elif method == "DELETE":
                    response = session.delete(api_url, params=params, headers=headers, timeout=request_timeout)
                else:
                    kwargs = {"params": params, "headers": headers, "timeout": request_timeout}
                    if body not in ({}, [], None):
                        kwargs["json"] = body
                    response = session.get(api_url, **kwargs)

            response.raise_for_status()
            return response.json()
        except Exception as exc:
            http_status = getattr(getattr(exc, "response", None), "status_code", None)
            is_timeout = isinstance(exc, requests.Timeout)
            is_hard_conn_error = isinstance(exc, requests.ConnectionError) and not is_timeout
            retryable = (
                not is_hard_conn_error
                and not isinstance(exc, ValueError)
                and not (http_status is not None and 400 <= http_status < 500)
            )
            if retryable and attempt < max_retries - 1:
                time.sleep(backoff * (attempt + 1) + random.uniform(0, 0.25))
            else:
                error = {"error": type(exc).__name__, "api_url": api_url}
                if http_status is not None:
                    error["http_status"] = http_status
                logger.warning("[MAGMA] call_api failed for %s: %s", api_url, type(exc).__name__)
                # Keep hard outages short-circuited for 30s, but expire transient timeouts after 5s
                age_offset = max(0.0, TTL_FAILURE - TTL_TIMEOUT_FAILURE) if is_timeout else 0.0
                _cache_set(failure_key, error, age_seconds=age_offset)
                return error
    return {"error": "max_retries_exceeded", "api_url": api_url}


def fetch_api_simple(api_url: str, timeout: float = 15.0) -> Any:
    return call_api(api_url, max_retries=1, timeout=timeout)


def save_volcano_cache(data: list[dict]) -> None:
    try:
        payload = {"timestamp": datetime.utcnow().isoformat(), "data": data}
        CACHE_FILE.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    except Exception as exc:
        logger.debug("[MAGMA] Cache save skipped: %s", exc)


def _load_volcano_cache_entry() -> Optional[tuple[list[dict], float]]:
    if not CACHE_FILE.exists():
        return None
    try:
        payload = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        timestamp = datetime.fromisoformat(payload["timestamp"])
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - timestamp).total_seconds()
        rows = payload.get("data")
        if 0 <= age < CACHE_TTL.total_seconds() and isinstance(rows, list) and all(isinstance(row, dict) for row in rows):
            return rows, age
    except Exception as exc:
        logger.debug("[MAGMA] Cache load failed: %s", exc)
    return None


def load_volcano_cache() -> Optional[list[dict]]:
    entry = _load_volcano_cache_entry()
    return entry[0] if entry is not None else None


def get_mount_code() -> list[dict]:
    """Fetch official volcano list from GET /api/v2/volcano/list with TTL cache (fail-closed)."""
    if not has_stakeholder_credentials():
        return []

    hit, cached = _cache_get("volcano_list", TTL_VOLCANO_LIST)
    if hit and isinstance(cached, list) and cached:
        return cached

    file_cached = _load_volcano_cache_entry()
    if file_cached and file_cached[0]:
        rows, age = file_cached
        _cache_set("volcano_list", rows, age_seconds=age)
        return rows

    api_url = resolve_api_url("/api/v2/volcano/list")
    data = fetch_api_simple(api_url)
    rows: list[dict] = []
    if isinstance(data, list) and data:
        rows = data
    elif isinstance(data, dict) and isinstance(data.get("data"), list) and data["data"]:
        rows = data["data"]

    if rows:
        save_volcano_cache(rows)
        _cache_set("volcano_list", rows)
        return rows

    return []


def get_volcano_status_dates() -> list[dict]:
    """Fetch official volcano alert levels with effective dates from GET /api/v2/volcano/list/status-date."""
    if not has_stakeholder_credentials():
        return []

    hit, cached = _cache_get("volcano_status_dates", TTL_VOLCANO_LIST)
    if hit and isinstance(cached, list):
        return cached

    api_url = resolve_api_url("/api/v2/volcano/list/status-date")
    res = fetch_api_simple(api_url)
    latest = res.get("latest") if isinstance(res, dict) else None
    if isinstance(latest, list) and latest:
        _cache_set("volcano_status_dates", latest)
        return latest
    return []


def _volcano_location_map() -> dict[str, str]:
    volcanoes = get_mount_code()
    loc_map: dict[str, str] = {}
    for v in volcanoes:
        code = str(v.get("ga_code") or "").strip().upper()
        if not code:
            continue
        loc = _format_area_label(v.get("ga_kab_gapi"), v.get("ga_prov_gapi"))
        if loc:
            loc_map[code] = loc
    return loc_map


def _normalize_ven_item(item: dict, loc_map: Optional[dict[str, str]] = None) -> dict:
    row = dict(item)
    code = str(row.get("code_ga") or "").strip().upper()
    if not row.get("lokasi") and loc_map and code in loc_map:
        row["lokasi"] = loc_map[code]
    row.setdefault("source", MAGMA_SOURCE)
    share_url = _share_url(row)
    if share_url and not row.get("source_url"):
        row["source_url"] = share_url
    if isinstance(row.get("rekomendasi"), (str, list)):
        row["rekomendasi"] = clean_magma_html(row["rekomendasi"])
    return row


def _normalize_earthquake_item(item: dict, api_url: Optional[str] = None) -> dict:
    row = dict(item)
    row["source"] = MAGMA_SOURCE
    if api_url:
        row["api_url"] = api_url
    row["datetime"] = row.get("local_datetime") or row.get("date")
    row["timezone"] = row.get("time_zone") or row.get("zone") or "WIB"
    row["tsunami"] = bool(row.get("berpotensi_tsunami", row.get("tsunami", False)))
    row["deskripsi"] = clean_magma_html(row.get("deskripsi"))
    row["rekomendasi"] = clean_magma_html(row.get("rekomendasi"))
    share_url = _share_url(row)
    if share_url:
        row["source_url"] = share_url
    return row


def _normalize_ground_movement_list_item(item: dict) -> dict:
    row = dict(item)
    row["source"] = MAGMA_SOURCE
    row["datetime"] = row.get("local_datetime") or row.get("tanggal")
    row["timezone"] = row.get("time_zone") or "WIB"
    row["kabupaten"] = row.get("kabupaten_kota") or row.get("kabupaten")
    if not row.get("lokasi"):
        row["lokasi"] = _format_area_label(
            row.get("kecamatan"),
            row.get("kabupaten_kota") or row.get("kabupaten"),
            row.get("provinsi"),
        )
    row["deskripsi"] = clean_magma_html(row.get("deskripsi"))
    row["rekomendasi"] = clean_magma_html(row.get("rekomendasi"))
    share_url = _share_url(row)
    if share_url:
        row["source_url"] = share_url
    return row


def _normalize_vona_item(item: dict) -> dict:
    row = dict(item)
    v_info = row.get("volcano_information") if isinstance(row.get("volcano_information"), dict) else {}
    name = row.get("volcano") or v_info.get("name") or row.get("nama_gunung_api") or row.get("ga_nama_gapi")
    if name:
        row["nama_gunung_api"] = name
        row["volcano"] = name
    if row.get("description") and not row.get("deskripsi"):
        row["deskripsi"] = row["description"]
    if row.get("issued") and not row.get("local_datetime"):
        row["local_datetime"] = row["issued"]
    row.setdefault("source", MAGMA_SOURCE)
    share_url = _share_url(row)
    if share_url and not row.get("source_url"):
        row["source_url"] = share_url
    return row


def get_volcano_var_data(volcano_code: str, volcano_name: Optional[str] = None) -> Optional[dict]:
    """Fetch latest VAR (Volcano Activity Report) from GET /api/v2/volcano/var/:code."""
    if not has_stakeholder_credentials() or not volcano_code:
        return None

    clean_code = volcano_code.strip().upper()
    cache_key = f"volcano_var:{clean_code}"
    hit, cached = _cache_get(cache_key, TTL_VOLCANO_VAR)
    if hit:
        return cached

    url = resolve_api_url(f"/api/v2/volcano/var/{clean_code}")
    res = call_api(url, max_retries=2, backoff=0.5, timeout=12.0)
    result: Optional[dict] = None
    if isinstance(res, dict) and isinstance(res.get("data"), list) and res["data"]:
        result = res["data"][0]
    elif isinstance(res, list) and res:
        result = res[0]
    elif isinstance(res, dict) and not res.get("error"):
        result = res

    if result:
        _cache_set(cache_key, result)
    return result


def get_latest_eruptions(limit: int = 10) -> list[dict]:
    """Fetch latest Volcano Eruption Notices (VEN) from GET /api/v2/volcano/ven?page=1."""
    if not has_stakeholder_credentials():
        return []

    hit, cached = _cache_get("latest_eruptions", TTL_ERUPTIONS)
    if hit and isinstance(cached, list):
        return cached[:limit]

    api_url = resolve_api_url("/api/v2/volcano/ven")
    payload = call_api(api_url, params={"page": 1}, max_retries=1)
    rows: list[dict] = []
    if isinstance(payload, dict) and isinstance(payload.get("data"), list) and payload["data"]:
        rows = payload["data"]
    elif isinstance(payload, list) and payload:
        rows = payload

    if rows:
        loc_map = _volcano_location_map()
        normalized = [_normalize_ven_item(r, loc_map) for r in rows if isinstance(r, dict)]
        _cache_set("latest_eruptions", normalized)
        return normalized[:limit]
    return []


def get_volcano_eruptions_by_code(
    volcano_code: Optional[str],
    volcano_name: Optional[str] = None,
    limit: int = 10,
) -> list[dict]:
    """Fetch eruption records (VEN) for a specific volcano from GET /api/v2/volcano/ven/filter."""
    if not has_stakeholder_credentials() or not volcano_code:
        return []

    clean_code = volcano_code.strip().upper()
    cache_key = f"volcano_eruptions:{clean_code}"
    hit, cached = _cache_get(cache_key, TTL_VOLCANO_VAR)
    if hit and isinstance(cached, list):
        return cached[:limit]

    api_url = resolve_api_url("/api/v2/volcano/ven/filter")
    resp = call_api(api_url, method="GET", params={"code": clean_code}, max_retries=2, backoff=0.5, timeout=12.0)
    v_data = resp.get("data", []) if isinstance(resp, dict) else []
    if isinstance(v_data, list) and v_data:
        loc_map = _volcano_location_map()
        normalized = [_normalize_ven_item(r, loc_map) for r in v_data if isinstance(r, dict)]
        _cache_set(cache_key, normalized)
        return normalized[:limit]
    return []


def get_today_eruption_events(max_pages: int = 3) -> dict:
    today = datetime.now(ZoneInfo("Asia/Jakarta")).strftime("%Y-%m-%d")
    if not has_stakeholder_credentials():
        return {"date": today, "events": [], "source": MAGMA_SOURCE, "available": False, "partial": False}

    cache_key = f"today_eruptions:{today}"
    hit, cached = _cache_get(cache_key, TTL_ERUPTIONS)
    if hit and isinstance(cached, dict):
        return cached

    events: list[dict] = []
    api_url = resolve_api_url("/api/v2/volcano/ven")
    loc_map = _volcano_location_map()
    available = False
    partial = False
    for page in range(1, max_pages + 1):
        payload = call_api(api_url, params={"page": page}, max_retries=1)
        if not isinstance(payload, dict) or payload.get("error"):
            partial = available
            break
        if not isinstance(payload.get("data"), list):
            partial = available
            break
        available = True
        rows = payload.get("data") or []
        if not rows:
            break
        events.extend(
            _normalize_ven_item(row, loc_map)
            for row in rows
            if isinstance(row, dict) and (row.get("local_date") or "") >= today
        )
        if any(row.get("local_date") and row.get("local_date") < today for row in rows if isinstance(row, dict)):
            break

    else:
        # The page cap was reached before an older day; this is not a full count.
        partial = available

    result = {"date": today, "events": events, "source": MAGMA_SOURCE, "available": available, "partial": partial}
    if available and not partial:
        _cache_set(cache_key, result)
    return result


def get_recent_eruption_events(days: int = 7, max_pages: int = 4) -> dict:
    """Fetch Volcano Eruption Notices (VEN) within the past N days from /api/v2/volcano/ven."""
    now_wib = datetime.now(ZoneInfo("Asia/Jakarta"))
    end_date = now_wib.strftime("%Y-%m-%d")
    start_date = (now_wib - timedelta(days=max(days - 1, 0))).strftime("%Y-%m-%d")
    if not has_stakeholder_credentials():
        return {
            "start_date": start_date,
            "end_date": end_date,
            "days": days,
            "events": [],
            "source": MAGMA_SOURCE,
            "available": False,
            "partial": False,
        }

    cache_key = f"recent_eruptions:{start_date}:{end_date}:{max_pages}"
    hit, cached = _cache_get(cache_key, TTL_ERUPTIONS)
    if hit and isinstance(cached, dict):
        return cached

    events: list[dict] = []
    api_url = resolve_api_url("/api/v2/volcano/ven")
    loc_map = _volcano_location_map()
    available = False
    partial = False
    for page in range(1, max_pages + 1):
        payload = call_api(api_url, params={"page": page}, max_retries=1)
        if not isinstance(payload, dict) or payload.get("error"):
            partial = available
            break
        if not isinstance(payload.get("data"), list):
            partial = available
            break
        available = True
        rows = payload.get("data") or []
        if not rows:
            break
        events.extend(
            _normalize_ven_item(row, loc_map)
            for row in rows
            if isinstance(row, dict) and (row.get("local_date") or "") >= start_date
        )
        if any(row.get("local_date") and row.get("local_date") < start_date for row in rows if isinstance(row, dict)):
            break
    else:
        partial = available

    result = {
        "start_date": start_date,
        "end_date": end_date,
        "days": days,
        "events": events,
        "source": MAGMA_SOURCE,
        "available": available,
        "partial": partial,
    }
    if available:
        _cache_set(cache_key, result)
    return result


def get_vona_records(
    volcano_code: Optional[str] = None,
    volcano_name: Optional[str] = None,
    limit: int = 5,
) -> list[dict]:
    """Fetch VONA from GET /api/v2/volcano/vona or /api/v2/volcano/vona/filter?code=..."""
    if not has_stakeholder_credentials():
        return []

    clean_code = volcano_code.strip().upper() if volcano_code else None
    cache_key = f"vona:{clean_code or 'all'}"
    hit, cached = _cache_get(cache_key, TTL_VONA)
    if hit and isinstance(cached, list):
        rows = cached
    else:
        if clean_code:
            api_url = resolve_api_url("/api/v2/volcano/vona/filter")
            res = call_api(api_url, params={"code": clean_code}, max_retries=1)
        else:
            api_url = resolve_api_url("/api/v2/volcano/vona")
            res = call_api(api_url, max_retries=1)
        raw_rows = res.get("data", []) if isinstance(res, dict) else (res if isinstance(res, list) else [])
        rows = [_normalize_vona_item(r) for r in raw_rows if isinstance(r, dict)]
        if rows:
            _cache_set(cache_key, rows)

    if volcano_name and not clean_code:
        q = volcano_name.strip().lower()
        rows = [
            r for r in rows
            if q in str(r.get("volcano") or r.get("nama_gunung_api") or r.get("ga_nama_gapi") or "").lower()
        ]
    return rows[:limit]


def get_latest_earthquake_data() -> dict:
    """Fetch latest earthquake study from GET /api/v2/earthquake-tsunami/latest."""
    if not has_stakeholder_credentials():
        return {}

    hit, cached = _cache_get("earthquake_latest", TTL_EARTHQUAKE)
    if hit and isinstance(cached, dict):
        return cached

    api_url = resolve_api_url("/api/v2/earthquake-tsunami/latest")
    res = call_api(api_url, max_retries=1)
    if isinstance(res, dict) and res.get("success") and isinstance(res.get("data"), dict):
        data = res["data"]
        normalized = _normalize_earthquake_item(data, api_url=api_url)
        result = {
            "source": MAGMA_SOURCE,
            "source_url": normalized.get("source_url"),
            "api_url": api_url,
            "id": str(data.get("id") or data.get("local_datetime") or data.get("judul") or ""),
            "judul": data.get("judul"),
            "datetime": normalized.get("datetime"),
            "local_datetime": data.get("local_datetime") or data.get("date"),
            "time_zone": normalized.get("timezone"),
            "timezone": normalized.get("timezone"),
            "magnitude": data.get("magnitude"),
            "kedalaman": data.get("kedalaman"),
            "latitude": data.get("latitude") or data.get("lat"),
            "longitude": data.get("longitude") or data.get("lon"),
            "lokasi": data.get("lokasi") or data.get("kota_terdekat"),
            "kota_terdekat": data.get("kota_terdekat"),
            "tsunami": bool(data.get("berpotensi_tsunami", False)),
            "rekomendasi": normalized.get("rekomendasi"),
            "deskripsi": normalized.get("deskripsi"),
            "raw": data,
        }
        _cache_set("earthquake_latest", result)
        return result
    return {}


def get_earthquake_list(place_filter: Optional[str] = None, limit: int = 10) -> list[dict]:
    """Fetch recent earthquakes from GET /api/v2/earthquake-tsunami or /filter?search=..."""
    if not has_stakeholder_credentials():
        return []

    if place_filter and place_filter.strip():
        q = place_filter.strip()
        cache_key = f"earthquake_search:{q.lower()}"
        hit, cached = _cache_get(cache_key, TTL_EARTHQUAKE)
        if hit and isinstance(cached, list):
            return cached[:limit]

        filter_url = resolve_api_url("/api/v2/earthquake-tsunami/filter")
        res = call_api(filter_url, params={"search": q, "page": 1}, max_retries=1)
        raw_rows = res.get("data", []) if isinstance(res, dict) else []
        if isinstance(raw_rows, list) and raw_rows:
            rows = [_normalize_earthquake_item(r, api_url=filter_url) for r in raw_rows if isinstance(r, dict)]
            _cache_set(cache_key, rows)
            return rows[:limit]

    hit, cached = _cache_get("earthquake_list", TTL_EARTHQUAKE)
    if hit and isinstance(cached, list):
        rows = cached
    else:
        api_url = resolve_api_url("/api/v2/earthquake-tsunami")
        res = call_api(api_url, max_retries=1)
        raw_rows = res.get("data", []) if isinstance(res, dict) else (res if isinstance(res, list) else [])
        rows = [_normalize_earthquake_item(r, api_url=api_url) for r in raw_rows if isinstance(r, dict)]
        if rows:
            _cache_set("earthquake_list", rows)

    if place_filter and place_filter.strip():
        ql = place_filter.strip().lower()
        rows = [
            r for r in rows
            if ql in f"{r.get('judul', '')} {r.get('lokasi', '')} {r.get('kota_terdekat', '')} {r.get('wilayah', '')}".lower()
        ]
    return rows[:limit]


def get_earthquakes_by_min_magnitude(min_mag: float, max_pages: int = 4) -> dict:
    """Scan up to max_pages of GET /api/v2/earthquake-tsunami for events with magnitude >= min_mag."""
    if not has_stakeholder_credentials():
        return {
            "min_magnitude": min_mag,
            "events": [],
            "checked_count": 0,
            "max_seen": None,
            "available": False,
            "partial": False,
        }

    cache_key = f"earthquake_min_mag:{min_mag:.2f}:{max_pages}"
    hit, cached = _cache_get(cache_key, TTL_EARTHQUAKE)
    if hit and isinstance(cached, dict):
        return cached

    api_url = resolve_api_url("/api/v2/earthquake-tsunami")
    matched: list[dict] = []
    checked_count = 0
    max_seen: Optional[float] = None
    available = False
    partial = False

    for page in range(1, max_pages + 1):
        res = call_api(api_url, params={"page": page}, max_retries=1)
        if not isinstance(res, dict) or res.get("error"):
            partial = available
            break
        raw_rows = res.get("data")
        if not isinstance(raw_rows, list):
            partial = available
            break
        available = True
        if not raw_rows:
            break
        for r in raw_rows:
            if not isinstance(r, dict):
                continue
            item = _normalize_earthquake_item(r, api_url=api_url)
            checked_count += 1
            try:
                mag_val = float(str(item.get("magnitude")).replace(",", "."))
            except (TypeError, ValueError):
                continue
            if max_seen is None or mag_val > max_seen:
                max_seen = mag_val
            if mag_val >= min_mag:
                matched.append(item)
        if len(matched) >= 5:
            partial = page < max_pages
            break
    else:
        partial = available

    result = {
        "min_magnitude": min_mag,
        "events": matched,
        "checked_count": checked_count,
        "max_seen": max_seen,
        "available": available,
        "partial": partial,
    }
    if available:
        _cache_set(cache_key, result)
    return result


def get_geohazard_location_awareness(lat: float, lng: float) -> dict:
    """Point-in-polygon hazard lookup via public GET /api/public/geohazard/my-location (no auth)."""
    if not (-11.5 <= lat <= 6.5 and 94.5 <= lng <= 141.5):
        return {}

    cache_key = f"geohazard_loc:{lat:.3f},{lng:.3f}"
    hit, cached = _cache_get(cache_key, TTL_GEOHAZARD_LOCATION)
    if hit and isinstance(cached, dict):
        return cached

    try:
        api_url = resolve_api_url("/api/public/geohazard/my-location")
        res = call_api(
            api_url,
            params={"lat": lat, "lng": lng},
            max_retries=1,
            timeout=6.0,
            require_auth=False,
        )
        if isinstance(res, dict) and res.get("success") and isinstance(res.get("data"), dict):
            _cache_set(cache_key, res["data"])
            return res["data"]
    except Exception as exc:
        logger.warning("[MAGMA] Geohazard location awareness error: %s", exc)
    return {}


def get_ground_movement_list(place_filter: Optional[str] = None, limit: int = 10) -> list[dict]:
    """Fetch recent ground movement reports from GET /api/v2/ground-movement or /filter?search=..."""
    if not has_stakeholder_credentials():
        return []

    if place_filter and place_filter.strip():
        q = place_filter.strip()
        cache_key = f"ground_movement_search:{q.lower()}"
        hit, cached = _cache_get(cache_key, TTL_GROUND_MOVEMENT)
        if hit and isinstance(cached, list):
            return cached[:limit]

        filter_url = resolve_api_url("/api/v2/ground-movement/filter")
        res = call_api(filter_url, params={"search": q, "page": 1}, max_retries=1)
        raw_rows = res.get("data", []) if isinstance(res, dict) else []
        if isinstance(raw_rows, list) and raw_rows:
            rows = [_normalize_ground_movement_list_item(r) for r in raw_rows if isinstance(r, dict)]
            _cache_set(cache_key, rows)
            return rows[:limit]

    hit, cached = _cache_get("ground_movement_list", TTL_GROUND_MOVEMENT)
    if hit and isinstance(cached, list):
        rows = cached
    else:
        api_url = resolve_api_url("/api/v2/ground-movement")
        res = call_api(api_url, max_retries=1)
        raw_rows = res.get("data", []) if isinstance(res, dict) else (res if isinstance(res, list) else [])
        rows = [_normalize_ground_movement_list_item(r) for r in raw_rows if isinstance(r, dict)]
        if rows:
            _cache_set("ground_movement_list", rows)

    if place_filter and place_filter.strip():
        ql = place_filter.strip().lower()
        rows = [
            r for r in rows
            if ql in f"{r.get('judul', '')} {r.get('lokasi', '')} {r.get('kabupaten_kota', '')} {r.get('kabupaten', '')} {r.get('kecamatan', '')} {r.get('provinsi', '')}".lower()
        ]
    return rows[:limit]


def get_latest_ground_movement_data() -> dict:
    """Fetch latest ground movement / landslide report from GET /api/v2/ground-movement/latest."""
    if not has_stakeholder_credentials():
        return {}

    hit, cached = _cache_get("ground_movement_latest", TTL_GROUND_MOVEMENT)
    if hit and isinstance(cached, dict):
        return cached

    api_url = resolve_api_url("/api/v2/ground-movement/latest")
    res = call_api(api_url, max_retries=1)
    if isinstance(res, dict) and isinstance(res.get("data"), dict):
        data = res["data"]
        laporan = data.get("laporan") or {}
        tanggapan = data.get("tanggapan") or {}
        report_id = str(laporan.get("id") or data.get("id") or laporan.get("judul") or "")

        # Enrich missing coordinates & administrative area from cached list if available
        lat = laporan.get("latitude") or data.get("latitude")
        lon = laporan.get("longitude") or data.get("longitude")
        kab = laporan.get("kabupaten_kota") or laporan.get("kabupaten") or laporan.get("kota")
        prov = laporan.get("provinsi")
        lokasi = _format_area_label(laporan.get("kecamatan"), kab, prov)

        if report_id and (lat is None or not lokasi):
            list_hit, list_rows = _cache_get("ground_movement_list", TTL_GROUND_MOVEMENT)
            if not list_hit:
                list_rows = get_ground_movement_list(limit=5)
            matched = next((r for r in (list_rows or []) if str(r.get("id")) == report_id), None)
            if matched:
                lat = lat if lat is not None else matched.get("latitude")
                lon = lon if lon is not None else matched.get("longitude")
                kab = kab or matched.get("kabupaten_kota") or matched.get("kabupaten")
                prov = prov or matched.get("provinsi")
                lokasi = lokasi or matched.get("lokasi")

        rek_raw = data.get("rekomendasi") or tanggapan.get("rekomendasi")
        clean_rek = clean_magma_html(rek_raw)
        result = {
            "source": MAGMA_SOURCE,
            "source_url": _share_url(data),
            "api_url": api_url,
            "id": report_id,
            "judul": laporan.get("judul"),
            "datetime": laporan.get("local_datetime") or laporan.get("tanggal"),
            "local_datetime": laporan.get("local_datetime") or laporan.get("tanggal"),
            "time_zone": laporan.get("time_zone") or "WIB",
            "timezone": laporan.get("time_zone") or "WIB",
            "pelapor": laporan.get("pelapor"),
            "deskripsi": clean_magma_html(laporan.get("deskripsi")),
            "tingkat_kerentanan": laporan.get("tingkat_kerentanan"),
            "latitude": lat,
            "longitude": lon,
            "kabupaten": kab,
            "provinsi": prov,
            "lokasi": lokasi,
            "tipe": tanggapan.get("tipe"),
            "dampak": tanggapan.get("dampak"),
            "kondisi": tanggapan.get("kondisi"),
            "rekomendasi": clean_rek,
            "raw": data,
        }
        _cache_set("ground_movement_latest", result)
        return result
    return {}
