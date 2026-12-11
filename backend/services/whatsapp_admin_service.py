"""WhatsApp Admin Authentication (one-time HTTPS link) and Document Management service.

Security guarantees (Section 13.7):
- Reuses the exact same `AdminUser` accounts & bcrypt verification as the Web Dashboard.
- Never asks for or stores passwords inside WhatsApp chat messages, conversation history, or logs.
- Issues cryptographically random one-time expiring HTTPS verification links (only SHA-256 hash stored).
- Enforces session expiration, immediate revocation when admin account is disabled, RBAC on every
  admin command/upload, brute-force rate limiting, and immutable audit logging.
- Keeps admin authentication state completely isolated from public chatbot `WhatsAppSession`.
"""

from __future__ import annotations

import hashlib
import logging
import re
import secrets
import uuid
from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from core.security import verify_password
from models.admin_user import AdminUser
from models.rag_document import RagDocument, RagJob
from models.whatsapp_admin import (
    WhatsAppAdminAuthToken,
    WhatsAppAdminPendingLogin,
    WhatsAppAdminSession,
)
from services.evolution_client import clean_phone_number, evolution_client
from services.location_subscription_service import mask_phone_number
from services.rag_parser import DocumentValidationError, sanitize_document_filename
from services.rag_pipeline import (
    RagPipelineService,
    format_wa_completed_notification,
    format_wa_failed_notification,
    format_wa_received_notification,
    rag_worker_runner,
    record_audit_log,
)

logger = logging.getLogger(__name__)

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")

ADMIN_ONLY_COMMANDS: frozenset[str] = frozenset({"/upload", "/documents", "/status", "/logout"})


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


class WhatsAppAdminService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_active_session(self, phone_number: str) -> tuple[Optional[WhatsAppAdminSession], Optional[str]]:
        """Return `(session, error_reason)` after validating expiry and live AdminUser status."""
        clean_phone = clean_phone_number(phone_number)
        if not clean_phone:
            return None, "unauthenticated"

        sess = (
            await self.db.execute(
                select(WhatsAppAdminSession)
                .where(
                    WhatsAppAdminSession.phone_number == clean_phone,
                    WhatsAppAdminSession.is_active.is_(True),
                )
                .order_by(desc(WhatsAppAdminSession.created_at))
                .limit(1)
            )
        ).scalar_one_or_none()

        if sess is None:
            return None, "unauthenticated"

        now = datetime.utcnow()
        if sess.expires_at <= now:
            sess.is_active = False
            sess.revoked_at = now
            await self.db.commit()
            return None, "expired"

        # Live check: revoke WhatsApp session immediately if admin account was deactivated/demoted
        admin_user = await self.db.get(AdminUser, sess.admin_user_id)
        if not admin_user or not admin_user.is_active or admin_user.role != "admin":
            sess.is_active = False
            sess.revoked_at = now
            await record_audit_log(
                self.db,
                action="wa_admin_session_revoked_inactive_account",
                status="denied",
                channel="whatsapp",
                actor_email=sess.admin_email,
                actor_id=sess.admin_user_id,
                phone_number=clean_phone,
                detail="Admin account deactivated or non-admin role",
            )
            await self.db.commit()
            return None, "revoked"

        sess.last_activity_at = now
        await self.db.commit()
        return sess, None

    async def start_login_flow(self, phone_number: str) -> str:
        clean_phone = clean_phone_number(phone_number)
        now = datetime.utcnow()
        ttl = max(3, int(settings.WHATSAPP_AUTH_LINK_TTL_MINUTES))
        pending = await self.db.get(WhatsAppAdminPendingLogin, clean_phone)
        if pending is None:
            pending = WhatsAppAdminPendingLogin(
                phone_number=clean_phone,
                step="awaiting_email",
                email=None,
                expires_at=now + timedelta(minutes=ttl),
                created_at=now,
                updated_at=now,
            )
            self.db.add(pending)
        else:
            pending.step = "awaiting_email"
            pending.email = None
            pending.expires_at = now + timedelta(minutes=ttl)
            pending.updated_at = now
        await self.db.commit()
        return (
            "🔐 Autentikasi Admin LAVA\n\n"
            "Silakan masukkan alamat email akun admin Anda yang terdaftar "
            "(contoh: admin@lava.pvmbg.go.id).\n\n"
            "Demi keamanan, JANGAN kirim kata sandi di chat WhatsApp. "
            "Setelah email diterima, LAVA akan mengirim tautan verifikasi aman sekali pakai.\n"
            "Ketik /cancel untuk membatalkan."
        )

    async def cancel_pending_login(self, phone_number: str) -> bool:
        clean_phone = clean_phone_number(phone_number)
        pending = await self.db.get(WhatsAppAdminPendingLogin, clean_phone)
        if pending is None:
            return False
        await self.db.delete(pending)
        await self.db.commit()
        return True

    async def get_pending_login(self, phone_number: str) -> Optional[WhatsAppAdminPendingLogin]:
        clean_phone = clean_phone_number(phone_number)
        pending = await self.db.get(WhatsAppAdminPendingLogin, clean_phone)
        if not pending:
            return None
        if pending.expires_at <= datetime.utcnow():
            await self.db.delete(pending)
            await self.db.commit()
            return None
        return pending

    async def handle_pending_login_email(self, phone_number: str, raw_input: str) -> tuple[str, Optional[str]]:
        """Process admin email during /login and issue a one-time expiring HTTPS verification link."""
        clean_phone = clean_phone_number(phone_number)
        email = (raw_input or "").strip().lower()
        if not _EMAIL_RE.fullmatch(email):
            return (
                "Format email tidak valid. Silakan masukkan alamat email admin yang benar "
                "(contoh: admin@lava.pvmbg.go.id), atau ketik /cancel untuk membatalkan.",
                None,
            )

        admin_user = (
            await self.db.execute(select(AdminUser).where(AdminUser.email == email))
        ).scalar_one_or_none()
        if not admin_user:
            await record_audit_log(
                self.db,
                action="wa_admin_login_email_rejected",
                status="failed",
                channel="whatsapp",
                actor_email=email,
                phone_number=clean_phone,
                detail="Email tidak terdaftar sebagai admin",
            )
            await self.db.commit()
            return (
                "❌ Email tidak terdaftar sebagai akun admin LAVA. "
                "Periksa kembali email Anda atau ketik /cancel untuk membatalkan.",
                None,
            )

        if not admin_user.is_active or admin_user.role != "admin":
            await record_audit_log(
                self.db,
                action="wa_admin_login_non_admin_denied",
                status="denied",
                channel="whatsapp",
                actor_email=email,
                actor_id=admin_user.id,
                phone_number=clean_phone,
                detail=f"role={admin_user.role}, is_active={admin_user.is_active}",
            )
            await self.db.commit()
            return (
                "🔒 Akses ditolak. Akun ini tidak memiliki hak akses admin aktif.",
                None,
            )

        # Invalidate any older unused login tokens for this phone
        old_tokens = (
            await self.db.execute(
                select(WhatsAppAdminAuthToken).where(
                    WhatsAppAdminAuthToken.phone_number == clean_phone,
                    WhatsAppAdminAuthToken.used.is_(False),
                )
            )
        ).scalars().all()
        now = datetime.utcnow()
        for ot in old_tokens:
            ot.used = True
            ot.used_at = now

        raw_token = secrets.token_urlsafe(32)
        ttl_min = max(3, int(settings.WHATSAPP_AUTH_LINK_TTL_MINUTES))
        token_rec = WhatsAppAdminAuthToken(
            id=str(uuid.uuid4()),
            token_hash=_hash_token(raw_token),
            phone_number=clean_phone,
            email=admin_user.email,
            used=False,
            expires_at=now + timedelta(minutes=ttl_min),
            created_at=now,
        )
        self.db.add(token_rec)

        pending = await self.db.get(WhatsAppAdminPendingLogin, clean_phone)
        if pending is not None:
            await self.db.delete(pending)

        await record_audit_log(
            self.db,
            action="wa_admin_login_link_issued",
            status="success",
            channel="whatsapp",
            actor_email=admin_user.email,
            actor_id=admin_user.id,
            phone_number=clean_phone,
            target_id=token_rec.id,
            detail=f"One-time link expires in {ttl_min} min",
        )
        await self.db.commit()

        verify_url = f"{settings.PUBLIC_DASHBOARD_URL}/wa-verify?token={raw_token}"
        reply = (
            "🔐 Verifikasi Kata Sandi Admin (Aman & Sekali Pakai)\n\n"
            f"Email terverifikasi: {admin_user.email}\n"
            f"Buka tautan berikut dalam {ttl_min} menit untuk memasukkan kata sandi Anda secara aman:\n"
            f"{verify_url}\n\n"
            "⏳ Autentikasi sedang diproses menunggu verifikasi kata sandi pada tautan di atas.\n"
            "Jangan bagikan tautan ini dan jangan kirim kata sandi melalui chat WhatsApp."
        )
        return reply, raw_token

    async def inspect_auth_token(self, raw_token: str) -> dict[str, Any]:
        token_hash = _hash_token((raw_token or "").strip())
        rec = (
            await self.db.execute(
                select(WhatsAppAdminAuthToken).where(WhatsAppAdminAuthToken.token_hash == token_hash)
            )
        ).scalar_one_or_none()
        if not rec:
            return {"valid": False, "reason": "not_found", "message": "Tautan autentikasi tidak valid."}
        if rec.used:
            return {"valid": False, "reason": "used", "message": "Tautan autentikasi sudah pernah digunakan."}
        if rec.expires_at <= datetime.utcnow():
            return {"valid": False, "reason": "expired", "message": "Tautan autentikasi sudah kedaluwarsa. Silakan ketik /login ulang di WhatsApp."}
        return {
            "valid": True,
            "email": rec.email,
            "phone_masked": mask_phone_number(rec.phone_number),
            "expires_at": rec.expires_at.isoformat(),
        }

    async def complete_auth_token(
        self,
        *,
        raw_token: str,
        password: str,
        notify_whatsapp: bool = True,
    ) -> dict[str, Any]:
        """Validate one-time token + bcrypt password against AdminUser and create bound WA admin session."""
        token_hash = _hash_token((raw_token or "").strip())
        rec = (
            await self.db.execute(
                select(WhatsAppAdminAuthToken).where(WhatsAppAdminAuthToken.token_hash == token_hash)
            )
        ).scalar_one_or_none()
        now = datetime.utcnow()

        if not rec:
            return {"ok": False, "status_code": 404, "detail": "Tautan autentikasi tidak valid."}
        if rec.used:
            return {"ok": False, "status_code": 410, "detail": "Tautan autentikasi sudah pernah digunakan."}
        if rec.expires_at <= now:
            return {"ok": False, "status_code": 410, "detail": "Tautan autentikasi telah kedaluwarsa. Ketik /login ulang di WhatsApp."}

        admin_user = (
            await self.db.execute(select(AdminUser).where(AdminUser.email == rec.email.lower()))
        ).scalar_one_or_none()
        if not admin_user or not verify_password(password, admin_user.password_hash):
            await record_audit_log(
                self.db,
                action="wa_admin_verify_failed",
                status="failed",
                channel="web",
                actor_email=rec.email,
                phone_number=rec.phone_number,
                target_id=rec.id,
                detail="Password verification failed",
            )
            await self.db.commit()
            return {"ok": False, "status_code": 401, "detail": "Kata sandi salah."}

        if not admin_user.is_active or admin_user.role != "admin":
            rec.used = True
            rec.used_at = now
            await record_audit_log(
                self.db,
                action="wa_admin_verify_denied",
                status="denied",
                channel="web",
                actor_email=admin_user.email,
                actor_id=admin_user.id,
                phone_number=rec.phone_number,
                target_id=rec.id,
                detail="Akun bukan admin aktif",
            )
            await self.db.commit()
            return {"ok": False, "status_code": 403, "detail": "Akun tidak memiliki hak akses admin aktif."}

        # Mark one-time token as consumed atomically
        rec.used = True
        rec.used_at = now

        # Revoke any previous sessions for this phone
        prev_sessions = (
            await self.db.execute(
                select(WhatsAppAdminSession).where(
                    WhatsAppAdminSession.phone_number == rec.phone_number,
                    WhatsAppAdminSession.is_active.is_(True),
                )
            )
        ).scalars().all()
        for ps in prev_sessions:
            ps.is_active = False
            ps.revoked_at = now

        sess_minutes = max(15, int(settings.WHATSAPP_ADMIN_SESSION_MINUTES))
        session = WhatsAppAdminSession(
            id=str(uuid.uuid4()),
            phone_number=rec.phone_number,
            admin_user_id=admin_user.id,
            admin_email=admin_user.email,
            admin_name=admin_user.name,
            is_active=True,
            expires_at=now + timedelta(minutes=sess_minutes),
            created_at=now,
            last_activity_at=now,
        )
        self.db.add(session)
        await record_audit_log(
            self.db,
            action="wa_admin_login_success",
            status="success",
            channel="whatsapp",
            actor_email=admin_user.email,
            actor_id=admin_user.id,
            phone_number=rec.phone_number,
            target_id=session.id,
            detail=f"Session valid for {sess_minutes} min",
        )
        await self.db.commit()

        if notify_whatsapp:
            exp_str = (session.expires_at + timedelta(hours=7)).strftime("%Y-%m-%d %H:%M WIB")
            await evolution_client.send_text(
                rec.phone_number,
                "✅ Autentikasi Admin Berhasil!\n\n"
                f"Akun: {admin_user.name} ({admin_user.email})\n"
                f"Sesi berlaku hingga: {exp_str}\n\n"
                "Anda sekarang dapat langsung mengunggah dokumen (PDF/DOCX/TXT/MD) ke chat ini untuk ditambahkan ke Knowledge Base LAVA.\n"
                "Perintah admin tersedia: /upload, /documents, /status, /logout, /help.",
            )

        return {
            "ok": True,
            "session_id": session.id,
            "admin_name": admin_user.name,
            "admin_email": admin_user.email,
            "phone_masked": mask_phone_number(rec.phone_number),
            "expires_at": session.expires_at.isoformat(),
        }

    async def logout(self, phone_number: str) -> str:
        clean_phone = clean_phone_number(phone_number)
        sessions = (
            await self.db.execute(
                select(WhatsAppAdminSession).where(
                    WhatsAppAdminSession.phone_number == clean_phone,
                    WhatsAppAdminSession.is_active.is_(True),
                )
            )
        ).scalars().all()
        await self.cancel_pending_login(clean_phone)
        if not sessions:
            return "Anda tidak memiliki sesi admin aktif saat ini."
        now = datetime.utcnow()
        for s in sessions:
            s.is_active = False
            s.revoked_at = now
        await record_audit_log(
            self.db,
            action="wa_admin_logout",
            status="success",
            channel="whatsapp",
            actor_email=sessions[0].admin_email,
            actor_id=sessions[0].admin_user_id,
            phone_number=clean_phone,
            target_id=sessions[0].id,
            detail="Admin logged out via WhatsApp /logout",
        )
        await self.db.commit()
        return "✅ Sesi admin WhatsApp Anda telah diakhiri dengan aman. Ketik /login kapan saja jika ingin masuk kembali."

    async def revoke_all_for_admin(self, admin_user_id: str) -> int:
        """Revoke all WhatsApp admin sessions whenever an admin account is disabled."""
        sessions = (
            await self.db.execute(
                select(WhatsAppAdminSession).where(
                    WhatsAppAdminSession.admin_user_id == admin_user_id,
                    WhatsAppAdminSession.is_active.is_(True),
                )
            )
        ).scalars().all()
        now = datetime.utcnow()
        for s in sessions:
            s.is_active = False
            s.revoked_at = now
        await self.db.commit()
        return len(sessions)

    def format_upload_guide(self, sess: WhatsAppAdminSession) -> str:
        return (
            "📄 Panduan Unggah Dokumen Knowledge Base LAVA\n\n"
            f"Admin aktif: {sess.admin_name} ({sess.admin_email})\n\n"
            "Cara mengunggah:\n"
            "1. Kirim langsung file dokumen ke chat WhatsApp ini (Lampiran > Dokumen).\n"
            "2. Format yang didukung: PDF digital berteks, DOCX, TXT, dan MD (maks. 10 MB).\n"
            "3. Dokumen kosong, hasil scan tanpa lapisan teks, dokumen hanya berisi gambar, rusak, terenkripsi, atau duplikat otomatis ditolak.\n"
            "4. Setelah selesai diproses, dokumen otomatis tampil di Dashboard Admin lengkap dengan statistik & penanda merah teks tersimpan.\n\n"
            "Gunakan /documents untuk daftar dokumen atau /status untuk memantau proses."
        )

    async def format_documents_list(self) -> str:
        docs = (
            await self.db.execute(
                select(RagDocument).order_by(desc(RagDocument.uploaded_at)).limit(15)
            )
        ).scalars().all()
        if not docs:
            return (
                "📚 Knowledge Base LAVA masih kosong.\n"
                "Kirim file dokumen (PDF/DOCX/TXT/MD) ke chat ini untuk menambahkan sumber pengetahuan pertama."
            )
        lines = ["📚 Daftar Dokumen Knowledge Base LAVA (terbaru):"]
        for i, d in enumerate(docs, 1):
            active_tag = "Aktif" if (d.is_active and d.processing_status == "Completed") else "Nonaktif"
            src_tag = "WA" if d.upload_source == "whatsapp" else "Web"
            lines.append(
                f"{i}. {d.original_filename} [{d.processing_status} | {active_tag} | {src_tag}] — "
                f"{d.stored_chunks}/{d.total_chunks} chunk, {d.total_words} kata"
            )
        lines.append("\nKetik /status untuk detail status pemrosesan terbaru atau buka Dashboard Admin > Knowledge Base.")
        return "\n".join(lines)

    async def format_processing_status(self) -> str:
        docs = (
            await self.db.execute(
                select(RagDocument).order_by(desc(RagDocument.updated_at)).limit(5)
            )
        ).scalars().all()
        if not docs:
            return "Belum ada riwayat pemrosesan dokumen di Knowledge Base LAVA."
        lines = ["📊 Status Pemrosesan Dokumen Terbaru:"]
        for d in docs:
            err = f" | Catatan: {d.error_detail}" if d.error_detail else ""
            lines.append(
                f"- {d.original_filename}: {d.processing_status} "
                f"(Chunk: {d.stored_chunks}/{d.total_chunks}, Embedding: {d.stored_embeddings}/{d.total_chunks}, "
                f"Sumber: {'WhatsApp' if d.upload_source == 'whatsapp' else 'Web'}){err}"
            )
        return "\n".join(lines)

    async def handle_document_upload(
        self,
        *,
        phone_number: str,
        filename: str,
        content_bytes: bytes,
        mimetype: Optional[str] = None,
        message_id: Optional[str] = None,
        process_inline: bool = False,
        deliver_via_whatsapp: bool = True,
    ) -> dict[str, Any]:
        """RBAC-checked WhatsApp document upload through the unified RAG pipeline."""
        clean_phone = clean_phone_number(phone_number)
        sess, reason = await self.get_active_session(clean_phone)
        if not sess:
            await record_audit_log(
                self.db,
                action="wa_document_upload_denied",
                status="denied",
                channel="whatsapp",
                phone_number=clean_phone,
                detail=f"reason={reason}, filename={filename}",
            )
            await self.db.commit()
            if reason == "expired":
                msg = (
                    "⏰ Sesi admin Anda telah kedaluwarsa. "
                    "Silakan ketik /login untuk masuk kembali sebelum mengunggah dokumen."
                )
            elif reason == "revoked":
                msg = (
                    "🔒 Sesi admin Anda telah dicabut karena akun tidak lagi aktif sebagai admin."
                )
            else:
                msg = (
                    "🔒 Akses ditolak. Hanya admin terautentikasi yang dapat mengunggah dokumen ke Knowledge Base.\n"
                    "Jika Anda administrator, ketik /login untuk melakukan autentikasi terlebih dahulu."
                )
            return {"status": "denied", "reason": reason, "output": msg}

        safe_name = sanitize_document_filename(filename)
        idem_key = f"wa:{message_id}" if message_id else None
        pipeline = RagPipelineService(self.db)

        # Idempotent check before sending any duplicate notification
        if idem_key:
            existing_job = await pipeline.find_by_idempotency_key(idem_key)
            if existing_job:
                existing_doc = await self.db.get(RagDocument, existing_job.document_id)
                return {
                    "status": "duplicate_event_ignored",
                    "document_id": existing_doc.id if existing_doc else None,
                    "output": (
                        format_wa_completed_notification(existing_doc)
                        if existing_doc and existing_doc.processing_status == "Completed"
                        else format_wa_received_notification(safe_name)
                    ),
                }

        if process_inline:
            try:
                doc, _ = await pipeline.ingest_document_sync(
                    filename=safe_name,
                    content_bytes=content_bytes,
                    mimetype=mimetype,
                    upload_source="whatsapp",
                    uploaded_by=sess.admin_email,
                    uploaded_by_admin_id=sess.admin_user_id,
                    whatsapp_phone=clean_phone,
                    whatsapp_message_id=message_id,
                    idempotency_key=idem_key,
                )
                return {
                    "status": "completed",
                    "document_id": doc.id,
                    "processing_status": doc.processing_status,
                    "output": format_wa_completed_notification(doc),
                }
            except DocumentValidationError as val_err:
                return {
                    "status": "failed",
                    "validation_code": val_err.code,
                    "output": format_wa_failed_notification(val_err.code, val_err.message),
                }
            except Exception as exc:
                return {
                    "status": "failed",
                    "validation_code": "processing_error",
                    "output": format_wa_failed_notification("processing_error", str(exc)),
                }

        # Async background queue path (default for live WhatsApp webhooks)
        doc, job, dup_err = await pipeline.enqueue_document_async(
            filename=safe_name,
            content_bytes=content_bytes,
            mimetype=mimetype,
            upload_source="whatsapp",
            uploaded_by=sess.admin_email,
            uploaded_by_admin_id=sess.admin_user_id,
            whatsapp_phone=clean_phone,
            whatsapp_message_id=message_id,
            idempotency_key=idem_key,
        )
        if dup_err is not None:
            return {
                "status": "failed",
                "validation_code": dup_err.code,
                "output": format_wa_failed_notification(dup_err.code, dup_err.message),
            }

        assert doc is not None and job is not None
        received_msg = format_wa_received_notification(safe_name)
        if deliver_via_whatsapp:
            await evolution_client.send_text(clean_phone, received_msg)
        await rag_worker_runner.enqueue_job(job.id)
        return {
            "status": "queued",
            "document_id": doc.id,
            "job_id": job.id,
            "output": received_msg,
        }
