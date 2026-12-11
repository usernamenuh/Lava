"""SQLAlchemy models for LAVA RAG Knowledge Base (documents, chunks with bboxes/embeddings, and async jobs)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
)

from db.session import Base


class RagDocument(Base):
    """Metadata and processing telemetry for an uploaded Knowledge Base document."""

    __tablename__ = "rag_documents"

    id = Column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()))
    title = Column(String(255), nullable=False)
    original_filename = Column(String(255), nullable=False)
    stored_filename = Column(String(255), nullable=True)
    file_type = Column(String(32), nullable=False, index=True)  # pdf | docx | txt | md
    mime_type = Column(String(120), nullable=False, default="application/octet-stream")
    file_size_bytes = Column(Integer, nullable=False, default=0)
    content_hash = Column(String(64), nullable=False, index=True)

    # Provenance & cross-platform tracking (web vs whatsapp)
    upload_source = Column(String(24), nullable=False, default="web", index=True)  # web | whatsapp
    uploaded_by = Column(String(180), nullable=False, default="admin")
    uploaded_by_admin_id = Column(String(64), nullable=True, index=True)
    whatsapp_phone = Column(String(64), nullable=True)
    whatsapp_message_id = Column(String(128), nullable=True, index=True)

    # Processing lifecycle: Pending | Validating | Processing | Completed | Failed
    processing_status = Column(String(24), nullable=False, default="Pending", index=True)
    validation_code = Column(String(64), nullable=True)
    error_detail = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=False, index=True)

    # Extraction & storage statistics (real verified counts from DB)
    total_pages = Column(Integer, nullable=False, default=0)
    pages_with_text = Column(Integer, nullable=False, default=0)
    total_images = Column(Integer, nullable=False, default=0)
    total_words = Column(Integer, nullable=False, default=0)
    total_characters = Column(Integer, nullable=False, default=0)
    total_chunks = Column(Integer, nullable=False, default=0)
    stored_chunks = Column(Integer, nullable=False, default=0)
    stored_embeddings = Column(Integer, nullable=False, default=0)
    embedding_model = Column(String(120), nullable=True)

    # Page metadata & preview snippets
    page_dimensions_json = Column(JSON, nullable=True)
    extracted_text_preview = Column(Text, nullable=True)

    uploaded_at = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)
    processing_started_at = Column(DateTime, nullable=True)
    processing_completed_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class RagChunk(Base):
    """Indexed text chunk with exact normalized bounding boxes and dense vector embedding."""

    __tablename__ = "rag_chunks"

    id = Column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()))
    document_id = Column(
        String(64),
        ForeignKey("rag_documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    chunk_index = Column(Integer, nullable=False)
    page_number = Column(Integer, nullable=False, default=1, index=True)
    char_start = Column(Integer, nullable=False, default=0)
    char_end = Column(Integer, nullable=False, default=0)
    char_count = Column(Integer, nullable=False, default=0)
    word_count = Column(Integer, nullable=False, default=0)

    content = Column(Text, nullable=False)
    cleaned_content = Column(Text, nullable=False)

    # Normalized bounding boxes: [{"page": 1, "x0": 0.1, "y0": 0.2, "x1": 0.9, "y1": 0.26}, ...]
    bboxes_json = Column(JSON, nullable=False, default=list)

    # Dense semantic embedding vector stored transactionally alongside the chunk
    embedding_json = Column(JSON, nullable=False, default=list)
    embedding_dim = Column(Integer, nullable=False, default=0)
    embedding_model = Column(String(120), nullable=True)
    storage_status = Column(String(24), nullable=False, default="stored")

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class RagJob(Base):
    """Persistent async processing job record with idempotency and retry tracking."""

    __tablename__ = "rag_jobs"

    id = Column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()))
    document_id = Column(
        String(64),
        ForeignKey("rag_documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    idempotency_key = Column(String(160), nullable=True, unique=True, index=True)
    status = Column(String(24), nullable=False, default="Pending", index=True)
    attempts = Column(Integer, nullable=False, default=0)
    max_attempts = Column(Integer, nullable=False, default=3)
    error_message = Column(Text, nullable=True)

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
