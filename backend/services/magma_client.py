"""Clean MAGMA Indonesia API client with automatic local PVMBG dataset & BMKG public fallbacks.

When MAGMA Stakeholder API credentials (`APP_ID`, `SECRET_KEY`) are configured,
live MAGMA endpoints are queried first. When credentials are not yet set (e.g.,
pre-hackathon testing) or upstream is unavailable, LAVA seamlessly falls back to:
- Curated PVMBG active volcano catalog (`FALLBACK_VOLCANO_CATALOG`)
- Local VEN & eruption datasets (`data/ven_observations.json`, `data/eruptions.json`)
- Live public BMKG TEWS earthquake feeds (`autogempa.json`, `gempaterkini.json`)
"""

from __future__ import annotations

import json
import logging
import random
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional

import requests

from core.config import settings
from services.local_dataset_loader import (
    get_local_earthquakes,
    get_local_eruptions_by_volcano,
    get_local_ground_movements,
    get_local_var_by_volcano,
    get_local_ven_records,
    get_local_volcano_catalog,
)
from services.magma_auth import auto_login, get_auth_header

logger = logging.getLogger(__name__)

BASE_URL = settings.MAGMA_BASE_URL
CACHE_FILE = Path(__file__).resolve().parent.parent / "volcano_cache.json"
CACHE_TTL = timedelta(hours=1)

_session = requests.Session()


def has_stakeholder_credentials() -> bool:
    return bool(settings.MAGMA_APP_ID and settings.MAGMA_SECRET_KEY)


def resolve_api_url(api_url: str) -> str:
    base_url = settings.MAGMA_BASE_URL.rstrip("/")
    if api_url.startswith("/"):
        return f"{base_url}{api_url}"
    return api_url.replace("{{url}}", base_url)


def call_api(
    api_url: str,
    method: str = "GET",
    params: Optional[dict] = None,
    body: Optional[Any] = None,
    max_retries: int = 2,
    backoff: float = 1.5,
) -> Any:
    _session.headers.update(get_auth_header())
    method = method.upper()
    params = params or {}

    for attempt in range(max_retries):
        try:
            if method == "POST":
                response = _session.post(api_url, json=body, params=params, timeout=15)
            elif method == "PUT":
                response = _session.put(api_url, json=body, params=params, timeout=15)
            elif method == "DELETE":
                response = _session.delete(api_url, params=params, timeout=15)
            else:
                kwargs: dict[str, Any] = {"params": params, "timeout": 15}
                if body not in ({}, [], None):
                    kwargs["json"] = body
                response = _session.get(api_url, **kwargs)

            if response.status_code == 401 and has_stakeholder_credentials() and auto_login():
                _session.headers.update(get_auth_header())
                continue

            response.raise_for_status()
            return response.json()
        except Exception as exc:
            if attempt < max_retries - 1:
                time.sleep(backoff ** attempt + random.uniform(0, 0.25))
            else:
                logger.warning("[MAGMA] call_api failed for %s: %s", api_url, exc)
                return {"error": str(exc), "api_url": api_url}
    return {"error": "max_retries_exceeded", "api_url": api_url}


def fetch_api_simple(api_url: str) -> Any:
    _session.headers.update(get_auth_header())
    try:
        response = _session.get(api_url, timeout=12)
        if response.status_code == 401 and has_stakeholder_credentials() and auto_login():
            _session.headers.update(get_auth_header())
            response = _session.get(api_url, timeout=12)
        response.raise_for_status()
        return response.json()
    except Exception as exc:
        logger.warning("[MAGMA] fetch_api_simple failed for %s: %s", api_url, exc)
        return {"error": str(exc), "api_url": api_url}


def save_volcano_cache(data: list[dict]) -> None:
    try:
        payload = {"timestamp": datetime.utcnow().isoformat(), "data": data}
        CACHE_FILE.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    except Exception as exc:
        logger.debug("[MAGMA] Cache save skipped: %s", exc)


def load_volcano_cache() -> Optional[list[dict]]:
    if not CACHE_FILE.exists():
        return None
    try:
        payload = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        timestamp = datetime.fromisoformat(payload["timestamp"])
        if datetime.utcnow() - timestamp < CACHE_TTL:
            return payload.get("data")
    except Exception as exc:
        logger.debug("[MAGMA] Cache load failed: %s", exc)
    return None


def get_mount_code() -> list[dict]:
    """Fetch official volcano list from MAGMA Stakeholder API, falling back to cache or local MAGMA CSV catalog."""
    if has_stakeholder_credentials():
        api_url = resolve_api_url("/api/v2/volcano/list")
        data = fetch_api_simple(api_url)
        if isinstance(data, list) and data:
            save_volcano_cache(data)
            return data
        if isinstance(data, dict) and isinstance(data.get("data"), list) and data["data"]:
            save_volcano_cache(data["data"])
            return data["data"]

    return load_volcano_cache() or get_local_volcano_catalog()


def get_volcano_var_data(volcano_code: str, volcano_name: Optional[str] = None) -> Optional[dict]:
    """Fetch latest VAR (Volcano Activity Report) from MAGMA API or local `magma_indonesia_*.csv`."""
    if has_stakeholder_credentials() and volcano_code:
        url = resolve_api_url(f"/api/v2/volcano/var/{volcano_code.strip().upper()}")
        res = fetch_api_simple(url)
        if isinstance(res, dict) and isinstance(res.get("data"), list) and res["data"]:
            return res["data"][0]
        if isinstance(res, list) and res:
            return res[0]
        if isinstance(res, dict) and not res.get("error"):
            return res

    return get_local_var_by_volcano(volcano_code=volcano_code, volcano_name=volcano_name)


def get_latest_eruptions(limit: int = 10) -> list[dict]:
    """Fetch latest Volcano Eruption Notices (VEN), falling back to local PVMBG dataset in `data/`."""
    if has_stakeholder_credentials():
        api_url = resolve_api_url("/api/v2/volcano/ven")
        payload = call_api(api_url, params={"page": 1}, max_retries=1)
        if isinstance(payload, dict) and isinstance(payload.get("data"), list) and payload["data"]:
            return payload["data"][:limit]
        if isinstance(payload, list) and payload:
            return payload[:limit]

    return get_local_ven_records(limit=limit)


def get_volcano_eruptions_by_code(
    volcano_code: Optional[str],
    volcano_name: Optional[str] = None,
    limit: int = 10,
) -> list[dict]:
    """Fetch eruption records for a specific volcano, falling back to `data/ven_observations.json` + `data/eruptions.json`."""
    if has_stakeholder_credentials() and volcano_code:
        api_url = resolve_api_url("/api/v2/volcano/ven/filter")
        resp = call_api(api_url, method="GET", params={"code": volcano_code.strip().upper()}, max_retries=1)
        v_data = resp.get("data", []) if isinstance(resp, dict) else []
        if isinstance(v_data, list) and v_data:
            return v_data[:limit]

    return get_local_eruptions_by_volcano(volcano_code=volcano_code, volcano_name=volcano_name, limit=limit)


def get_today_eruption_events(max_pages: int = 5) -> dict:
    today = datetime.now().strftime("%Y-%m-%d")
    if has_stakeholder_credentials():
        events: list[dict] = []
        api_url = resolve_api_url("/api/v2/volcano/ven")
        for page in range(1, max_pages + 1):
            payload = call_api(api_url, params={"page": page}, max_retries=1)
            if not isinstance(payload, dict) or payload.get("error"):
                break
            rows = payload.get("data") or []
            if not rows:
                break
            events.extend(row for row in rows if row.get("local_date") == today)
            if any(row.get("local_date") and row.get("local_date") < today for row in rows):
                break
        if events:
            return {"date": today, "events": events, "source": "MAGMA Stakeholder API"}

    # Fallback to local VEN dataset in data/
    local_rows = get_local_ven_records(limit=30)
    today_local = [r for r in local_rows if r.get("local_date") == today]
    if today_local:
        return {"date": today, "events": today_local, "source": "MAGMA Indonesia (Portal VEN Publik)"}
    # If tested on a future date, return the latest date present in local dataset
    if local_rows:
        latest_date = local_rows[0].get("local_date") or today
        latest_rows = [r for r in local_rows if r.get("local_date") == latest_date]
        return {"date": latest_date, "events": latest_rows, "source": "MAGMA Indonesia (Dataset VEN Lokal)"}
    return {"date": today, "events": [], "source": "local"}


def _parse_bmkg_coords(coord_str: Optional[str]) -> tuple[Optional[float], Optional[float]]:
    if not coord_str or "," not in coord_str:
        return None, None
    try:
        lat_s, lon_s = coord_str.split(",", 1)
        return float(lat_s.strip()), float(lon_s.strip())
    except Exception:
        return None, None


def get_latest_earthquake_data() -> dict:
    """Fetch latest earthquake from MAGMA v2, falling back to live public BMKG TEWS API."""
    if has_stakeholder_credentials():
        api_url = resolve_api_url("/api/v2/earthquake-tsunami/latest")
        res = call_api(api_url, max_retries=1)
        if isinstance(res, dict) and res.get("success") and res.get("data"):
            data = res["data"]
            return {
                "source": "MAGMA ESDM",
                "api_url": api_url,
                "id": str(data.get("id") or data.get("local_datetime") or data.get("judul") or ""),
                "judul": data.get("judul"),
                "datetime": data.get("local_datetime") or data.get("date"),
                "timezone": data.get("time_zone") or data.get("zone") or "WIB",
                "magnitude": data.get("magnitude"),
                "kedalaman": data.get("kedalaman"),
                "latitude": data.get("latitude") or data.get("lat"),
                "longitude": data.get("longitude") or data.get("lon"),
                "lokasi": data.get("lokasi"),
                "kota_terdekat": data.get("kota_terdekat"),
                "tsunami": bool(data.get("berpotensi_tsunami", False)),
                "rekomendasi": data.get("rekomendasi"),
                "deskripsi": data.get("deskripsi"),
                "raw": data,
            }

    try:
        bmkg_resp = requests.get("https://data.bmkg.go.id/DataMKG/TEWS/autogempa.json", timeout=6)
        if bmkg_resp.status_code == 200:
            eq = bmkg_resp.json().get("Infogempa", {}).get("gempa", {})
            if eq:
                potensi = str(eq.get("Potensi") or "")
                potensi_l = potensi.lower()
                is_tsunami = ("berpotensi tsunami" in potensi_l) and ("tidak berpotensi tsunami" not in potensi_l)
                lat, lon = _parse_bmkg_coords(eq.get("Coordinates"))
                return {
                    "source": "BMKG",
                    "api_url": "https://data.bmkg.go.id/DataMKG/TEWS/autogempa.json",
                    "id": str(eq.get("DateTime") or f"{eq.get('Tanggal')}-{eq.get('Jam')}"),
                    "judul": f"Gempa Mag {eq.get('Magnitude')} di {eq.get('Wilayah')}",
                    "datetime": f"{eq.get('Tanggal')} {eq.get('Jam')}",
                    "timezone": "WIB",
                    "magnitude": eq.get("Magnitude"),
                    "kedalaman": eq.get("Kedalaman"),
                    "latitude": lat,
                    "longitude": lon,
                    "lokasi": eq.get("Wilayah"),
                    "kota_terdekat": eq.get("Wilayah"),
                    "tsunami": is_tsunami,
                    "rekomendasi": potensi,
                    "deskripsi": f"Pusat gempa: {eq.get('Wilayah')}. Dirasakan: {eq.get('Dirasakan', '-')}",
                    "raw": eq,
                }
    except Exception as exc:
        logger.warning("[MAGMA] BMKG autogempa fallback error: %s", exc)

    return {}


def get_earthquake_list() -> list[dict]:
    """Fetch recent earthquakes from MAGMA v2, falling back to live public BMKG `gempaterkini.json`."""
    if has_stakeholder_credentials():
        api_url = resolve_api_url("/api/v2/earthquake-tsunami")
        res = call_api(api_url, max_retries=1)
        if isinstance(res, dict) and isinstance(res.get("data"), list) and res["data"]:
            return res["data"]
        if isinstance(res, list) and res:
            return res

    try:
        bmkg_resp = requests.get("https://data.bmkg.go.id/DataMKG/TEWS/gempaterkini.json", timeout=6)
        if bmkg_resp.status_code == 200:
            rows = bmkg_resp.json().get("Infogempa", {}).get("gempa", [])
            if isinstance(rows, list):
                return [
                    {
                        "judul": f"Gempa di {r.get('Wilayah')}",
                        "local_datetime": f"{r.get('Tanggal')} {r.get('Jam')}",
                        "magnitude": r.get("Magnitude"),
                        "kedalaman": r.get("Kedalaman"),
                        "lokasi": r.get("Wilayah"),
                        "potensi": r.get("Potensi"),
                        "source": "BMKG",
                    }
                    for r in rows[:10]
                ]
    except Exception as exc:
        logger.warning("[MAGMA] BMKG gempaterkini fallback error: %s", exc)

    return get_local_earthquakes(limit=10)


def get_geohazard_location_awareness(lat: float, lng: float) -> dict:
    if not has_stakeholder_credentials():
        return {}
    try:
        api_url = resolve_api_url(f"/api/public/geohazard/my-location?lat={lat}&lng={lng}")
        res = call_api(api_url, max_retries=1)
        if isinstance(res, dict) and res.get("success") and isinstance(res.get("data"), dict):
            return res["data"]
    except Exception as exc:
        logger.warning("[MAGMA] Geohazard location awareness error: %s", exc)
    return {}


def get_latest_ground_movement_data() -> dict:
    if has_stakeholder_credentials():
        api_url = resolve_api_url("/api/v2/ground-movement/latest")
        res = call_api(api_url, max_retries=1)
        if isinstance(res, dict) and isinstance(res.get("data"), dict):
            data = res["data"]
            laporan = data.get("laporan") or {}
            tanggapan = data.get("tanggapan") or {}
            return {
                "source": "Badan Geologi (PVMBG)",
                "api_url": api_url,
                "id": str(laporan.get("id") or data.get("id") or laporan.get("judul") or ""),
                "judul": laporan.get("judul"),
                "datetime": laporan.get("local_datetime") or laporan.get("tanggal"),
                "pelapor": laporan.get("pelapor"),
                "deskripsi": laporan.get("deskripsi"),
                "tingkat_kerentanan": laporan.get("tingkat_kerentanan"),
                "latitude": laporan.get("latitude") or data.get("latitude"),
                "longitude": laporan.get("longitude") or data.get("longitude"),
                "kabupaten": laporan.get("kabupaten") or laporan.get("kota"),
                "provinsi": laporan.get("provinsi"),
                "tipe": tanggapan.get("tipe"),
                "dampak": tanggapan.get("dampak"),
                "kondisi": tanggapan.get("kondisi"),
                "rekomendasi": data.get("rekomendasi") or tanggapan.get("rekomendasi"),
                "raw": data,
            }

    local_gms = get_local_ground_movements(limit=1)
    return local_gms[0] if local_gms else {}


def get_ground_movement_list(place_filter: Optional[str] = None, limit: int = 10) -> list[dict]:
    if has_stakeholder_credentials() and not place_filter:
        api_url = resolve_api_url("/api/v2/ground-movement")
        res = call_api(api_url, max_retries=1)
        if isinstance(res, dict) and isinstance(res.get("data"), list) and res["data"]:
            return res["data"][:limit]
        if isinstance(res, list) and res:
            return res[:limit]

    return get_local_ground_movements(place_filter=place_filter, limit=limit)
