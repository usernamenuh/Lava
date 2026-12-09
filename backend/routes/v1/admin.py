"""Administrator Dashboard REST APIs for LAVA.

Provides disaster monitoring snapshots, consented location subscriber management,
proactive alert logs, manual/simulated alert triggers (for Hackathon live demos),
WhatsApp gateway health, and conversation analytics.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.security import require_admin_or_api_key
from db.session import get_db
from models.disaster_alert import AlertDelivery, DisasterAlert
from models.user_location import UserLocation
from models.whatsapp_session import WhatsAppSession
from services.alert_monitor import AlertService
from services.chat_history_service import ChatHistoryService
from services.evolution_client import evolution_client
from services.llm_client import get_llm_status
from services.local_dataset_loader import (
    get_local_eruption_statistics,
    get_local_eruptions_by_volcano,
    get_local_ven_records,
)
from services.location_subscription_service import LocationSubscriptionService, mask_phone_number
from services.magma_client import (
    get_earthquake_list,
    get_ground_movement_list,
    get_latest_earthquake_data,
    get_latest_eruptions,
    get_latest_ground_movement_data,
    get_mount_code,
)

router = APIRouter(dependencies=[Depends(require_admin_or_api_key)])


class TriggerAlertRequest(BaseModel):
    disaster_type: str = Field(
        default="volcano_eruption",
        description="volcano_eruption | volcano_status | earthquake | ground_movement | manual",
    )
    title: str
    severity: str = Field(default="warning", description="info | advisory | warning | critical")
    summary: str
    recommendation: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    radius_km: float = 50.0
    affected_regency: Optional[str] = None
    affected_province: Optional[str] = None
    volcano_code: Optional[str] = None
    volcano_name: Optional[str] = None
    source: str = "PVMBG - LAVA Admin"
    is_simulation: bool = True
    broadcast_all: bool = False
    dry_run: bool = False


class ConfigureWebhookRequest(BaseModel):
    callback_url: Optional[str] = None


class ReplayDatasetAlertRequest(BaseModel):
    volcano_code: Optional[str] = Field(
        default=None,
        description="Filter by volcano code from data/: IBU, SMR, KAR, MAR (empty = latest record)",
    )
    radius_km: float = 50.0
    broadcast_all: bool = False
    dry_run: bool = False


@router.get("/overview")
async def admin_overview(db: AsyncSession = Depends(get_db)):
    total_sessions = (await db.execute(select(func.count(WhatsAppSession.session_id)))).scalar() or 0
    total_subscribers = (
        await db.execute(
            select(func.count(UserLocation.id)).where(
                UserLocation.consent_given.is_(True),
                UserLocation.alert_active.is_(True),
            )
        )
    ).scalar() or 0
    voice_enabled_subscribers = (
        await db.execute(
            select(func.count(UserLocation.id)).where(
                UserLocation.consent_given.is_(True),
                UserLocation.alert_active.is_(True),
                UserLocation.voice_alert_enabled.is_(True),
            )
        )
    ).scalar() or 0
    total_alerts = (await db.execute(select(func.count(DisasterAlert.id)))).scalar() or 0
    total_deliveries = (await db.execute(select(func.count(AlertDelivery.id)))).scalar() or 0

    usage = await ChatHistoryService(db).get_usage_breakdown()
    return {
        "status": "success",
        "generated_at": datetime.utcnow().isoformat(),
        "kpi": {
            "total_whatsapp_users": total_sessions,
            "active_location_subscribers": total_subscribers,
            "voice_alert_subscribers": voice_enabled_subscribers,
            "total_disaster_alerts": total_alerts,
            "total_alert_deliveries": total_deliveries,
            **usage,
        },
        "llm": get_llm_status(),
    }


@router.get("/disasters/summary")
async def disasters_summary():
    """Live MAGMA Indonesia disaster summary for Admin Dashboard."""
    volcanoes, eruptions, latest_eq, eq_list, latest_gm, gm_list = await asyncio.gather(
        asyncio.to_thread(get_mount_code),
        asyncio.to_thread(get_latest_eruptions, 10),
        asyncio.to_thread(get_latest_earthquake_data),
        asyncio.to_thread(get_earthquake_list),
        asyncio.to_thread(get_latest_ground_movement_data),
        asyncio.to_thread(get_ground_movement_list),
    )

    counts = {1: 0, 2: 0, 3: 0, 4: 0}
    elevated_volcanoes = []
    for v in volcanoes or []:
        lvl = int(v.get("ga_status") or 1)
        if lvl in counts:
            counts[lvl] += 1
        if lvl >= 2:
            elevated_volcanoes.append({
                "code": v.get("ga_code"),
                "name": v.get("ga_nama_gapi"),
                "status_level": lvl,
                "province": v.get("ga_prov_gapi"),
                "regency": v.get("ga_kab_gapi"),
                "latitude": v.get("ga_lat_gapi"),
                "longitude": v.get("ga_lon_gapi"),
            })
    elevated_volcanoes.sort(key=lambda x: (-x["status_level"], x["name"] or ""))

    return {
        "status": "success",
        "fetched_at": datetime.utcnow().isoformat(),
        "volcanoes": {
            "total_monitored": len(volcanoes or []),
            "by_level": {
                "normal": counts[1],
                "waspada": counts[2],
                "siaga": counts[3],
                "awas": counts[4],
            },
            "elevated": elevated_volcanoes,
        },
        "latest_eruptions": eruptions[:10],
        "latest_earthquake": latest_eq,
        "recent_earthquakes": (eq_list or [])[:10],
        "latest_ground_movement": latest_gm,
        "recent_ground_movements": (gm_list or [])[:10],
        "local_eruption_dataset": get_local_eruption_statistics(),
    }


@router.get("/subscribers")
async def list_subscribers(db: AsyncSession = Depends(get_db)):
    subs = (
        await db.execute(select(UserLocation).order_by(desc(UserLocation.updated_at)))
    ).scalars().all()
    return {
        "status": "success",
        "total": len(subs),
        "items": [
            {
                "id": s.id,
                "phone_masked": mask_phone_number(s.phone_number),
                "display_name": s.display_name,
                "latitude": s.latitude,
                "longitude": s.longitude,
                "locality_name": s.locality_name,
                "regency": s.regency,
                "province": s.province,
                "consent_given": s.consent_given,
                "consent_given_at": s.consent_given_at.isoformat() if s.consent_given_at else None,
                "alert_active": s.alert_active,
                "alert_radius_km": s.alert_radius_km,
                "preferred_language": s.preferred_language,
                "voice_alert_enabled": s.voice_alert_enabled,
                "updated_at": s.updated_at.isoformat() if s.updated_at else None,
            }
            for s in subs
        ],
    }


@router.delete("/subscribers/{subscriber_id}")
async def delete_subscriber(subscriber_id: str, db: AsyncSession = Depends(get_db)):
    sub = await db.get(UserLocation, subscriber_id)
    if not sub:
        raise HTTPException(status_code=404, detail="Subscriber tidak ditemukan")
    await db.delete(sub)
    await db.commit()
    return {"status": "success", "deleted_id": subscriber_id}


@router.get("/alerts")
async def list_alerts(limit: int = 30, db: AsyncSession = Depends(get_db)):
    alerts = (
        await db.execute(select(DisasterAlert).order_by(desc(DisasterAlert.created_at)).limit(limit))
    ).scalars().all()

    items = []
    for a in alerts:
        deliveries = (
            await db.execute(select(AlertDelivery).where(AlertDelivery.alert_id == a.id))
        ).scalars().all()
        items.append({
            "id": a.id,
            "external_event_id": a.external_event_id,
            "disaster_type": a.disaster_type,
            "title": a.title,
            "severity": a.severity,
            "summary": a.summary,
            "recommendation": a.recommendation,
            "latitude": a.latitude,
            "longitude": a.longitude,
            "radius_km": a.radius_km,
            "affected_regency": a.affected_regency,
            "affected_province": a.affected_province,
            "volcano_code": a.volcano_code,
            "volcano_name": a.volcano_name,
            "source": a.source,
            "is_simulation": a.is_simulation,
            "created_at": a.created_at.isoformat() if a.created_at else None,
            "delivery_stats": {
                "total": len(deliveries),
                "sent": sum(1 for d in deliveries if d.status == "sent"),
                "dry_run": sum(1 for d in deliveries if d.status == "dry_run"),
                "failed": sum(1 for d in deliveries if d.status == "failed"),
                "voice_sent": sum(1 for d in deliveries if d.voice_sent),
            },
            "deliveries": [
                {
                    "phone_masked": mask_phone_number(d.phone_number),
                    "distance_km": d.distance_km,
                    "match_reason": d.match_reason,
                    "language_used": d.language_used,
                    "voice_sent": d.voice_sent,
                    "status": d.status,
                    "sent_at": d.sent_at.isoformat() if d.sent_at else None,
                }
                for d in deliveries
            ],
        })

    return {"status": "success", "total": len(items), "items": items}


@router.post("/alerts/trigger")
async def trigger_alert(req: TriggerAlertRequest, db: AsyncSession = Depends(get_db)):
    """Trigger an official manual alert or simulated disaster alert (great for Hackathon live demo!)."""
    prefix = "sim" if req.is_simulation else "manual"
    external_id = f"{prefix}-{req.disaster_type}-{uuid.uuid4().hex[:10]}"

    service = AlertService(db)
    result = await service.create_and_dispatch_alert(
        external_event_id=external_id,
        disaster_type=req.disaster_type,
        title=req.title,
        severity=req.severity,
        summary=req.summary,
        recommendation=req.recommendation,
        latitude=req.latitude,
        longitude=req.longitude,
        radius_km=req.radius_km,
        affected_regency=req.affected_regency,
        affected_province=req.affected_province,
        volcano_code=req.volcano_code,
        volcano_name=req.volcano_name,
        source=req.source,
        is_simulation=req.is_simulation,
        broadcast_all=req.broadcast_all,
        dry_run=req.dry_run,
    )
    return {"status": "success", **result}


@router.post("/alerts/check-now")
async def check_magma_alerts_now(dry_run: bool = False, db: AsyncSession = Depends(get_db)):
    """Manually run one MAGMA polling cycle immediately."""
    service = AlertService(db)
    result = await service.poll_magma_and_dispatch(dry_run=dry_run)
    return {"status": "success", **result}


@router.post("/alerts/replay-dataset")
async def replay_local_dataset_alert(req: ReplayDatasetAlertRequest, db: AsyncSession = Depends(get_db)):
    """Replay a real PVMBG eruption observation from `/data` to trigger proactive WhatsApp alerts."""
    records = (
        get_local_eruptions_by_volcano(volcano_code=req.volcano_code, limit=5)
        if req.volcano_code
        else get_local_ven_records(limit=5)
    )
    if not records:
        raise HTTPException(status_code=404, detail="Dataset erupsi lokal untuk gunung tersebut tidak ditemukan.")

    ev = records[0]
    v_name = ev.get("nama_gunung_api") or ev.get("code_ga") or "Gunung Api"
    visual = (ev.get("deskripsi") or {}).get("visual") if isinstance(ev.get("deskripsi"), dict) else None
    external_id = f"replay-{ev.get('code_ga')}-{uuid.uuid4().hex[:8]}"

    service = AlertService(db)
    result = await service.create_and_dispatch_alert(
        external_event_id=external_id,
        disaster_type="volcano_eruption",
        title=f"Erupsi Gunung {v_name} ({ev.get('local_datetime')} {ev.get('time_zone') or ''})".strip(),
        severity="warning",
        summary=visual or f"Terjadi erupsi Gunung {v_name}.",
        recommendation=ev.get("rekomendasi"),
        latitude=ev.get("latitude"),
        longitude=ev.get("longitude"),
        radius_km=req.radius_km,
        affected_regency=ev.get("lokasi"),
        volcano_code=ev.get("code_ga"),
        volcano_name=v_name,
        source=ev.get("source") or "MAGMA Indonesia (Dataset VEN)",
        is_simulation=True,
        broadcast_all=req.broadcast_all,
        dry_run=req.dry_run,
        raw_payload=ev,
    )
    return {"status": "success", "replayed_event": ev, **result}


@router.get("/conversations")
async def recent_conversations(limit: int = 50, db: AsyncSession = Depends(get_db)):
    rows = await ChatHistoryService(db).get_recent_conversations_for_admin(limit=limit)
    return {
        "status": "success",
        "total": len(rows),
        "items": [
            {
                "chat_id": r.chat_id,
                "phone_masked": mask_phone_number(r.phone_number or r.session_id.removeprefix("whatsapp-")),
                "role": r.role,
                "input_type": r.input_type,
                "detected_language": r.detected_language,
                "intent": r.intent,
                "message": r.message,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ],
    }


@router.get("/whatsapp/status")
async def whatsapp_gateway_status():
    return await evolution_client.get_connection_state()


@router.post("/whatsapp/configure-webhook")
async def configure_evolution_webhook(req: ConfigureWebhookRequest):
    return await evolution_client.configure_webhook(callback_url=req.callback_url)
