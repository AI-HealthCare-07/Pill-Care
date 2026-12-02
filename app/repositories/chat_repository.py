from typing import Any
from uuid import UUID

from app.models.chat import ChatMessage, ChatSession, MessageFeedback, MessageSource


class ChatRepository:
    async def get_session(self, session_id: UUID) -> ChatSession | None:
        return await ChatSession.get_or_none(id=session_id)

    async def create_session(self, user_id: int | None, session_token: str | None) -> ChatSession:
        return await ChatSession.create(user_id=user_id, session_token=session_token, state={})

    async def recent_messages(self, session: ChatSession, limit: int = 12) -> list[ChatMessage]:
        rows = await ChatMessage.filter(session=session).order_by("-created_at").limit(limit)
        return list(reversed(rows))

    async def all_messages(self, session: ChatSession) -> list[ChatMessage]:
        return await ChatMessage.filter(session=session).order_by("created_at").prefetch_related("sources")

    async def create_message(self, session: ChatSession, **fields: Any) -> ChatMessage:
        return await ChatMessage.create(session=session, **fields)

    async def add_sources(self, message: ChatMessage, sources: list[dict[str, Any]]) -> None:
        if sources:
            await MessageSource.bulk_create([MessageSource(message=message, **s) for s in sources])

    async def get_message(self, message_id: UUID) -> ChatMessage | None:
        return await ChatMessage.get_or_none(id=message_id).prefetch_related("session")

    async def feedback_exists(self, message: ChatMessage) -> bool:
        return await MessageFeedback.filter(message=message).exists()

    async def create_feedback(self, message: ChatMessage, **fields: Any) -> MessageFeedback:
        return await MessageFeedback.create(message=message, **fields)
