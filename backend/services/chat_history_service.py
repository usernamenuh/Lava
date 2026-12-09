"""Multi-turn conversation history persistence & analytics service for LAVA."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.chat_history import ChatHistory


class ChatHistoryService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_message(
        self,
        *,
        session_id: str,
        phone_number: Optional[str],
        role: str,
        message: str,
        input_type: str = "text",
        detected_language: str = "id",
        intent: Optional[str] = None,
        api_call: Optional[str] = None,
        geo_location: Optional[list[float]] = None,
        response: Optional[Any] = None,
    ) -> ChatHistory:
        chat = ChatHistory(
            chat_id=str(uuid.uuid4()),
            session_id=session_id,
            phone_number=phone_number,
            role=role,
            input_type=input_type,
            detected_language=detected_language or "id",
            intent=intent,
            message=message,
            api_call=api_call,
            geo_location=list(geo_location) if geo_location else None,
            response=response,
            created_at=datetime.utcnow(),
        )
        self.db.add(chat)
        await self.db.commit()
        return chat

    async def get_recent_messages(self, session_id: str, limit: int = 12) -> list[ChatHistory]:
        stmt = (
            select(ChatHistory)
            .where(ChatHistory.session_id == session_id)
            .order_by(desc(ChatHistory.created_at))
            .limit(limit)
        )
        result = await self.db.execute(stmt)
        return list(reversed(result.scalars().all()))

    @staticmethod
    def build_history_context(messages: list[ChatHistory]) -> str:
        lines = []
        for msg in messages:
            role = "user" if msg.role == "user" else "assistant"
            lines.append(f"{role}: {(msg.message or '')[:450]}")
        return "\n".join(lines)

    async def get_recent_conversations_for_admin(self, limit: int = 50) -> list[ChatHistory]:
        stmt = select(ChatHistory).order_by(desc(ChatHistory.created_at)).limit(limit)
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_usage_breakdown(self) -> dict[str, Any]:
        total_msgs = (await self.db.execute(select(func.count(ChatHistory.chat_id)))).scalar() or 0
        user_msgs = (
            await self.db.execute(select(func.count(ChatHistory.chat_id)).where(ChatHistory.role == "user"))
        ).scalar() or 0

        input_rows = (
            await self.db.execute(
                select(ChatHistory.input_type, func.count(ChatHistory.chat_id))
                .where(ChatHistory.role == "user")
                .group_by(ChatHistory.input_type)
            )
        ).all()
        lang_rows = (
            await self.db.execute(
                select(ChatHistory.detected_language, func.count(ChatHistory.chat_id))
                .where(ChatHistory.role == "user")
                .group_by(ChatHistory.detected_language)
            )
        ).all()
        intent_rows = (
            await self.db.execute(
                select(ChatHistory.intent, func.count(ChatHistory.chat_id))
                .where(ChatHistory.role == "assistant", ChatHistory.intent.isnot(None))
                .group_by(ChatHistory.intent)
            )
        ).all()

        return {
            "total_messages": total_msgs,
            "total_user_messages": user_msgs,
            "by_input_type": {k or "text": v for k, v in input_rows},
            "by_language": {k or "id": v for k, v in lang_rows},
            "by_intent": {k: v for k, v in intent_rows},
        }
