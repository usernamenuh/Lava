"""Proactive Location-Based Disaster Alert Monitor & Dispatcher for LAVA.

Continuously monitors official MAGMA Indonesia data (volcano eruptions / VEN,
volcano alert-level escalations, significant earthquakes, and ground movements),
matches events against consented users in `user_locations`, localizes messages
into each user's regional language, and automatically pushes WhatsApp alerts
(text + optional Voice Note for visually impaired / voice-mode users).
"""

from __future__ import annotations

import asyncio
import html
import logging
import re
import uuid
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from db.session import async_session
from models.disaster_alert import AlertDelivery, DisasterAlert, VolcanoStatusSnapshot
from services.chat_history_service import ChatHistoryService
from services.evolution_client import evolution_client
from services.location_subscription_service import LocationSubscriptionService, mask_phone_number
from services.magma_client import (
    get_latest_earthquake_data,
    get_latest_eruptions,
    get_latest_ground_movement_data,
    get_mount_code,
)
from services.regional_language import localize_response
from services.tts_service import send_whatsapp_voice_note

logger = logging.getLogger(__name__)

STATUS_NAMES = {
    1: "Level I (Normal)",
    2: "Level II (Waspada)",
    3: "Level III (Siaga)",
    4: "Level IV (Awas)",
}

SEVERITY_BADGE = {
    "critical": "🚨 PERINGATAN DARURAT",
    "warning": "⚠️ PERINGATAN DINI BENCANA",
    "advisory": "📢 INFO KEWASPADAAN BENCANA",
    "info": "ℹ️ INFORMASI KEBENCANAAN",
}


def _clean_text(raw: Optional[str], max_len: int = 420) -> str:
    if not raw:
        return ""
    text = html.unescape(re.sub(r"<[^>]+>", " ", str(raw)))
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > max_len:
        text = text[:max_len].rstrip() + "..."
    return text


def format_alert_message(
    alert: DisasterAlert,
    *,
    locality_name: Optional[str] = None,
    distance_km: Optional[float] = None,
) -> str:
    """Build clean plain-text Indonesian WhatsApp alert message."""
    header = SEVERITY_BADGE.get(alert.severity, "⚠️ PERINGATAN DINI BENCANA")
    sim_tag = " [SIMULASI DEMO]" if alert.is_simulation else ""
    lines = [
        f"{header}{sim_tag} - LAVA",
        f"Kejadian: {alert.title}",
    ]
    if locality_name:
        if distance_km is not None:
            dist_str = f"{distance_km:.1f}".replace(".", ",")
            lines.append(f"Lokasi Terdaftar Anda: {locality_name} (jarak sekitar {dist_str} km dari pusat kejadian)")
        else:
            lines.append(f"Lokasi Terdaftar Anda: {locality_name}")
    elif distance_km is not None:
        dist_str = f"{distance_km:.1f}".replace(".", ",")
        lines.append(f"Jarak dari lokasi terdaftar Anda: sekitar {dist_str} km")

    lines.append(f"\nRingkasan Resmi ({alert.source}):\n{alert.summary}")

    if alert.recommendation:
        lines.append(f"\nRekomendasi Keselamatan:\n{alert.recommendation}")

    ts_label = (
        alert.created_at.strftime("%Y-%m-%d %H:%M UTC")
        if getattr(alert, "created_at", None)
        else datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    )
    lines.append(
        f"\nSumber: MAGMA Indonesia, PVMBG ({alert.source}) | Waktu pembaruan: {ts_label}\n"
        "Catatan: LAVA adalah asisten informasi pendukung, bukan kanal peringatan resmi PVMBG."
    )
    lines.append(
        "\nPesan ini dikirim otomatis karena lokasi Anda terdaftar di LAVA. "
        "Balas pesan ini jika ingin menanyakan panduan keselamatan lebih lanjut, "
        "atau ketik /henti-peringatan untuk menonaktifkan."
    )
    return "\n".join(lines)


class AlertService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.sub_service = LocationSubscriptionService(db)
        self.history_service = ChatHistoryService(db)

    async def get_alert_by_external_id(self, external_event_id: str) -> Optional[DisasterAlert]:
        result = await self.db.execute(
            select(DisasterAlert).where(DisasterAlert.external_event_id == external_event_id)
        )
        return result.scalar_one_or_none()

    async def create_and_dispatch_alert(
        self,
        *,
        external_event_id: str,
        disaster_type: str,
        title: str,
        severity: str,
        summary: str,
        recommendation: Optional[str] = None,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        radius_km: float = 50.0,
        affected_regency: Optional[str] = None,
        affected_province: Optional[str] = None,
        volcano_code: Optional[str] = None,
        volcano_name: Optional[str] = None,
        source: str = "MAGMA ESDM",
        is_simulation: bool = False,
        broadcast_all: bool = False,
        dry_run: bool = False,
        raw_payload: Optional[dict] = None,
    ) -> dict[str, Any]:
        """Persist DisasterAlert (deduplicated by external_event_id) and push WA alerts to matched subscribers."""
        existing = await self.get_alert_by_external_id(external_event_id)
        if existing:
            return {
                "alert_id": existing.id,
                "external_event_id": external_event_id,
                "duplicate": True,
                "matched_users": 0,
                "delivered": 0,
                "failed": 0,
                "deliveries": [],
            }

        alert = DisasterAlert(
            id=str(uuid.uuid4()),
            external_event_id=external_event_id,
            disaster_type=disaster_type,
            title=title,
            severity=severity,
            summary=summary,
            recommendation=recommendation,
            latitude=latitude,
            longitude=longitude,
            radius_km=radius_km,
            affected_regency=affected_regency,
            affected_province=affected_province,
            volcano_code=volcano_code,
            volcano_name=volcano_name,
            source=source,
            is_simulation=is_simulation,
            raw_payload=raw_payload,
            created_at=datetime.utcnow(),
        )
        self.db.add(alert)
        await self.db.commit()
        await self.db.refresh(alert)

        matched = await self.sub_service.find_affected_subscribers(
            latitude=latitude,
            longitude=longitude,
            radius_km=radius_km,
            affected_regency=affected_regency,
            affected_province=affected_province,
            broadcast_all=broadcast_all,
        )

        delivered_count = 0
        failed_count = 0
        delivery_summaries: list[dict[str, Any]] = []

        for sub, dist_km, reason in matched:
            base_msg = format_alert_message(
                alert,
                locality_name=sub.locality_name,
                distance_km=dist_km,
            )
            target_lang = sub.preferred_language or "id"
            final_msg = base_msg
            if target_lang not in ("id", "auto"):
                final_msg = await asyncio.to_thread(
                    localize_response, base_msg, target_lang, "alert"
                )

            status = "dry_run"
            error_msg = None
            voice_sent = False

            if not dry_run:
                res = await evolution_client.send_text(sub.phone_number, final_msg)
                if res.get("ok"):
                    status = "sent"
                    delivered_count += 1
                    if sub.voice_alert_enabled:
                        voice_sent = await send_whatsapp_voice_note(
                            sub.phone_number, final_msg, language=target_lang
                        )
                else:
                    status = "failed"
                    failed_count += 1
                    error_msg = str(res.get("error") or "Unknown Evolution API error")
            else:
                delivered_count += 1

            delivery = AlertDelivery(
                id=str(uuid.uuid4()),
                alert_id=alert.id,
                user_location_id=sub.id,
                phone_number=sub.phone_number,
                distance_km=dist_km,
                match_reason=reason,
                language_used=target_lang,
                message_sent=final_msg,
                voice_sent=voice_sent,
                status=status,
                error_message=error_msg,
                sent_at=datetime.utcnow(),
            )
            self.db.add(delivery)
            await self.db.commit()

            # Also record in chat history so user replies have full alert context
            await self.history_service.create_message(
                session_id=sub.session_id,
                phone_number=sub.phone_number,
                role="assistant",
                message=final_msg,
                input_type="alert",
                detected_language=target_lang,
                intent=f"PROACTIVE_ALERT:{disaster_type.upper()}",
            )

            delivery_summaries.append({
                "phone_masked": mask_phone_number(sub.phone_number),
                "locality": sub.locality_name,
                "distance_km": dist_km,
                "match_reason": reason,
                "language": target_lang,
                "voice_sent": voice_sent,
                "status": status,
                "error": error_msg,
            })

        return {
            "alert_id": alert.id,
            "external_event_id": alert.external_event_id,
            "title": alert.title,
            "duplicate": False,
            "matched_users": len(matched),
            "delivered": delivered_count,
            "failed": failed_count,
            "deliveries": delivery_summaries,
        }

    async def poll_magma_and_dispatch(self, *, dry_run: bool = False) -> dict[str, Any]:
        """Run one complete polling cycle across MAGMA volcanoes, VEN eruptions, earthquakes, and ground movement."""
        summary = {
            "checked_at": datetime.utcnow().isoformat(),
            "volcano_status_alerts": [],
            "eruption_alerts": [],
            "earthquake_alerts": [],
            "ground_movement_alerts": [],
        }

        # 1. Volcano Status Escalation Check
        volcanoes = await asyncio.to_thread(get_mount_code)
        if volcanoes:
            existing_snaps = {
                row.volcano_code: row
                for row in (await self.db.execute(select(VolcanoStatusSnapshot))).scalars().all()
            }
            is_cold_start = len(existing_snaps) == 0

            for v in volcanoes:
                code = str(v.get("ga_code") or "").strip().upper()
                name = str(v.get("ga_nama_gapi") or code).strip()
                if not code:
                    continue
                try:
                    level = int(v.get("ga_status") or 1)
                except (TypeError, ValueError):
                    level = 1
                try:
                    lat = float(v.get("ga_lat_gapi")) if v.get("ga_lat_gapi") is not None else None
                    lon = float(v.get("ga_lon_gapi")) if v.get("ga_lon_gapi") is not None else None
                except (TypeError, ValueError):
                    lat, lon = None, None
                prov = v.get("ga_prov_gapi")
                reg = v.get("ga_kab_gapi")

                snap = existing_snaps.get(code)
                if snap is None:
                    self.db.add(
                        VolcanoStatusSnapshot(
                            volcano_code=code,
                            volcano_name=name,
                            status_level=level,
                            province=prov,
                            regency=reg,
                            latitude=lat,
                            longitude=lon,
                            updated_at=datetime.utcnow(),
                        )
                    )
                else:
                    prev_level = snap.status_level
                    if not is_cold_start and level > prev_level and level >= 2:
                        severity = "critical" if level == 4 else ("warning" if level == 3 else "advisory")
                        event_id = f"status-{code}-L{level}-{datetime.utcnow().strftime('%Y%m%d')}"
                        res = await self.create_and_dispatch_alert(
                            external_event_id=event_id,
                            disaster_type="volcano_status",
                            title=f"Kenaikan Status Gunung {name} menjadi {STATUS_NAMES.get(level, f'Level {level}')}",
                            severity=severity,
                            summary=(
                                f"Tingkat aktivitas Gunung {name} ({reg or '-'}, {prov or '-'}) "
                                f"meningkat dari {STATUS_NAMES.get(prev_level)} menjadi {STATUS_NAMES.get(level)}."
                            ),
                            recommendation=(
                                f"Jauhi kawah/puncak Gunung {name} sesuai radius bahaya resmi PVMBG "
                                "dan ikuti arahan pemerintah daerah / BPBD setempat."
                            ),
                            latitude=lat,
                            longitude=lon,
                            radius_km=settings.DEFAULT_VOLCANO_ALERT_RADIUS_KM,
                            affected_regency=reg,
                            affected_province=prov,
                            volcano_code=code,
                            volcano_name=name,
                            source="MAGMA ESDM (PVMBG)",
                            dry_run=dry_run,
                            raw_payload=v,
                        )
                        if not res.get("duplicate"):
                            summary["volcano_status_alerts"].append(res)
                    snap.status_level = level
                    snap.volcano_name = name
                    snap.province = prov
                    snap.regency = reg
                    snap.latitude = lat
                    snap.longitude = lon
                    snap.updated_at = datetime.utcnow()
            await self.db.commit()

        # 2. Today's Volcano Eruption Notices (VEN)
        today_str = datetime.now().strftime("%Y-%m-%d")
        eruptions = await asyncio.to_thread(get_latest_eruptions, 5)
        for ev in eruptions:
            if ev.get("local_date") != today_str:
                continue
            ev_id = ev.get("id") or f"{ev.get('code_ga')}-{ev.get('local_datetime')}"
            external_id = f"ven-{ev_id}"
            if await self.get_alert_by_external_id(external_id):
                continue
            v_name = ev.get("nama_gunung_api") or ev.get("code_ga") or "Gunung Api"
            visual = _clean_text((ev.get("deskripsi") or {}).get("visual") if isinstance(ev.get("deskripsi"), dict) else None, 420)
            rekom = _clean_text(ev.get("rekomendasi"), 320) or (
                f"Hindari radius bahaya resmi Gunung {v_name}, gunakan masker jika terjadi hujan abu, dan ikuti arahan PVMBG/BPBD."
            )
            try:
                lat = float(ev.get("latitude")) if ev.get("latitude") is not None else None
                lon = float(ev.get("longitude")) if ev.get("longitude") is not None else None
            except (TypeError, ValueError):
                lat, lon = None, None
            res = await self.create_and_dispatch_alert(
                external_event_id=external_id,
                disaster_type="volcano_eruption",
                title=f"Erupsi Gunung {v_name} ({ev.get('local_datetime') or today_str})",
                severity="critical" if "awas" in str(ev.get("tingkat_aktivitas") or "").lower() else "warning",
                summary=visual or f"Terjadi erupsi Gunung {v_name} pada {ev.get('local_datetime')}.",
                recommendation=rekom,
                latitude=lat,
                longitude=lon,
                radius_km=settings.DEFAULT_VOLCANO_ALERT_RADIUS_KM,
                volcano_code=ev.get("code_ga"),
                volcano_name=v_name,
                source="MAGMA ESDM (VEN)",
                dry_run=dry_run,
                raw_payload=ev,
            )
            if not res.get("duplicate"):
                summary["eruption_alerts"].append(res)

        # 3. Latest Significant Earthquake
        eq = await asyncio.to_thread(get_latest_earthquake_data)
        if eq and eq.get("id"):
            try:
                mag_val = float(str(eq.get("magnitude") or "0").replace(",", "."))
            except ValueError:
                mag_val = 0.0
            if mag_val >= settings.DEFAULT_EARTHQUAKE_MIN_MAGNITUDE:
                external_id = f"eq-{eq['id']}"
                if not await self.get_alert_by_external_id(external_id):
                    is_tsunami = bool(eq.get("tsunami"))
                    res = await self.create_and_dispatch_alert(
                        external_event_id=external_id,
                        disaster_type="earthquake",
                        title=eq.get("judul") or f"Gempa Bumi M {mag_val}",
                        severity="critical" if (is_tsunami or mag_val >= 6.5) else "warning",
                        summary=(
                            f"Gempa Bumi Magnitudo M {mag_val}, Kedalaman {eq.get('kedalaman')}, "
                            f"Waktu {eq.get('datetime')}, Wilayah {eq.get('lokasi')}. "
                            + ("BERPOTENSI TSUNAMI." if is_tsunami else "Tidak berpotensi tsunami.")
                        ),
                        recommendation=_clean_text(eq.get("rekomendasi"), 320)
                        or "Waspadai gempa susulan, jauhi bangunan retak, dan ikuti informasi resmi PVMBG & BMKG.",
                        latitude=eq.get("latitude"),
                        longitude=eq.get("longitude"),
                        radius_km=settings.DEFAULT_EARTHQUAKE_ALERT_RADIUS_KM,
                        affected_province=eq.get("lokasi"),
                        source=eq.get("source") or "MAGMA ESDM",
                        dry_run=dry_run,
                        raw_payload=eq.get("raw"),
                    )
                    if not res.get("duplicate"):
                        summary["earthquake_alerts"].append(res)

        # 4. Latest Ground Movement / Landslide Report
        gm = await asyncio.to_thread(get_latest_ground_movement_data)
        if gm and gm.get("id") and gm.get("judul"):
            external_id = f"gm-{gm['id']}"
            if not await self.get_alert_by_external_id(external_id):
                rek_raw = gm.get("rekomendasi")
                first_rek = rek_raw[0] if isinstance(rek_raw, list) and rek_raw else rek_raw
                res = await self.create_and_dispatch_alert(
                    external_event_id=external_id,
                    disaster_type="ground_movement",
                    title=str(gm.get("judul"))[:240],
                    severity="warning",
                    summary=_clean_text(gm.get("deskripsi"), 360) or f"Laporan kejadian gerakan tanah: {gm.get('judul')}",
                    recommendation=_clean_text(first_rek, 320)
                    or "Waspadai retakan tanah dan potensi longsor susulan terutama saat hujan lebat.",
                    latitude=gm.get("latitude"),
                    longitude=gm.get("longitude"),
                    radius_km=settings.DEFAULT_LANDSLIDE_ALERT_RADIUS_KM,
                    affected_regency=gm.get("kabupaten"),
                    affected_province=gm.get("provinsi"),
                    source="Badan Geologi (PVMBG)",
                    dry_run=dry_run,
                    raw_payload=gm.get("raw"),
                )
                if not res.get("duplicate"):
                    summary["ground_movement_alerts"].append(res)

        return summary


class AlertMonitorRunner:
    """Async background loop running AlertService.poll_magma_and_dispatch() periodically."""

    def __init__(self):
        self._task: Optional[asyncio.Task] = None
        self._stop_event = asyncio.Event()

    def start(self) -> None:
        if not settings.ALERT_MONITOR_ENABLED:
            logger.info("[ALERT_MONITOR] Disabled via ALERT_MONITOR_ENABLED=false")
            return
        if self._task is not None and not self._task.done():
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._run_loop(), name="lava-alert-monitor")
        logger.info(
            "[ALERT_MONITOR] Started background polling every %ss",
            settings.ALERT_POLL_INTERVAL_SECONDS,
        )

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        logger.info("[ALERT_MONITOR] Stopped.")

    async def _run_loop(self) -> None:
        # Small initial delay so app startup & MAGMA login complete first
        try:
            await asyncio.wait_for(self._stop_event.wait(), timeout=10)
            return
        except asyncio.TimeoutError:
            pass

        while not self._stop_event.is_set():
            try:
                async with async_session() as db:
                    service = AlertService(db)
                    result = await service.poll_magma_and_dispatch()
                    total_new = (
                        len(result["volcano_status_alerts"])
                        + len(result["eruption_alerts"])
                        + len(result["earthquake_alerts"])
                        + len(result["ground_movement_alerts"])
                    )
                    if total_new:
                        logger.info("[ALERT_MONITOR] Dispatched %s new alert(s).", total_new)
            except Exception as exc:
                logger.warning("[ALERT_MONITOR] Polling cycle error: %s", exc)

            try:
                await asyncio.wait_for(
                    self._stop_event.wait(),
                    timeout=max(30, settings.ALERT_POLL_INTERVAL_SECONDS),
                )
            except asyncio.TimeoutError:
                continue


alert_monitor_runner = AlertMonitorRunner()
