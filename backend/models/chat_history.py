"""Multi-turn conversation history model for LAVA WhatsApp sessions."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Column, DateTime, JSON, String, Text

from db.session import Base


class ChatHistory(Base):
    __tablename__ = "chat_histories"

    chat_id = Column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()))
    session_id = Column(String(180), index=True, nullable=False)
    phone_number = Column(String(64), index=True, nullable=True)
    role = Column(String(20), nullable=False)  # 'user' or 'assistant'
    input_type = Column(String(24), nullable=False, default="text")  # 'text', 'voice', 'location', 'alert'
    detected_language = Column(String(24), nullable=False, default="id")
    intent = Column(String(64), nullable=True)
    message = Column(Text, nullable=False)
    api_call = Column(Text, nullable=True)
    geo_location = Column(JSON, nullable=True)
    response = Column(JSON, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)
