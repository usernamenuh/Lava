"""Unified RAG document ingestion, validation, persistence, and async worker queue.

Shared identically by both Web Admin Dashboard uploads and WhatsApp Admin uploads:
- Single pipeline, single validation engine, cross-platform SHA-256 deduplication.
- Atomic database persistence with automatic rollback on embedding or storage failure.
- Persistent `rag_jobs` tracking with idempotency, timeout, controlled retry, and
  WhatsApp completion notifications backed by live verified DB counts.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import delete, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from db.session import async_session
from models.rag_document import RagChunk, RagDocument, RagJob
from models.whatsapp_admin import AdminAuditLog
from services.evolution_client import evolution_client
from services.location_subscription_service import mask_phone_number
from services.rag_embeddings import generate_embeddings
from services.rag_parser import (
    DocumentValidationError,
    VALIDATION_MESSAGES,
    sanitize_document_filename,
    validate_and_parse_document,
)

logger = logging.getLogger(__name__)


def get_storage_dir() -> Path:
    path = Path(settings.RAG_STORAGE_DIR)
    path.mkdir(parents=True, exist_ok=True)
    return path


def compute_content_hash(content_bytes: bytes) -> str:
    return hashlib.sha256(content_bytes).hexdigest()


def _format_int_id(value: int) -> str:
    return f"{int(value):,}".replace(",", ".")


def format_wa_received_notification(filename: str) -> str:
    return (
        "📥 Dokumen Diterima\n\n"
        f"Nama: {filename}\n\n"
        "Dokumen sedang divalidasi dan diproses. Mohon tunggu hingga proses selesai."
    )


def format_wa_completed_notification(doc: RagDocument) -> str:
    source_label = "WhatsApp" if doc.upload_source == "whatsapp" else "Web"
    return (
        "✅ Dokumen Berhasil Diproses\n\n"
        f"- Nama dokumen: {doc.original_filename}\n"
        f"- Jumlah halaman: {_format_int_id(doc.total_pages)}\n"
        f"- Halaman dengan teks: {_format_int_id(doc.pages_with_text)}\n"
        f"- Jumlah kata: {_format_int_id(doc.total_words)}\n"
        f"- Jumlah karakter: {_format_int_id(doc.total_characters)}\n"
        f"- Jumlah chunk: {_format_int_id(doc.total_chunks)}\n"
        f"- Chunk tersimpan: {_format_int_id(doc.stored_chunks)}/{_format_int_id(doc.total_chunks)}\n"
        f"- Embedding tersimpan: {_format_int_id(doc.stored_embeddings)}/{_format_int_id(doc.total_chunks)}\n"
        f"- Sumber upload: {source_label}\n"
        f"- Status: {doc.processing_status}\n\n"
        "Dokumen telah berhasil ditambahkan ke Knowledge Base dan tersedia pada dashboard admin."
    )


def format_wa_failed_notification(validation_code: Optional[str], error_detail: Optional[str]) -> str:
    if validation_code == "empty_document":
        return (
            "❌ Dokumen Gagal Diproses\n\n"
            "Dokumen kosong dan tidak mengandung teks yang dapat diproses. Silakan unggah dokumen lain."
        )
    if validation_code == "scanned_document":
        return (
            "❌ Dokumen Gagal Diproses\n\n"
            "Dokumen hasil scan belum didukung oleh fitur ini. Silakan unggah dokumen digital yang memiliki lapisan teks."
        )
    if validation_code == "image_only":
        return (
            "❌ Dokumen Gagal Diproses\n\n"
            "Dokumen hanya berisi gambar dan tidak memiliki teks yang dapat diekstraksi."
        )
    if validation_code == "duplicate_document":
        return (
            "⚠️ Dokumen Sudah Tersedia\n\n"
            "Dokumen ini telah terdaftar dalam Knowledge Base. Tidak ada data baru yang ditambahkan."
        )
    reason = error_detail or "Terjadi kesalahan saat memproses dokumen."
    return f"❌ Dokumen Gagal Diproses\n\n{reason}"


def serialize_document(doc: RagDocument, *, include_text: bool = False) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": doc.id,
        "title": doc.title,
        "original_filename": doc.original_filename,
        "file_type": doc.file_type,
        "mime_type": doc.mime_type,
        "file_size_bytes": doc.file_size_bytes,
        "content_hash": doc.content_hash,
        "upload_source": doc.upload_source,
        "uploaded_by": doc.uploaded_by,
        "uploaded_by_admin_id": doc.uploaded_by_admin_id,
        "whatsapp_phone_masked": mask_phone_number(doc.whatsapp_phone) if doc.whatsapp_phone else None,
        "processing_status": doc.processing_status,
        "validation_code": doc.validation_code,
        "error_detail": doc.error_detail,
        "is_active": bool(doc.is_active),
        "total_pages": doc.total_pages,
        "pages_with_text": doc.pages_with_text,
        "total_images": doc.total_images,
        "total_words": doc.total_words,
        "total_characters": doc.total_characters,
        "total_chunks": doc.total_chunks,
        "stored_chunks": doc.stored_chunks,
        "stored_embeddings": doc.stored_embeddings,
        "embedding_model": doc.embedding_model,
        "page_dimensions": doc.page_dimensions_json or [],
        "has_stored_file": bool(doc.stored_filename and (get_storage_dir() / doc.stored_filename).exists()),
        "uploaded_at": doc.uploaded_at.isoformat() if doc.uploaded_at else None,
        "processing_started_at": doc.processing_started_at.isoformat() if doc.processing_started_at else None,
        "processing_completed_at": doc.processing_completed_at.isoformat() if doc.processing_completed_at else None,
        "updated_at": doc.updated_at.isoformat() if doc.updated_at else None,
    }
    if include_text:
        data["extracted_text_preview"] = doc.extracted_text_preview or ""
    return data


def serialize_chunk(chunk: RagChunk) -> dict[str, Any]:
    return {
        "id": chunk.id,
        "document_id": chunk.document_id,
        "chunk_index": chunk.chunk_index,
        "page_number": chunk.page_number,
        "char_start": chunk.char_start,
        "char_end": chunk.char_end,
        "char_count": chunk.char_count,
        "word_count": chunk.word_count,
        "content": chunk.content,
        "bboxes": chunk.bboxes_json or [],
        "embedding_dim": chunk.embedding_dim,
        "embedding_model": chunk.embedding_model,
        "storage_status": chunk.storage_status,
        "created_at": chunk.created_at.isoformat() if chunk.created_at else None,
    }


def _safe_unlink_stored_file(stored_filename: Optional[str]) -> None:
    if not stored_filename:
        return
    try:
        target = get_storage_dir() / stored_filename
        if target.exists() and target.is_file():
            target.unlink()
    except Exception as exc:
        logger.warning("[RAG_STORAGE] Could not delete stored file %s: %s", stored_filename, exc)


async def record_audit_log(
    db: AsyncSession,
    *,
    action: str,
    status: str = "success",
    channel: str = "web",
    actor_email: Optional[str] = None,
    actor_id: Optional[str] = None,
    phone_number: Optional[str] = None,
    target_id: Optional[str] = None,
    detail: Optional[str] = None,
) -> None:
    log = AdminAuditLog(
        id=str(uuid.uuid4()),
        actor_email=actor_email,
        actor_id=actor_id,
        channel=channel,
        phone_masked=mask_phone_number(phone_number) if phone_number else None,
        action=action,
        target_id=target_id,
        status=status,
        detail=(detail or "")[:1000] or None,
        created_at=datetime.utcnow(),
    )
    db.add(log)
    await db.flush()


class RagPipelineService:
    """Core unified RAG document ingestion & Knowledge Base management service."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def find_duplicate_by_hash(
        self,
        content_hash: str,
        *,
        exclude_doc_id: Optional[str] = None,
    ) -> Optional[RagDocument]:
        stmt = select(RagDocument).where(
            RagDocument.content_hash == content_hash,
            RagDocument.processing_status.in_(("Pending", "Validating", "Processing", "Completed")),
        )
        if exclude_doc_id:
            stmt = stmt.where(RagDocument.id != exclude_doc_id)
        return (await self.db.execute(stmt.limit(1))).scalar_one_or_none()

    async def find_by_idempotency_key(self, idempotency_key: str) -> Optional[RagJob]:
        if not idempotency_key:
            return None
        return (
            await self.db.execute(
                select(RagJob).where(RagJob.idempotency_key == idempotency_key).limit(1)
            )
        ).scalar_one_or_none()

    async def ingest_document_sync(
        self,
        *,
        filename: str,
        content_bytes: bytes,
        mimetype: Optional[str] = None,
        title: Optional[str] = None,
        upload_source: str = "web",
        uploaded_by: str = "admin",
        uploaded_by_admin_id: Optional[str] = None,
        whatsapp_phone: Optional[str] = None,
        whatsapp_message_id: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> tuple[RagDocument, str]:
        """Synchronously validate, parse, embed, and store a document with atomic rollback.

        Returns `(doc, user_message)`. On validation or processing failure, persists a `Failed`
        document record with `is_active=False`, zero chunks/embeddings, and raises
        `DocumentValidationError` (for validation rejects) or stores error detail cleanly.
        """
        safe_name = sanitize_document_filename(filename)
        ext = safe_name.rsplit(".", 1)[-1].lower() if "." in safe_name else "unknown"
        doc_title = (title or safe_name.rsplit(".", 1)[0]).strip()[:255] or safe_name
        content_hash = compute_content_hash(content_bytes)

        # Idempotency check (prevents duplicate processing on webhook retries)
        if idempotency_key:
            existing_job = await self.find_by_idempotency_key(idempotency_key)
            if existing_job:
                existing_doc = await self.db.get(RagDocument, existing_job.document_id)
                if existing_doc:
                    return existing_doc, VALIDATION_MESSAGES["ok_digital"]

        # Cross-platform duplicate check (Web <-> WhatsApp) BEFORE persisting a new record
        duplicate = await self.find_duplicate_by_hash(content_hash)
        if duplicate is not None:
            await record_audit_log(
                self.db,
                action="rag_document_upload",
                status="failed",
                channel=upload_source,
                actor_email=uploaded_by,
                actor_id=uploaded_by_admin_id,
                phone_number=whatsapp_phone,
                target_id=duplicate.id,
                detail=f"Duplicate rejected: {safe_name} matches {duplicate.original_filename}",
            )
            await self.db.commit()
            raise DocumentValidationError("duplicate_document", http_status=409)

        now = datetime.utcnow()
        doc = RagDocument(
            id=str(uuid.uuid4()),
            title=doc_title,
            original_filename=safe_name,
            file_type=ext[:32],
            mime_type=(mimetype or "application/octet-stream").split(";", 1)[0].strip()[:120],
            file_size_bytes=len(content_bytes),
            content_hash=content_hash,
            upload_source=upload_source,
            uploaded_by=uploaded_by,
            uploaded_by_admin_id=uploaded_by_admin_id,
            whatsapp_phone=whatsapp_phone,
            whatsapp_message_id=whatsapp_message_id,
            processing_status="Pending",
            is_active=False,
            uploaded_at=now,
            processing_started_at=now,
            updated_at=now,
        )
        job = RagJob(
            id=str(uuid.uuid4()),
            document_id=doc.id,
            idempotency_key=idempotency_key,
            status="Validating",
            attempts=1,
            started_at=now,
            created_at=now,
            updated_at=now,
        )
        self.db.add(doc)
        self.db.add(job)
        doc.processing_status = "Validating"
        await self.db.commit()

        return await self._execute_processing_on_doc(
            doc=doc,
            job=job,
            content_bytes=content_bytes,
            mimetype=mimetype,
        )

    async def enqueue_document_async(
        self,
        *,
        filename: str,
        content_bytes: bytes,
        mimetype: Optional[str] = None,
        title: Optional[str] = None,
        upload_source: str = "whatsapp",
        uploaded_by: str = "admin",
        uploaded_by_admin_id: Optional[str] = None,
        whatsapp_phone: Optional[str] = None,
        whatsapp_message_id: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> tuple[Optional[RagDocument], Optional[RagJob], Optional[DocumentValidationError]]:
        """Create a Pending document + RagJob immediately for non-blocking background processing."""
        safe_name = sanitize_document_filename(filename)
        ext = safe_name.rsplit(".", 1)[-1].lower() if "." in safe_name else "unknown"
        doc_title = (title or safe_name.rsplit(".", 1)[0]).strip()[:255] or safe_name
        content_hash = compute_content_hash(content_bytes)

        if idempotency_key:
            existing_job = await self.find_by_idempotency_key(idempotency_key)
            if existing_job:
                existing_doc = await self.db.get(RagDocument, existing_job.document_id)
                return existing_doc, existing_job, None

        duplicate = await self.find_duplicate_by_hash(content_hash)
        if duplicate is not None:
            await record_audit_log(
                self.db,
                action="rag_document_upload",
                status="failed",
                channel=upload_source,
                actor_email=uploaded_by,
                actor_id=uploaded_by_admin_id,
                phone_number=whatsapp_phone,
                target_id=duplicate.id,
                detail=f"Cross-platform duplicate rejected: {safe_name}",
            )
            await self.db.commit()
            return None, None, DocumentValidationError("duplicate_document", http_status=409)

        now = datetime.utcnow()
        doc_id = str(uuid.uuid4())
        # Store incoming bytes temporarily so async worker can process/retry without holding RAM
        stored_name = f"{doc_id}.{ext if ext.isalnum() else 'bin'}"
        (get_storage_dir() / stored_name).write_bytes(content_bytes)

        doc = RagDocument(
            id=doc_id,
            title=doc_title,
            original_filename=safe_name,
            stored_filename=stored_name,
            file_type=ext[:32],
            mime_type=(mimetype or "application/octet-stream").split(";", 1)[0].strip()[:120],
            file_size_bytes=len(content_bytes),
            content_hash=content_hash,
            upload_source=upload_source,
            uploaded_by=uploaded_by,
            uploaded_by_admin_id=uploaded_by_admin_id,
            whatsapp_phone=whatsapp_phone,
            whatsapp_message_id=whatsapp_message_id,
            processing_status="Pending",
            is_active=False,
            uploaded_at=now,
            updated_at=now,
        )
        job = RagJob(
            id=str(uuid.uuid4()),
            document_id=doc.id,
            idempotency_key=idempotency_key,
            status="Pending",
            attempts=0,
            max_attempts=3,
            created_at=now,
            updated_at=now,
        )
        self.db.add(doc)
        self.db.add(job)
        await self.db.commit()
        await self.db.refresh(doc)
        await self.db.refresh(job)
        return doc, job, None

    async def _execute_processing_on_doc(
        self,
        *,
        doc: RagDocument,
        job: RagJob,
        content_bytes: bytes,
        mimetype: Optional[str] = None,
    ) -> tuple[RagDocument, str]:
        now = datetime.utcnow()
        doc.processing_status = "Validating"
        doc.processing_started_at = now
        doc.error_detail = None
        doc.validation_code = None
        job.status = "Validating"
        job.started_at = now
        job.updated_at = now
        await self.db.commit()

        # Step 1: Deep content validation, text & bounding-box extraction, chunking
        try:
            parsed = await asyncio.to_thread(
                validate_and_parse_document,
                doc.original_filename,
                content_bytes,
                mimetype or doc.mime_type,
            )
        except DocumentValidationError as exc:
            _safe_unlink_stored_file(doc.stored_filename)
            doc.stored_filename = None
            doc.processing_status = "Failed"
            doc.validation_code = exc.code
            doc.error_detail = exc.message
            doc.is_active = False
            doc.total_chunks = 0
            doc.stored_chunks = 0
            doc.stored_embeddings = 0
            doc.processing_completed_at = datetime.utcnow()
            doc.updated_at = datetime.utcnow()
            job.status = "Failed"
            job.error_message = exc.message
            job.completed_at = datetime.utcnow()
            job.updated_at = datetime.utcnow()
            await record_audit_log(
                self.db,
                action="rag_document_validation_failed",
                status="failed",
                channel=doc.upload_source,
                actor_email=doc.uploaded_by,
                actor_id=doc.uploaded_by_admin_id,
                phone_number=doc.whatsapp_phone,
                target_id=doc.id,
                detail=f"{doc.original_filename}: [{exc.code}] {exc.message}",
            )
            await self.db.commit()
            raise

        # Step 2: Transition to Processing & persist raw file safely for authenticated preview
        doc.processing_status = "Processing"
        doc.file_type = parsed.file_type
        doc.mime_type = parsed.mime_type
        job.status = "Processing"
        job.updated_at = datetime.utcnow()
        stored_name = f"{doc.id}.{parsed.file_type}"
        target_path = get_storage_dir() / stored_name
        if not target_path.exists():
            target_path.write_bytes(content_bytes)
        if doc.stored_filename and doc.stored_filename != stored_name:
            _safe_unlink_stored_file(doc.stored_filename)
        doc.stored_filename = stored_name
        await self.db.commit()

        # Step 3: Embedding generation + atomic DB transaction (rollback if ANY step fails!)
        try:
            chunk_texts = [c.cleaned_content for c in parsed.chunks]
            vectors, embed_model = await asyncio.to_thread(generate_embeddings, chunk_texts)
            if len(vectors) != len(parsed.chunks) or any(not v for v in vectors):
                raise RuntimeError("Gagal menghasilkan vektor embedding lengkap untuk seluruh chunk dokumen.")

            # Replace any prior chunks atomically inside a single transaction
            await self.db.execute(delete(RagChunk).where(RagChunk.document_id == doc.id))
            chunk_models: list[RagChunk] = []
            for c_data, vec in zip(parsed.chunks, vectors):
                chunk_models.append(
                    RagChunk(
                        id=str(uuid.uuid4()),
                        document_id=doc.id,
                        chunk_index=c_data.chunk_index,
                        page_number=c_data.page_number,
                        char_start=c_data.char_start,
                        char_end=c_data.char_end,
                        char_count=c_data.char_count,
                        word_count=c_data.word_count,
                        content=c_data.content,
                        cleaned_content=c_data.cleaned_content,
                        bboxes_json=c_data.bboxes,
                        embedding_json=vec,
                        embedding_dim=len(vec),
                        embedding_model=embed_model,
                        storage_status="stored",
                        created_at=datetime.utcnow(),
                    )
                )
            self.db.add_all(chunk_models)
            await self.db.flush()

            # Verify actual stored chunk & embedding counts directly from database
            stored_chunk_count = int(
                (
                    await self.db.execute(
                        select(func.count(RagChunk.id)).where(RagChunk.document_id == doc.id)
                    )
                ).scalar()
                or 0
            )
            stored_embed_count = int(
                (
                    await self.db.execute(
                        select(func.count(RagChunk.id)).where(
                            RagChunk.document_id == doc.id,
                            RagChunk.embedding_dim > 0,
                        )
                    )
                ).scalar()
                or 0
            )
            if stored_chunk_count != len(parsed.chunks) or stored_embed_count != len(parsed.chunks):
                raise RuntimeError(
                    f"Inkonsistensi penyimpanan database: chunk={stored_chunk_count}/{len(parsed.chunks)}, "
                    f"embedding={stored_embed_count}/{len(parsed.chunks)}."
                )

            done_at = datetime.utcnow()
            doc.processing_status = "Completed"
            doc.validation_code = parsed.validation_code
            doc.error_detail = None
            doc.is_active = True
            doc.total_pages = parsed.total_pages
            doc.pages_with_text = parsed.pages_with_text
            doc.total_images = parsed.total_images
            doc.total_words = parsed.total_words
            doc.total_characters = parsed.total_characters
            doc.total_chunks = len(parsed.chunks)
            doc.stored_chunks = stored_chunk_count
            doc.stored_embeddings = stored_embed_count
            doc.embedding_model = embed_model
            doc.page_dimensions_json = parsed.page_dimensions
            doc.extracted_text_preview = parsed.extracted_text[:60000]
            doc.processing_completed_at = done_at
            doc.updated_at = done_at

            job.status = "Completed"
            job.error_message = None
            job.completed_at = done_at
            job.updated_at = done_at

            await record_audit_log(
                self.db,
                action="rag_document_completed",
                status="success",
                channel=doc.upload_source,
                actor_email=doc.uploaded_by,
                actor_id=doc.uploaded_by_admin_id,
                phone_number=doc.whatsapp_phone,
                target_id=doc.id,
                detail=f"{doc.original_filename}: {stored_chunk_count} chunks, {parsed.total_words} words",
            )
            await self.db.commit()
            await self.db.refresh(doc)
            return doc, parsed.success_message

        except Exception as exc:
            # Roll back partial chunks/embeddings so DB stays 100% consistent!
            await self.db.rollback()
            logger.exception("[RAG_PIPELINE] Processing/storage failed for %s: %s", doc.id, exc)
            failed_doc = await self.db.get(RagDocument, doc.id)
            failed_job = await self.db.get(RagJob, job.id)
            err_text = f"Gagal memproses atau menyimpan ke database: {exc}"
            if failed_doc is not None:
                await self.db.execute(delete(RagChunk).where(RagChunk.document_id == failed_doc.id))
                failed_doc.processing_status = "Failed"
                failed_doc.validation_code = "processing_error"
                failed_doc.error_detail = err_text[:1000]
                failed_doc.is_active = False
                failed_doc.total_chunks = 0
                failed_doc.stored_chunks = 0
                failed_doc.stored_embeddings = 0
                failed_doc.processing_completed_at = datetime.utcnow()
                failed_doc.updated_at = datetime.utcnow()
            if failed_job is not None:
                failed_job.status = "Failed"
                failed_job.error_message = err_text[:1000]
                failed_job.completed_at = datetime.utcnow()
                failed_job.updated_at = datetime.utcnow()
            await record_audit_log(
                self.db,
                action="rag_document_processing_failed",
                status="failed",
                channel=doc.upload_source,
                actor_email=doc.uploaded_by,
                actor_id=doc.uploaded_by_admin_id,
                phone_number=doc.whatsapp_phone,
                target_id=doc.id,
                detail=err_text[:500],
            )
            await self.db.commit()
            raise RuntimeError(err_text) from exc

    async def reprocess_document(
        self,
        doc_id: str,
        *,
        actor_email: str = "admin",
        actor_id: Optional[str] = None,
    ) -> tuple[RagDocument, str]:
        doc = await self.db.get(RagDocument, doc_id)
        if not doc:
            raise LookupError("Dokumen tidak ditemukan.")
        if not doc.stored_filename:
            raise DocumentValidationError(
                "corrupted_document",
                "Berkas asli dokumen tidak tersedia untuk diproses ulang.",
            )
        file_path = get_storage_dir() / doc.stored_filename
        if not file_path.exists():
            raise DocumentValidationError(
                "corrupted_document",
                "Berkas fisik dokumen tidak ditemukan di penyimpanan.",
            )
        content_bytes = file_path.read_bytes()
        job = RagJob(
            id=str(uuid.uuid4()),
            document_id=doc.id,
            status="Validating",
            attempts=1,
            started_at=datetime.utcnow(),
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        self.db.add(job)
        await self.db.commit()

        updated_doc, msg = await self._execute_processing_on_doc(
            doc=doc,
            job=job,
            content_bytes=content_bytes,
            mimetype=doc.mime_type,
        )
        await record_audit_log(
            self.db,
            action="rag_document_reprocess",
            status="success",
            channel="web",
            actor_email=actor_email,
            actor_id=actor_id,
            target_id=updated_doc.id,
            detail=f"Reprocessed {updated_doc.original_filename}: {updated_doc.stored_chunks} chunks",
        )
        await self.db.commit()
        return updated_doc, msg

    async def set_document_active(
        self,
        doc_id: str,
        is_active: bool,
        *,
        actor_email: str = "admin",
        actor_id: Optional[str] = None,
    ) -> RagDocument:
        doc = await self.db.get(RagDocument, doc_id)
        if not doc:
            raise LookupError("Dokumen tidak ditemukan.")
        if is_active and (doc.processing_status != "Completed" or doc.stored_chunks <= 0):
            raise ValueError("Hanya dokumen berstatus Completed dengan chunk tersimpan yang dapat diaktifkan.")
        doc.is_active = bool(is_active)
        doc.updated_at = datetime.utcnow()
        await record_audit_log(
            self.db,
            action="rag_document_toggle",
            status="success",
            channel="web",
            actor_email=actor_email,
            actor_id=actor_id,
            target_id=doc.id,
            detail=f"is_active={doc.is_active}",
        )
        await self.db.commit()
        await self.db.refresh(doc)
        return doc

    async def delete_document(
        self,
        doc_id: str,
        *,
        actor_email: str = "admin",
        actor_id: Optional[str] = None,
    ) -> bool:
        doc = await self.db.get(RagDocument, doc_id)
        if not doc:
            return False
        stored_name = doc.stored_filename
        orig_name = doc.original_filename
        await self.db.execute(delete(RagChunk).where(RagChunk.document_id == doc.id))
        await self.db.execute(delete(RagJob).where(RagJob.document_id == doc.id))
        await self.db.delete(doc)
        await record_audit_log(
            self.db,
            action="rag_document_delete",
            status="success",
            channel="web",
            actor_email=actor_email,
            actor_id=actor_id,
            target_id=doc_id,
            detail=f"Deleted {orig_name} and all chunks/embeddings",
        )
        await self.db.commit()
        _safe_unlink_stored_file(stored_name)
        return True

    async def list_documents(self, *, limit: int = 100) -> dict[str, Any]:
        docs = (
            await self.db.execute(
                select(RagDocument).order_by(desc(RagDocument.uploaded_at)).limit(limit)
            )
        ).scalars().all()
        total_chunks = sum(d.stored_chunks for d in docs if d.processing_status == "Completed")
        total_embeddings = sum(d.stored_embeddings for d in docs if d.processing_status == "Completed")
        active_docs = sum(1 for d in docs if d.is_active and d.processing_status == "Completed")
        failed_docs = sum(1 for d in docs if d.processing_status == "Failed")
        processing_docs = sum(1 for d in docs if d.processing_status in ("Pending", "Validating", "Processing"))
        return {
            "counts": {
                "total": len(docs),
                "active": active_docs,
                "completed": sum(1 for d in docs if d.processing_status == "Completed"),
                "processing": processing_docs,
                "failed": failed_docs,
                "stored_chunks": total_chunks,
                "stored_embeddings": total_embeddings,
            },
            "items": [serialize_document(d) for d in docs],
        }

    async def get_document_detail(self, doc_id: str) -> Optional[dict[str, Any]]:
        doc = await self.db.get(RagDocument, doc_id)
        if not doc:
            return None
        chunks = (
            await self.db.execute(
                select(RagChunk)
                .where(RagChunk.document_id == doc.id)
                .order_by(RagChunk.chunk_index.asc())
            )
        ).scalars().all()
        jobs = (
            await self.db.execute(
                select(RagJob)
                .where(RagJob.document_id == doc.id)
                .order_by(desc(RagJob.created_at))
                .limit(5)
            )
        ).scalars().all()
        return {
            "document": serialize_document(doc, include_text=True),
            "chunks": [serialize_chunk(c) for c in chunks],
            "jobs": [
                {
                    "id": j.id,
                    "status": j.status,
                    "attempts": j.attempts,
                    "max_attempts": j.max_attempts,
                    "error_message": j.error_message,
                    "created_at": j.created_at.isoformat() if j.created_at else None,
                    "started_at": j.started_at.isoformat() if j.started_at else None,
                    "completed_at": j.completed_at.isoformat() if j.completed_at else None,
                }
                for j in jobs
            ],
        }


class RagBackgroundWorker:
    """Non-blocking asyncio job queue for asynchronous RAG document processing (Web & WhatsApp)."""

    def __init__(self) -> None:
        self._queue: Optional[asyncio.Queue[str]] = None
        self._task: Optional[asyncio.Task] = None
        self._stopping = False

    def start(self) -> None:
        if self._task and not self._task.done():
            return
        self._stopping = False
        self._queue = asyncio.Queue()
        self._task = asyncio.create_task(self._loop(), name="lava-rag-worker")
        logger.info("[RAG_WORKER] Async document processing worker started.")

    async def stop(self) -> None:
        self._stopping = True
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        self._queue = None

    async def enqueue_job(self, job_id: str) -> None:
        if self._queue is None or (self._task and self._task.done()):
            self.start()
        assert self._queue is not None
        await self._queue.put(job_id)

    async def process_job_now(self, job_id: str, *, notify_whatsapp: bool = True) -> None:
        """Process a single RagJob with timeout and controlled retry (used by worker and tests)."""
        timeout_sec = max(15, int(settings.RAG_JOB_TIMEOUT_SECONDS))
        async with async_session() as db:
            job = await db.get(RagJob, job_id)
            if not job or job.status == "Completed":
                return
            doc = await db.get(RagDocument, job.document_id)
            if not doc:
                job.status = "Failed"
                job.error_message = "Dokumen tidak ditemukan."
                await db.commit()
                return

            file_path = get_storage_dir() / (doc.stored_filename or "")
            if not doc.stored_filename or not file_path.exists():
                doc.processing_status = "Failed"
                doc.validation_code = "corrupted_document"
                doc.error_detail = "Berkas antrean tidak ditemukan di penyimpanan."
                job.status = "Failed"
                job.error_message = doc.error_detail
                await db.commit()
                if notify_whatsapp and doc.upload_source == "whatsapp" and doc.whatsapp_phone:
                    await evolution_client.send_text(
                        doc.whatsapp_phone,
                        format_wa_failed_notification(doc.validation_code, doc.error_detail),
                    )
                return

            content_bytes = file_path.read_bytes()
            pipeline = RagPipelineService(db)
            max_attempts = max(1, int(job.max_attempts or 3))

            for attempt in range(job.attempts + 1, max_attempts + 1):
                job.attempts = attempt
                job.updated_at = datetime.utcnow()
                await db.commit()
                try:
                    done_doc, _ = await asyncio.wait_for(
                        pipeline._execute_processing_on_doc(
                            doc=doc,
                            job=job,
                            content_bytes=content_bytes,
                            mimetype=doc.mime_type,
                        ),
                        timeout=timeout_sec,
                    )
                    if notify_whatsapp and done_doc.upload_source == "whatsapp" and done_doc.whatsapp_phone:
                        await evolution_client.send_text(
                            done_doc.whatsapp_phone,
                            format_wa_completed_notification(done_doc),
                        )
                    return
                except DocumentValidationError as val_err:
                    # Validation errors are deterministic -> never retry
                    if notify_whatsapp and doc.upload_source == "whatsapp" and doc.whatsapp_phone:
                        await evolution_client.send_text(
                            doc.whatsapp_phone,
                            format_wa_failed_notification(val_err.code, val_err.message),
                        )
                    return
                except asyncio.TimeoutError:
                    logger.error("[RAG_WORKER] Job %s timed out on attempt %d/%d", job_id, attempt, max_attempts)
                    if attempt >= max_attempts:
                        doc = await db.get(RagDocument, doc.id)
                        job = await db.get(RagJob, job.id)
                        if doc:
                            doc.processing_status = "Failed"
                            doc.validation_code = "processing_error"
                            doc.error_detail = "Pemrosesan dokumen melewati batas waktu."
                            doc.is_active = False
                        if job:
                            job.status = "Failed"
                            job.error_message = "Pemrosesan dokumen melewati batas waktu."
                            job.completed_at = datetime.utcnow()
                        await db.commit()
                        if notify_whatsapp and doc and doc.upload_source == "whatsapp" and doc.whatsapp_phone:
                            await evolution_client.send_text(
                                doc.whatsapp_phone,
                                format_wa_failed_notification("processing_error", doc.error_detail),
                            )
                        return
                    await asyncio.sleep(min(2.0 * attempt, 5.0))
                except Exception as exc:
                    logger.warning("[RAG_WORKER] Job %s failed attempt %d/%d: %s", job_id, attempt, max_attempts, exc)
                    if attempt >= max_attempts:
                        doc = await db.get(RagDocument, doc.id)
                        if notify_whatsapp and doc and doc.upload_source == "whatsapp" and doc.whatsapp_phone:
                            await evolution_client.send_text(
                                doc.whatsapp_phone,
                                format_wa_failed_notification(doc.validation_code, doc.error_detail or str(exc)),
                            )
                        return
                    await asyncio.sleep(min(2.0 * attempt, 5.0))

    async def _loop(self) -> None:
        assert self._queue is not None
        while not self._stopping:
            try:
                job_id = await self._queue.get()
                try:
                    await self.process_job_now(job_id, notify_whatsapp=True)
                except Exception as exc:
                    logger.exception("[RAG_WORKER] Unhandled error in job %s: %s", job_id, exc)
                finally:
                    self._queue.task_done()
            except asyncio.CancelledError:
                break


rag_worker_runner = RagBackgroundWorker()
