"""Unified Local MAGMA Indonesia Dataset Loader (`magma_indonesia_*.csv`, `ven_observations.json`, `eruptions.json`).

Parses all 18 categories from the exported MAGMA Indonesia CSV (5,100+ rows):
- status_gunung_api, ringkasan_status, riwayat_status_gunung_api, klasifikasi_gunung_api
- VAR (Volcano Activity Reports + official recommendations)
- VEN (Volcano Eruption Notices) + ven_observations.json + eruptions.json
- VONA (Volcano Observatory Notice for Aviation)
- gempa_bumi_tsunami (PVMBG geological earthquake studies)
- gerakan_tanah (PVMBG landslide/ground movement emergency response reports)
- glosarium (official PVMBG/MAGMA glossary)
- CCTV, seismograf, peta_KRB, statistik_letusan, informasi_publik, pedoman_status_gunung_api

Loaded lazily and cached in memory with file-mtime invalidation (<1 ms per query after initial ~60 ms load).
"""

from __future__ import annotations

import csv
import json
import logging
import os
import re
from collections import Counter
from pathlib import Path
from typing import Any, Optional

from rapidfuzz import fuzz

logger = logging.getLogger(__name__)

# Minimal baseline coordinates if CSV is not present
FALLBACK_VOLCANO_CATALOG: list[dict[str, Any]] = [
    {"ga_code": "MER", "ga_nama_gapi": "Merapi", "ga_status": 3, "ga_prov_gapi": "DI Yogyakarta, Jawa Tengah", "ga_kab_gapi": "Sleman, Magelang, Boyolali, Klaten", "ga_lat_gapi": -7.541, "ga_lon_gapi": 110.446, "ga_elev_gapi": 2968},
    {"ga_code": "SMR", "ga_nama_gapi": "Semeru", "ga_status": 3, "ga_prov_gapi": "Jawa Timur", "ga_kab_gapi": "Lumajang, Malang", "ga_lat_gapi": -8.108, "ga_lon_gapi": 112.922, "ga_elev_gapi": 3676},
    {"ga_code": "AWU", "ga_nama_gapi": "Awu", "ga_status": 3, "ga_prov_gapi": "Sulawesi Utara", "ga_kab_gapi": "Kepulauan Sangihe", "ga_lat_gapi": 3.689, "ga_lon_gapi": 125.447, "ga_elev_gapi": 1320},
    {"ga_code": "IBU", "ga_nama_gapi": "Ibu", "ga_status": 2, "ga_prov_gapi": "Maluku Utara", "ga_kab_gapi": "Halmahera Barat", "ga_lat_gapi": 1.488, "ga_lon_gapi": 127.630, "ga_elev_gapi": 1325},
    {"ga_code": "KAR", "ga_nama_gapi": "Karangetang", "ga_status": 2, "ga_prov_gapi": "Sulawesi Utara", "ga_kab_gapi": "Kepulauan Siau Tagulandang Biaro", "ga_lat_gapi": 2.781, "ga_lon_gapi": 125.407, "ga_elev_gapi": 1784},
    {"ga_code": "MAR", "ga_nama_gapi": "Marapi", "ga_status": 2, "ga_prov_gapi": "Sumatera Barat", "ga_kab_gapi": "Agam, Tanah Datar", "ga_lat_gapi": -0.381, "ga_lon_gapi": 100.473, "ga_elev_gapi": 2891},
    {"ga_code": "TPR", "ga_nama_gapi": "Tangkuban Parahu", "ga_status": 1, "ga_prov_gapi": "Jawa Barat", "ga_kab_gapi": "Bandung Barat, Subang", "ga_lat_gapi": -6.770, "ga_lon_gapi": 107.600, "ga_elev_gapi": 2084},
]

_STATUS_TEXT = {
    1: "Level I (Normal)",
    2: "Level II (Waspada)",
    3: "Level III (Siaga)",
    4: "Level IV (Awas)",
}

# In-memory cache keyed by directory signature
_CACHE: dict[str, Any] = {"sig": None, "store": None}


def resolve_data_dir() -> Optional[Path]:
    candidates = [
        Path(os.getenv("LAVA_DATA_DIR", "")) if os.getenv("LAVA_DATA_DIR") else None,
        Path("/app/data"),
        Path(__file__).resolve().parent.parent.parent / "data",
        Path(__file__).resolve().parent.parent / "data",
    ]
    for path in candidates:
        if path and path.is_dir():
            return path
    return None


def _parse_level_int(raw: Optional[str]) -> Optional[int]:
    if not raw:
        return None
    low = str(raw).lower()
    if "awas" in low or "level iv" in low or "level 4" in low:
        return 4
    if "siaga" in low or "level iii" in low or "level 3" in low:
        return 3
    if "waspada" in low or "level ii" in low or "level 2" in low:
        return 2
    if "normal" in low or "level i" in low or "level 1" in low:
        return 1
    return None


def _to_float(val: Any) -> Optional[float]:
    if val in (None, ""):
        return None
    try:
        return float(str(val).replace(",", ".").strip())
    except (TypeError, ValueError):
        return None


def _clean_vname(name: Optional[str]) -> str:
    return re.sub(r"^(?:gunung(?:\s+api)?|g\.|gn\.)\s+", "", str(name or "").strip(), flags=re.I).strip()


def _norm_key(name: Optional[str]) -> str:
    return re.sub(r"\s+", " ", _clean_vname(name).lower()).strip()


def _split_lokasi(lokasi: Optional[str], regional: Optional[str] = None) -> tuple[str, str]:
    """Split MAGMA `lokasi` string into (regency, province) cleanly."""
    loc = (lokasi or "").strip()
    if not loc:
        return "", (regional or "").strip()
    parts = [p.strip() for p in loc.split(",") if p.strip()]
    if len(parts) >= 2:
        return ", ".join(parts[:-1]), parts[-1]
    return loc, (regional or "").strip()


def _find_magma_csv(data_dir: Path) -> Optional[Path]:
    csvs = sorted(data_dir.glob("magma_indonesia*.csv"), reverse=True)
    return csvs[0] if csvs else None


def _read_json_list(data_dir: Path, filename: str) -> list[dict[str, Any]]:
    fp = data_dir / filename
    if not fp.is_file():
        return []
    try:
        raw = json.loads(fp.read_text(encoding="utf-8"))
        return raw if isinstance(raw, list) else []
    except Exception as exc:
        logger.warning("[LOCAL_DATA] Failed reading %s: %s", fp, exc)
        return []


def _load_store() -> dict[str, Any]:
    data_dir = resolve_data_dir()
    if not data_dir:
        return {
            "volcanoes": FALLBACK_VOLCANO_CATALOG,
            "by_cat": {},
            "var_latest_by_name": {},
            "var_latest_by_code": {},
            "ven_all": [],
            "vona": [],
            "earthquakes": [],
            "ground_movements": [],
            "glossary": [],
            "cctv": [],
            "seismograf": [],
            "peta_krb": [],
            "status_history": [],
            "klasifikasi": [],
            "statistik_letusan": [],
            "ringkasan_status": {},
            "informasi_publik": [],
            "csv_filename": None,
        }

    csv_path = _find_magma_csv(data_dir)
    sig_parts = []
    for p in [csv_path, data_dir / "ven_observations.json", data_dir / "eruptions.json"]:
        if p and p.is_file():
            st = p.stat()
            sig_parts.append((p.name, st.st_mtime_ns, st.st_size))
    sig = tuple(sig_parts)

    if _CACHE["sig"] == sig and _CACHE["store"] is not None:
        return _CACHE["store"]

    by_cat: dict[str, list[dict[str, str]]] = {}
    if csv_path:
        try:
            with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
                for row in csv.DictReader(f):
                    cat = (row.get("kategori") or "").strip()
                    by_cat.setdefault(cat, []).append(row)
            logger.info("[LOCAL_DATA] Loaded %s (%s categories)", csv_path.name, len(by_cat))
        except Exception as exc:
            logger.error("[LOCAL_DATA] Failed reading %s: %s", csv_path, exc)

    # 1. Build rich volcano metadata index across klasifikasi, status_gunung_api, VAR, CCTV, VEN, riwayat
    code_by_name: dict[str, str] = {}
    for fb in FALLBACK_VOLCANO_CATALOG:
        code_by_name[_norm_key(fb["ga_nama_gapi"])] = fb["ga_code"].upper()

    for cat in ("status_gunung_api", "riwayat_status_gunung_api", "CCTV", "VEN", "VONA"):
        for r in by_cat.get(cat, []):
            nm = _norm_key(r.get("nama_gunung_api"))
            cd = (r.get("code_ga") or "").strip().upper()
            if nm and cd and nm not in code_by_name:
                code_by_name[nm] = cd

    klas_by_name: dict[str, dict[str, str]] = {}
    for r in by_cat.get("klasifikasi_gunung_api", []):
        nm = _norm_key(r.get("nama_gunung_api"))
        if nm:
            klas_by_name[nm] = r

    # Latest VAR per volcano
    var_latest_by_name: dict[str, dict[str, Any]] = {}
    for r in by_cat.get("VAR", []):
        nm = _norm_key(r.get("nama_gunung_api"))
        if not nm:
            continue
        dt = r.get("local_date") or r.get("tanggal_laporan") or ""
        prev = var_latest_by_name.get(nm)
        if prev is None or dt > (prev.get("local_date") or prev.get("tanggal_laporan") or ""):
            var_latest_by_name[nm] = r

    # Assemble complete monitored volcano catalog (status_gunung_api + VAR + fallback)
    volcano_map: dict[str, dict[str, Any]] = {}

    for r in by_cat.get("status_gunung_api", []):
        clean_nm = _clean_vname(r.get("nama_gunung_api"))
        nk = _norm_key(clean_nm)
        if not nk:
            continue
        klas = klas_by_name.get(nk, {})
        reg, prov = _split_lokasi(r.get("lokasi"), klas.get("regional"))
        code = (r.get("code_ga") or code_by_name.get(nk) or clean_nm[:3]).upper()
        code_by_name[nk] = code
        lvl = _parse_level_int(r.get("tingkat_aktivitas")) or 1
        volcano_map[nk] = {
            "ga_code": code,
            "ga_nama_gapi": clean_nm,
            "ga_status": lvl,
            "ga_prov_gapi": prov,
            "ga_kab_gapi": reg,
            "ga_lat_gapi": _to_float(r.get("latitude")) or _to_float(klas.get("latitude")),
            "ga_lon_gapi": _to_float(r.get("longitude")) or _to_float(klas.get("longitude")),
            "ga_elev_gapi": _to_float(r.get("elevation")),
            "ga_tipe": klas.get("tipe_gunung_api"),
            "ga_regional": klas.get("regional"),
            "status_since": r.get("tanggal_laporan") or r.get("local_date"),
            "status_days": r.get("lama_hari"),
            "source_url": r.get("source_url"),
        }

    # Add remaining monitored volcanoes present in VAR (mostly Level I Normal)
    for nk, r in var_latest_by_name.items():
        if nk in volcano_map:
            continue
        clean_nm = _clean_vname(r.get("nama_gunung_api"))
        klas = klas_by_name.get(nk, {})
        code = (r.get("code_ga") or code_by_name.get(nk) or clean_nm[:3]).upper()
        code_by_name[nk] = code
        lvl = _parse_level_int(r.get("tingkat_aktivitas")) or 1
        reg, prov = _split_lokasi(r.get("lokasi"), klas.get("regional"))
        volcano_map[nk] = {
            "ga_code": code,
            "ga_nama_gapi": clean_nm,
            "ga_status": lvl,
            "ga_prov_gapi": prov,
            "ga_kab_gapi": reg,
            "ga_lat_gapi": _to_float(klas.get("latitude")),
            "ga_lon_gapi": _to_float(klas.get("longitude")),
            "ga_elev_gapi": None,
            "ga_tipe": klas.get("tipe_gunung_api"),
            "ga_regional": klas.get("regional"),
            "source_url": r.get("source_url"),
        }

    # Enrich missing coordinates from FALLBACK_VOLCANO_CATALOG
    for fb in FALLBACK_VOLCANO_CATALOG:
        nk = _norm_key(fb["ga_nama_gapi"])
        if nk not in volcano_map:
            volcano_map[nk] = fb.copy()
        else:
            if volcano_map[nk].get("ga_lat_gapi") is None:
                volcano_map[nk]["ga_lat_gapi"] = fb["ga_lat_gapi"]
                volcano_map[nk]["ga_lon_gapi"] = fb["ga_lon_gapi"]
            if not volcano_map[nk].get("ga_prov_gapi"):
                volcano_map[nk]["ga_prov_gapi"] = fb["ga_prov_gapi"]

    volcanoes = sorted(volcano_map.values(), key=lambda x: (-int(x.get("ga_status") or 0), x.get("ga_nama_gapi") or ""))
    volcano_by_code = {str(v.get("ga_code") or "").upper(): v for v in volcanoes}

    var_latest_by_code: dict[str, dict[str, Any]] = {}
    for nk, r in var_latest_by_name.items():
        cd = (r.get("code_ga") or code_by_name.get(nk) or "").upper()
        if cd:
            var_latest_by_code[cd] = r

    # 2. Merge & normalize ALL VEN eruption records (ven_observations.json -> CSV VEN -> eruptions.json)
    ven_all: list[dict[str, Any]] = []
    seen_ven: set[tuple[str, str]] = set()

    def _add_ven(rec: dict[str, Any]):
        key = (_norm_key(rec.get("nama_gunung_api")), f"{rec.get('local_date', '')} {(rec.get('local_time') or '')[:5]}")
        if key not in seen_ven:
            seen_ven.add(key)
            ven_all.append(rec)

    # 2a. ven_observations.json (richest today's public VEN)
    for idx, item in enumerate(_read_json_list(data_dir, "ven_observations.json"), 1):
        name = _clean_vname(item.get("nama_gunung_api"))
        vmeta = volcano_map.get(_norm_key(name), {})
        code = (vmeta.get("ga_code") or code_by_name.get(_norm_key(name)) or name[:3]).upper()
        level = int(vmeta.get("ga_status") or 2)
        kolom = item.get("kolom_abu") or {}
        seismo = item.get("seismogram") or {}
        dt_local = item.get("local_datetime") or f"{item.get('local_date', '')} {item.get('local_time', '')}".strip()
        tz = item.get("time_zone") or "WIB"
        if kolom.get("teramati") and kolom.get("tinggi_di_atas_puncak_m"):
            visual = (
                f"Terjadi erupsi Gunung {name} pada {dt_local} {tz} dengan tinggi kolom abu teramati ± {kolom['tinggi_di_atas_puncak_m']} m "
                f"di atas puncak"
                + (f" (± {kolom['tinggi_di_atas_permukaan_laut_m']} m dpl)" if kolom.get("tinggi_di_atas_permukaan_laut_m") else "")
                + "."
            )
            extras = [x for x in (
                f"berwarna {kolom['warna']}" if kolom.get("warna") else None,
                f"intensitas {kolom['intensitas']}" if kolom.get("intensitas") else None,
                f"arah {', '.join(kolom['arah'])}" if kolom.get("arah") else None,
            ) if x]
            if extras:
                visual += " Kolom abu " + ", ".join(extras) + "."
        else:
            visual = f"Terjadi erupsi Gunung {name} pada {dt_local} {tz} (visual kolom abu tidak teramati)."
        if seismo.get("amplitudo_maksimum_mm") or seismo.get("durasi_sementara_detik"):
            visual += (
                f" Terekam di seismogram dengan amplitudo maksimum {seismo.get('amplitudo_maksimum_mm', '-')} mm "
                f"dan durasi {seismo.get('durasi_sementara_detik', '-')} detik."
            )
        _add_ven({
            "id": f"ven-obs-{code}-{item.get('local_date')}-{idx}",
            "code_ga": code,
            "nama_gunung_api": name,
            "lokasi": item.get("lokasi") or f"{vmeta.get('ga_kab_gapi', '')}, {vmeta.get('ga_prov_gapi', '')}".strip(", "),
            "latitude": vmeta.get("ga_lat_gapi"),
            "longitude": vmeta.get("ga_lon_gapi"),
            "local_date": item.get("local_date") or "",
            "local_time": item.get("local_time") or "",
            "local_datetime": dt_local,
            "time_zone": tz,
            "tingkat_aktivitas": _STATUS_TEXT.get(level, f"Level {level}"),
            "pelapor": item.get("pelapor"),
            "deskripsi": {"visual": visual},
            "rekomendasi": (var_latest_by_name.get(_norm_key(name)) or {}).get("rekomendasi")
            or f"Hindari radius bahaya resmi PVMBG sekitar Gunung {name} dan patuhi arahan BPBD setempat.",
            "kolom_abu": kolom,
            "seismogram": seismo,
            "source": "MAGMA Indonesia (Portal VEN)",
            "source_url": item.get("source_url"),
        })

    # 2b. CSV VEN (308 rows across all volcanoes, sorted newest first)
    csv_vens = sorted(
        by_cat.get("VEN", []),
        key=lambda r: (r.get("local_datetime") or r.get("local_date") or r.get("tanggal_laporan") or ""),
        reverse=True,
    )
    for idx, r in enumerate(csv_vens, 1):
        name = _clean_vname(r.get("nama_gunung_api"))
        vmeta = volcano_map.get(_norm_key(name), {})
        code = (r.get("code_ga") or vmeta.get("ga_code") or name[:3]).upper()
        level = _parse_level_int(r.get("tingkat_aktivitas")) or int(vmeta.get("ga_status") or 2)
        _add_ven({
            "id": r.get("record_key") or f"csv-ven-{code}-{idx}",
            "code_ga": code,
            "nama_gunung_api": name,
            "lokasi": r.get("lokasi") or f"{vmeta.get('ga_kab_gapi', '')}, {vmeta.get('ga_prov_gapi', '')}".strip(", "),
            "latitude": _to_float(r.get("latitude")) or vmeta.get("ga_lat_gapi"),
            "longitude": _to_float(r.get("longitude")) or vmeta.get("ga_lon_gapi"),
            "local_date": r.get("local_date") or r.get("tanggal_laporan") or "",
            "local_time": r.get("local_time") or "",
            "local_datetime": r.get("local_datetime") or r.get("tanggal_laporan") or "",
            "time_zone": r.get("time_zone") or "WIB",
            "tingkat_aktivitas": r.get("tingkat_aktivitas") or _STATUS_TEXT.get(level, f"Level {level}"),
            "pelapor": r.get("pelapor"),
            "foto": r.get("foto"),
            "deskripsi": {"visual": r.get("deskripsi") or ""},
            "rekomendasi": r.get("rekomendasi")
            or (var_latest_by_name.get(_norm_key(name)) or {}).get("rekomendasi")
            or f"Hindari radius bahaya resmi PVMBG sekitar Gunung {name} dan patuhi arahan BPBD setempat.",
            "source": "MAGMA Indonesia (VEN)",
            "source_url": r.get("source_url"),
        })

    # 2c. eruptions.json (Mitigasi.com historical supplement)
    for idx, item in enumerate(_read_json_list(data_dir, "eruptions.json"), 1):
        name = _clean_vname(item.get("nama_gunung_api"))
        vmeta = volcano_map.get(_norm_key(name), {})
        code = (item.get("code_ga") or vmeta.get("ga_code") or name[:3]).upper()
        obs = str(item.get("observed_at") or "")
        l_date, l_time = obs[:10], obs[11:16]
        ash_m = item.get("ash_column_m_above_summit")
        dur = item.get("duration_seconds")
        vis = (
            f"Tercatat erupsi Gunung {name} pada {obs}"
            + (f" dengan kolom abu ± {ash_m} m di atas puncak" if ash_m else " (kolom abu tidak teramati)")
            + (f", durasi {dur} detik." if dur else ".")
        )
        _add_ven({
            "id": f"mitigasi-{code}-{obs}-{idx}",
            "code_ga": code,
            "nama_gunung_api": name,
            "lokasi": f"{vmeta.get('ga_kab_gapi', '')}, {vmeta.get('ga_prov_gapi', '')}".strip(", "),
            "latitude": vmeta.get("ga_lat_gapi"),
            "longitude": vmeta.get("ga_lon_gapi"),
            "local_date": l_date,
            "local_time": l_time,
            "local_datetime": f"{l_date} {l_time}:00".strip(),
            "time_zone": "WITA",
            "tingkat_aktivitas": _STATUS_TEXT.get(int(vmeta.get("ga_status") or 2), "Level II (Waspada)"),
            "deskripsi": {"visual": vis},
            "rekomendasi": f"Hindari zona bahaya resmi sekitar Gunung {name} dan ikuti pembaruan resmi PVMBG.",
            "source": item.get("source_attribution") or "PVMBG - MAGMA Indonesia",
            "source_url": item.get("source_url"),
        })

    ven_all.sort(key=lambda x: str(x.get("local_datetime") or x.get("local_date") or ""), reverse=True)

    # 3. Sort VONA, Earthquakes, Ground Movements newest first
    vona = sorted(
        by_cat.get("VONA", []),
        key=lambda r: (r.get("local_datetime") or r.get("issued") or r.get("tanggal_laporan") or ""),
        reverse=True,
    )
    earthquakes = sorted(
        by_cat.get("gempa_bumi_tsunami", []),
        key=lambda r: (r.get("local_datetime") or r.get("tanggal_laporan") or ""),
        reverse=True,
    )
    ground_movements = sorted(
        by_cat.get("gerakan_tanah", []),
        key=lambda r: (r.get("tanggal_laporan") or r.get("updated_at") or ""),
        reverse=True,
    )
    status_history = sorted(
        by_cat.get("riwayat_status_gunung_api", []),
        key=lambda r: (r.get("local_date") or r.get("tanggal_laporan") or ""),
        reverse=True,
    )
    statistik = sorted(
        by_cat.get("statistik_letusan", []),
        key=lambda r: int(r.get("jumlah") or 0) if str(r.get("jumlah") or "").isdigit() else 0,
        reverse=True,
    )
    ringkasan_status = {
        r.get("tingkat_aktivitas"): int(r.get("jumlah") or 0)
        for r in by_cat.get("ringkasan_status", [])
        if r.get("tingkat_aktivitas") and str(r.get("jumlah") or "").isdigit()
    }

    store = {
        "volcanoes": volcanoes,
        "volcano_by_code": volcano_by_code,
        "volcano_map": volcano_map,
        "by_cat": by_cat,
        "var_latest_by_name": var_latest_by_name,
        "var_latest_by_code": var_latest_by_code,
        "ven_all": ven_all,
        "vona": vona,
        "earthquakes": earthquakes,
        "ground_movements": ground_movements,
        "glossary": by_cat.get("glosarium", []),
        "cctv": by_cat.get("CCTV", []),
        "seismograf": by_cat.get("seismograf", []),
        "peta_krb": by_cat.get("peta_KRB", []),
        "status_history": status_history,
        "klasifikasi": by_cat.get("klasifikasi_gunung_api", []),
        "statistik_letusan": statistik,
        "ringkasan_status": ringkasan_status,
        "informasi_publik": by_cat.get("informasi_publik", []),
        "csv_filename": csv_path.name if csv_path else None,
    }
    _CACHE["sig"] = sig
    _CACHE["store"] = store
    return store


# ---------------------------------------------------------------------------
# Public Query Accessors
# ---------------------------------------------------------------------------

def get_local_volcano_catalog() -> list[dict[str, Any]]:
    return _load_store()["volcanoes"]


def get_local_var_by_volcano(volcano_code: Optional[str] = None, volcano_name: Optional[str] = None) -> Optional[dict[str, Any]]:
    store = _load_store()
    row = None
    if volcano_code:
        cd = volcano_code.strip().upper()
        row = store["var_latest_by_code"].get(cd) or (store["var_latest_by_code"].get("KAR") if cd == "KRG" else None)
    if row is None and volcano_name:
        row = store["var_latest_by_name"].get(_norm_key(volcano_name))
    if row is None:
        return None
    return {
        "gunung_api": row.get("nama_gunung_api"),
        "source": "MAGMA Indonesia (VAR)",
        "source_url": row.get("source_url"),
        "laporan_terakhir": {
            "tanggal": row.get("tanggal_laporan") or row.get("local_date"),
            "periode": row.get("periode"),
            "tingkat_aktivitas": row.get("tingkat_aktivitas"),
            "pelapor": row.get("pelapor"),
            "deskripsi": row.get("deskripsi"),
            "rekomendasi": row.get("rekomendasi"),
        },
    }


def get_local_ven_records(limit: int = 20) -> list[dict[str, Any]]:
    return _load_store()["ven_all"][:limit]


def get_local_eruptions_by_volcano(
    volcano_code: Optional[str] = None,
    volcano_name: Optional[str] = None,
    limit: int = 10,
) -> list[dict[str, Any]]:
    code_norm = (volcano_code or "").strip().upper()
    if code_norm == "KRG":
        code_norm = "KAR"
    name_norm = _norm_key(volcano_name)

    matched = []
    for rec in _load_store()["ven_all"]:
        rc = str(rec.get("code_ga") or "").strip().upper()
        rn = _norm_key(rec.get("nama_gunung_api"))
        if (code_norm and rc == code_norm) or (name_norm and (name_norm == rn or name_norm in rn or rn in name_norm)):
            matched.append(rec)
            if len(matched) >= limit:
                break
    return matched


def get_local_vona_records(
    volcano_code: Optional[str] = None,
    volcano_name: Optional[str] = None,
    limit: int = 10,
) -> list[dict[str, Any]]:
    rows = _load_store()["vona"]
    if not volcano_code and not volcano_name:
        return rows[:limit]
    cn = (volcano_code or "").strip().upper()
    nn = _norm_key(volcano_name)
    out = [
        r for r in rows
        if (cn and (r.get("code_ga") or "").upper() == cn)
        or (nn and nn in _norm_key(r.get("nama_gunung_api")))
    ]
    return out[:limit]


def get_local_status_history(
    volcano_code: Optional[str] = None,
    volcano_name: Optional[str] = None,
    limit: int = 10,
) -> list[dict[str, Any]]:
    rows = _load_store()["status_history"]
    cn = (volcano_code or "").strip().upper()
    nn = _norm_key(volcano_name)
    if not cn and not nn:
        return rows[:limit]
    return [
        r for r in rows
        if (cn and (r.get("code_ga") or "").upper() == cn)
        or (nn and nn in _norm_key(r.get("nama_gunung_api")))
    ][:limit]


def get_local_earthquakes(place_filter: Optional[str] = None, limit: int = 10) -> list[dict[str, Any]]:
    rows = _load_store()["earthquakes"]
    if place_filter:
        pf = place_filter.strip().lower()
        rows = [
            r for r in rows
            if pf in f"{r.get('judul', '')} {r.get('lokasi', '')} {r.get('kota_terdekat', '')} {r.get('provinsi', '')}".lower()
        ]
    return [
        {
            "source": "MAGMA ESDM (Kajian PVMBG)",
            "id": r.get("record_key"),
            "judul": r.get("judul"),
            "datetime": r.get("local_datetime") or r.get("tanggal_laporan"),
            "local_datetime": r.get("local_datetime") or r.get("tanggal_laporan"),
            "timezone": r.get("time_zone") or "WIB",
            "magnitude": r.get("magnitude"),
            "kedalaman": r.get("kedalaman"),
            "latitude": _to_float(r.get("latitude")),
            "longitude": _to_float(r.get("longitude")),
            "lokasi": r.get("lokasi") or r.get("kota_terdekat"),
            "kota_terdekat": r.get("kota_terdekat"),
            "tsunami": str(r.get("berpotensi_tsunami") or "").lower() == "true",
            "deskripsi": r.get("deskripsi"),
            "rekomendasi": r.get("rekomendasi"),
            "pelapor": r.get("pelapor"),
            "source_url": r.get("source_url"),
            "raw": r,
        }
        for r in rows[:limit]
    ]


def get_local_ground_movements(place_filter: Optional[str] = None, limit: int = 10) -> list[dict[str, Any]]:
    rows = _load_store()["ground_movements"]
    if place_filter:
        pf = place_filter.strip().lower()
        rows = [
            r for r in rows
            if pf in f"{r.get('judul', '')} {r.get('lokasi', '')} {r.get('provinsi', '')} {r.get('kabupaten_kota', '')} {r.get('kecamatan', '')} {r.get('deskripsi', '')}".lower()
        ]
    return [
        {
            "source": "Badan Geologi (PVMBG / MAGMA)",
            "id": r.get("record_key"),
            "judul": r.get("judul"),
            "datetime": r.get("tanggal_laporan") or r.get("periode") or r.get("updated_at"),
            "tanggal": r.get("tanggal_laporan") or r.get("periode"),
            "pelapor": r.get("pelapor"),
            "lokasi": r.get("lokasi"),
            "kabupaten": r.get("kabupaten_kota"),
            "provinsi": r.get("provinsi"),
            "latitude": _to_float(r.get("latitude")),
            "longitude": _to_float(r.get("longitude")),
            "deskripsi": r.get("deskripsi"),
            "rekomendasi": r.get("rekomendasi"),
            "tipe": "Gerakan Tanah / Tanah Longsor",
            "source_url": r.get("source_url"),
            "raw": r,
        }
        for r in rows[:limit]
    ]


def search_local_glossary(query: str, limit: int = 3) -> list[dict[str, Any]]:
    """Search official MAGMA geological glossary (170 terms)."""
    rows = _load_store()["glossary"]
    if not rows or not query:
        return []

    q_clean = re.sub(
        r"(?i)\b(?:apa(?:\s+itu|\s+yang\s+dimaksud(?:\s+dengan)?|\s+arti|\s+pengertian|\s+definisi|\s+maksud)?|"
        r"jelaskan|terangkan|arti|makna|definisi|pengertian|istilah|dalam\s+geologi|dalam\s+vulkanologi)\b",
        " ",
        query,
    )
    q_clean = re.sub(r"[^\w\s\-]", " ", q_clean)
    q_clean = re.sub(r"\s+", " ", q_clean).strip().lower()
    if len(q_clean) < 3:
        return []

    scored: list[tuple[float, dict[str, Any]]] = []
    for r in rows:
        title = (r.get("judul") or "").strip()
        tl = title.lower()
        if not tl:
            continue
        if tl == q_clean:
            score = 100.0
        elif q_clean in tl or tl in q_clean:
            score = 92.0
        else:
            score = float(fuzz.token_set_ratio(q_clean, tl))
        if score >= 76.0:
            scored.append((score, r))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [r for _, r in scored[:limit]]


def get_local_volcano_assets(
    asset_type: str,
    volcano_code: Optional[str] = None,
    volcano_name: Optional[str] = None,
    limit: int = 6,
) -> list[dict[str, Any]]:
    """Query CCTV, seismograf, peta_KRB, klasifikasi, or statistik_letusan from MAGMA CSV."""
    store = _load_store()
    rows = store.get(asset_type, [])
    if not volcano_code and not volcano_name:
        return rows[:limit]
    cn = (volcano_code or "").strip().upper()
    nn = _norm_key(volcano_name)
    return [
        r for r in rows
        if (cn and (r.get("code_ga") or "").upper() == cn)
        or (nn and nn in _norm_key(r.get("nama_gunung_api") or r.get("judul")))
    ][:limit]


def get_local_eruption_statistics() -> dict[str, Any]:
    """Summarize all loaded datasets in `data/` for Admin Dashboard analytics."""
    store = _load_store()
    data_dir = resolve_data_dir()
    hist_raw = _read_json_list(data_dir, "eruptions.json") if data_dir else []
    ven_raw = _read_json_list(data_dir, "ven_observations.json") if data_dir else []

    by_volcano = Counter(
        _clean_vname(item.get("nama_gunung_api"))
        for item in hist_raw
    )
    ash_heights = [
        item["ash_column_m_above_summit"]
        for item in hist_raw
        if isinstance(item.get("ash_column_m_above_summit"), (int, float))
    ]
    durations = [
        item["duration_seconds"]
        for item in hist_raw
        if isinstance(item.get("duration_seconds"), (int, float))
    ]
    cat_counts = {k: len(v) for k, v in store.get("by_cat", {}).items()}

    return {
        "data_dir_available": data_dir is not None,
        "magma_csv_loaded": store.get("csv_filename"),
        "magma_csv_categories": cat_counts,
        "total_magma_csv_rows": sum(cat_counts.values()),
        "official_status_summary": store.get("ringkasan_status", {}),
        "public_ven_records": len(ven_raw),
        "historical_eruption_records": len(hist_raw),
        "eruptions_by_volcano": dict(by_volcano),
        "max_ash_column_m": max(ash_heights) if ash_heights else None,
        "avg_ash_column_m": round(sum(ash_heights) / len(ash_heights), 1) if ash_heights else None,
        "avg_duration_seconds": round(sum(durations) / len(durations), 1) if durations else None,
    }
