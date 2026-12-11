"""Administrator Dashboard REST APIs for LAVA.

Provides disaster monitoring snapshots, consented location subscriber management,
proactive alert logs, manual/simulated alert triggers (for Hackathon live demos),
WhatsApp gateway health, and conversation analytics.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.security import require_admin_or_api_key
from db.session import get_db
from models.citizen_report import CitizenReport
from models.disaster_alert import AlertDelivery, DisasterAlert
from models.rag_document import RagChunk, RagDocument
from models.user_location import UserLocation
from models.whatsapp_admin import AdminAuditLog
from models.whatsapp_session import WhatsAppSession
from services.rag_parser import DocumentValidationError
from services.rag_pipeline import RagPipelineService, get_storage_dir, serialize_document
from services.ai_config_service import (
    SUPPORTED_PROVIDERS,
    get_ai_providers_dashboard,
    save_provider_config,
    test_provider_connection,
)
from services.alert_monitor import AlertService
from services.chat_history_service import ChatHistoryService
from services.citizen_report_service import (
    CitizenReportService,
    VALID_PRIORITIES,
    VALID_STATUSES,
    serialize_report,
)
from services.evolution_client import evolution_client
from services.llm_client import get_llm_status
from services.location_subscription_service import LocationSubscriptionService, mask_phone_number
from services.magma_auth import auto_login, get_token_status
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
    disaster_type: Literal["volcano_eruption", "volcano_status", "earthquake", "ground_movement", "manual"] = Field(
        default="volcano_eruption",
        description="volcano_eruption | volcano_status | earthquake | ground_movement | manual",
    )
    title: str = Field(..., min_length=3, max_length=200)
    severity: Literal["info", "advisory", "warning", "critical"] = Field(
        default="warning",
        description="info | advisory | warning | critical",
    )
    summary: str = Field(..., min_length=3, max_length=2000)
    recommendation: Optional[str] = Field(default=None, max_length=2000)
    latitude: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
    radius_km: float = Field(default=50.0, gt=0.0, le=500.0)
    affected_regency: Optional[str] = Field(default=None, max_length=120)
    affected_province: Optional[str] = Field(default=None, max_length=120)
    volcano_code: Optional[str] = Field(default=None, max_length=16)
    volcano_name: Optional[str] = Field(default=None, max_length=120)
    source: str = Field(default="PVMBG - LAVA Admin", max_length=120)
    is_simulation: bool = True
    broadcast_all: bool = False
    dry_run: bool = False


class ConfigureWebhookRequest(BaseModel):
    callback_url: Optional[str] = Field(default=None, max_length=500)

    @field_validator("callback_url")
    @classmethod
    def _validate_callback_url(cls, value: Optional[str]) -> Optional[str]:
        if value is None or not value.strip():
            return None
        cleaned = value.strip()
        if not cleaned.startswith(("http://", "https://")):
            raise ValueError("callback_url harus menggunakan skema http:// atau https://.")
        return cleaned


class UpdateAiProviderRequest(BaseModel):
    api_key: Optional[str] = Field(default=None, max_length=512, description="Write-only API key baru (dienkripsi di DB).")
    clear_saved_key: bool = Field(default=False, description="Hapus override API key di DB dan kembali ke .env.")
    model: Optional[str] = Field(default=None, max_length=120)
    fallback_model: Optional[str] = Field(default=None, max_length=120)
    is_primary: Optional[bool] = None
    is_enabled: Optional[bool] = None
    validate_before_save: bool = Field(default=True, description="Validasi API key ke provider sebelum disimpan.")


class TestAiProviderRequest(BaseModel):
    api_key: Optional[str] = Field(default=None, max_length=512)
    model: Optional[str] = Field(default=None, max_length=120)


class UpdateReportRequest(BaseModel):
    status: Optional[Literal["new", "in_progress", "resolved", "rejected"]] = Field(
        default=None,
        description="new | in_progress | resolved | rejected",
    )
    priority: Optional[Literal["low", "normal", "high", "critical"]] = Field(
        default=None,
        description="low | normal | high | critical",
    )
    admin_notes: Optional[str] = Field(
        default=None,
        max_length=2000,
        description="Catatan tindak lanjut dari administrator.",
    )
    notify_reporter: bool = Field(
        default=False,
        description="Kirim pembaruan tindak lanjut ke WhatsApp pelapor.",
    )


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
    pending_consents = (
        await db.execute(
            select(func.count(WhatsAppSession.session_id)).where(
                WhatsAppSession.awaiting_location_consent.is_(True),
            )
        )
    ).scalar() or 0
    total_alerts = (await db.execute(select(func.count(DisasterAlert.id)))).scalar() or 0
    total_deliveries = (await db.execute(select(func.count(AlertDelivery.id)))).scalar() or 0
    total_citizen_reports = (await db.execute(select(func.count(CitizenReport.id)))).scalar() or 0
    pending_citizen_reports = (
        await db.execute(
            select(func.count(CitizenReport.id)).where(CitizenReport.status == "new")
        )
    ).scalar() or 0

    usage = await ChatHistoryService(db).get_usage_breakdown()
    return {
        "status": "success",
        "generated_at": datetime.utcnow().isoformat(),
        "kpi": {
            "total_whatsapp_users": total_sessions,
            "active_location_subscribers": total_subscribers,
            "pending_location_consents": pending_consents,
            "voice_alert_subscribers": voice_enabled_subscribers,
            "total_disaster_alerts": total_alerts,
            "total_alert_deliveries": total_deliveries,
            "total_citizen_reports": total_citizen_reports,
            "pending_citizen_reports": pending_citizen_reports,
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
        try:
            lvl = int(v.get("ga_status") or 1)
        except (TypeError, ValueError):
            lvl = 1
        if lvl not in counts:
            lvl = 1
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
        "source": "MAGMA Indonesia, PVMBG",
        "disclaimer": "LAVA menggunakan data resmi MAGMA Indonesia (PVMBG) dan bukan merupakan kanal peringatan resmi PVMBG.",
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
    }


@router.get("/subscribers")
async def list_subscribers(db: AsyncSession = Depends(get_db)):
    subs = (
        await db.execute(select(UserLocation).order_by(desc(UserLocation.updated_at)))
    ).scalars().all()
    pending_sessions = (
        await db.execute(
            select(WhatsAppSession)
            .where(WhatsAppSession.awaiting_location_consent.is_(True))
            .order_by(desc(WhatsAppSession.updated_at))
        )
    ).scalars().all()
    return {
        "status": "success",
        "total": len(subs),
        "pending_consent_count": len(pending_sessions),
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
        "pending_consent": [
            {
                "session_id": p.session_id,
                "phone_masked": mask_phone_number(p.phone_number),
                "display_name": p.display_name,
                "locality_name": p.pending_locality,
                "regency": p.pending_regency,
                "province": p.pending_province,
                "preferred_language": p.preferred_language,
                "updated_at": p.updated_at.isoformat() if p.updated_at else None,
            }
            for p in pending_sessions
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
async def list_alerts(limit: int = Query(default=100, ge=1, le=200), db: AsyncSession = Depends(get_db)):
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


@router.get("/conversations")
async def recent_conversations(limit: int = Query(default=50, ge=1, le=200), db: AsyncSession = Depends(get_db)):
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


@router.get("/magma/status")
async def magma_auth_status():
    """Return non-secret MAGMA API token status and cooldown window."""
    return {"status": "success", "magma_auth": get_token_status()}


@router.post("/magma/retry-login")
async def magma_retry_login():
    """Retry MAGMA login if the 1x/hour cooldown has elapsed (never bypasses rate limit)."""
    ok = await asyncio.to_thread(auto_login)
    return {"status": "success" if ok else "deferred", "logged_in": ok, "magma_auth": get_token_status()}


@router.get("/ai/providers")
async def get_ai_providers():
    """Return AI provider status, masked keys, usage totals, live rate-limit quotas, and recent call logs."""
    return await asyncio.to_thread(get_ai_providers_dashboard)


@router.put("/ai/providers/{provider}")
async def update_ai_provider(
    provider: str,
    req: UpdateAiProviderRequest,
    actor: dict = Depends(require_admin_or_api_key),
):
    """Securely update AI provider model, primary selection, or write-only encrypted API key."""
    clean_provider = provider.strip().lower()
    if clean_provider not in SUPPORTED_PROVIDERS:
        raise HTTPException(status_code=400, detail=f"Provider AI tidak didukung: {provider}")

    validation_result = None
    has_new_key = bool(req.api_key and req.api_key.strip())
    if req.validate_before_save and has_new_key and not req.clear_saved_key:
        validation_result = await asyncio.to_thread(
            test_provider_connection,
            clean_provider,
            api_key=req.api_key,
            model=req.model,
            record=True,
        )
        if not validation_result.get("ok"):
            raise HTTPException(
                status_code=400,
                detail=validation_result.get("message") or "Validasi API key gagal. Konfigurasi tidak disimpan.",
            )

    dashboard = await asyncio.to_thread(
        save_provider_config,
        clean_provider,
        api_key=req.api_key,
        clear_saved_key=req.clear_saved_key,
        model=req.model,
        fallback_model=req.fallback_model,
        is_primary=req.is_primary,
        is_enabled=req.is_enabled,
        updated_by=actor.get("email") or actor.get("type") or "admin",
    )
    return {
        "status": "success",
        "validation": validation_result,
        "dashboard": dashboard,
    }


@router.post("/ai/providers/{provider}/test")
async def test_ai_provider(provider: str, req: Optional[TestAiProviderRequest] = None):
    """Run a lightweight live ping test to inspect latency and fresh rate-limit quota headers."""
    clean_provider = provider.strip().lower()
    if clean_provider not in SUPPORTED_PROVIDERS:
        raise HTTPException(status_code=400, detail=f"Provider AI tidak didukung: {provider}")
    result = await asyncio.to_thread(
        test_provider_connection,
        clean_provider,
        api_key=req.api_key if req else None,
        model=req.model if req else None,
        record=True,
    )
    dashboard = await asyncio.to_thread(get_ai_providers_dashboard)
    return {
        "status": "success" if result.get("ok") else "failed",
        "result": result,
        "dashboard": dashboard,
    }


@router.get("/reports")
async def list_citizen_reports(
    status: Optional[str] = None,
    category: Optional[str] = None,
    limit: int = Query(default=100, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
):
    """List citizen disaster reports submitted via WhatsApp `/laporan` for admin triage & follow-up."""
    service = CitizenReportService(db)
    return await service.list_reports(status=status, category=category, limit=limit)


@router.put("/reports/{report_id}")
async def update_citizen_report(
    report_id: str,
    req: UpdateReportRequest,
    actor: dict = Depends(require_admin_or_api_key),
    db: AsyncSession = Depends(get_db),
):
    """Update status/priority/notes of a citizen report and optionally notify the reporter on WhatsApp."""
    if req.status is not None and req.status not in VALID_STATUSES:
        raise HTTPException(status_code=400, detail=f"Status pengaduan tidak valid: {req.status}")
    if req.priority is not None and req.priority not in VALID_PRIORITIES:
        raise HTTPException(status_code=400, detail=f"Prioritas pengaduan tidak valid: {req.priority}")

    service = CitizenReportService(db)
    report, whatsapp_notified, whatsapp_error = await service.update_report(
        report_id=report_id,
        status=req.status,
        priority=req.priority,
        admin_notes=req.admin_notes,
        handled_by=actor.get("email") or actor.get("type") or "admin",
        notify_reporter=req.notify_reporter,
    )
    if not report:
        raise HTTPException(status_code=404, detail="Pengaduan masyarakat tidak ditemukan.")
    return {
        "status": "success",
        "whatsapp_notified": whatsapp_notified,
        "whatsapp_error": whatsapp_error,
        "item": serialize_report(report),
    }


@router.delete("/reports/{report_id}")
async def delete_citizen_report(report_id: str, db: AsyncSession = Depends(get_db)):
    """Remove a citizen report entry from the admin inbox."""
    service = CitizenReportService(db)
    deleted = await service.delete_report(report_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Pengaduan masyarakat tidak ditemukan.")
    return {"status": "success", "deleted_id": report_id}


# =============================================================================
# RAG Knowledge Base Management (Authenticated Admin Only)
# =============================================================================


class ToggleDocumentRequest(BaseModel):
    is_active: bool


@router.get("/documents")
async def list_rag_documents(
    limit: int = Query(default=100, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
):
    """List all Knowledge Base documents with extraction, chunk, and embedding counts."""
    service = RagPipelineService(db)
    return await service.list_documents(limit=limit)


@router.post("/documents/upload", status_code=201)
async def upload_rag_document(
    file: UploadFile = File(...),
    title: Optional[str] = Form(default=None, max_length=255),
    actor: dict = Depends(require_admin_or_api_key),
    db: AsyncSession = Depends(get_db),
):
    """Upload, validate by content, chunk, embed, and store a Knowledge Base document."""
    filename = file.filename or "dokumen.pdf"
    content_bytes = await file.read()
    service = RagPipelineService(db)
    try:
        doc, message = await service.ingest_document_sync(
            filename=filename,
            content_bytes=content_bytes,
            mimetype=file.content_type,
            title=title,
            upload_source="web",
            uploaded_by=actor.get("email") or actor.get("type") or "admin",
            uploaded_by_admin_id=actor.get("id"),
        )
    except DocumentValidationError as exc:
        raise HTTPException(
            status_code=exc.http_status,
            detail={"code": exc.code, "message": exc.message},
        )
    except RuntimeError as exc:
        raise HTTPException(
            status_code=500,
            detail={"code": "processing_error", "message": str(exc)},
        )
    return {
        "status": "success",
        "message": message,
        "item": serialize_document(doc),
    }


@router.get("/documents/{doc_id}")
async def get_rag_document_detail(
    doc_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Fetch full document metadata, extracted text preview, stored chunks with bboxes, and job history."""
    service = RagPipelineService(db)
    detail = await service.get_document_detail(doc_id)
    if not detail:
        raise HTTPException(status_code=404, detail="Dokumen Knowledge Base tidak ditemukan.")
    return {"status": "success", **detail}


@router.get("/documents/{doc_id}/file")
async def download_rag_document_file(
    doc_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Stream the original uploaded file for authenticated in-browser preview."""
    doc = await db.get(RagDocument, doc_id)
    if not doc or not doc.stored_filename:
        raise HTTPException(status_code=404, detail="Berkas asli dokumen tidak tersedia.")
    file_path = get_storage_dir() / doc.stored_filename
    if not file_path.exists() or not file_path.is_file():
        raise HTTPException(status_code=404, detail="Berkas fisik dokumen tidak ditemukan.")
    return FileResponse(
        path=str(file_path),
        media_type=doc.mime_type or "application/octet-stream",
        headers={
            "Content-Disposition": f'inline; filename="{doc.original_filename}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/documents/{doc_id}/reprocess")
async def reprocess_rag_document(
    doc_id: str,
    actor: dict = Depends(require_admin_or_api_key),
    db: AsyncSession = Depends(get_db),
):
    """Re-run extraction, chunking, and embedding generation atomically for an existing document."""
    service = RagPipelineService(db)
    try:
        doc, message = await service.reprocess_document(
            doc_id,
            actor_email=actor.get("email") or actor.get("type") or "admin",
            actor_id=actor.get("id"),
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except DocumentValidationError as exc:
        raise HTTPException(
            status_code=exc.http_status,
            detail={"code": exc.code, "message": exc.message},
        )
    except RuntimeError as exc:
        raise HTTPException(
            status_code=500,
            detail={"code": "processing_error", "message": str(exc)},
        )
    return {"status": "success", "message": message, "item": serialize_document(doc)}


@router.put("/documents/{doc_id}/toggle")
async def toggle_rag_document(
    doc_id: str,
    req: ToggleDocumentRequest,
    actor: dict = Depends(require_admin_or_api_key),
    db: AsyncSession = Depends(get_db),
):
    """Activate or deactivate a completed document as an active Knowledge Base source."""
    service = RagPipelineService(db)
    try:
        doc = await service.set_document_active(
            doc_id,
            req.is_active,
            actor_email=actor.get("email") or actor.get("type") or "admin",
            actor_id=actor.get("id"),
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return {"status": "success", "item": serialize_document(doc)}


@router.delete("/documents/{doc_id}")
async def delete_rag_document(
    doc_id: str,
    actor: dict = Depends(require_admin_or_api_key),
    db: AsyncSession = Depends(get_db),
):
    """Delete a document along with all associated chunks, embeddings, jobs, and stored file."""
    service = RagPipelineService(db)
    deleted = await service.delete_document(
        doc_id,
        actor_email=actor.get("email") or actor.get("type") or "admin",
        actor_id=actor.get("id"),
    )
    if not deleted:
        raise HTTPException(status_code=404, detail="Dokumen Knowledge Base tidak ditemukan.")
    return {"status": "success", "deleted_id": doc_id}


@router.get("/audit-logs")
async def list_admin_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
):
    """Return recent security and Knowledge Base administration audit logs."""
    rows = (
        await db.execute(
            select(AdminAuditLog).order_by(desc(AdminAuditLog.created_at)).limit(limit)
        )
    ).scalars().all()
    return {
        "total": len(rows),
        "items": [
            {
                "id": r.id,
                "actor_email": r.actor_email,
                "channel": r.channel,
                "phone_masked": r.phone_masked,
                "action": r.action,
                "target_id": r.target_id,
                "status": r.status,
                "detail": r.detail,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ],
    }
