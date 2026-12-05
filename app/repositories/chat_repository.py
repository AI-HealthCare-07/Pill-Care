from typing import Any

from app.models.chat import ChatMessage, ChatSession, MessageFeedback, MessageSource
from app.models.drugs import Drug


class ChatRepository:
    async def get_session(self, session_id: int) -> ChatSession | None:
        return await ChatSession.get_or_none(id=session_id)

    async def create_session(self, user_id: int) -> ChatSession:
        return await ChatSession.create(user_id=user_id, state={})

    async def recent_messages(self, session: ChatSession, limit: int = 12) -> list[ChatMessage]:
        rows = await ChatMessage.filter(session=session).order_by("-created_at", "-id").limit(limit)
        return list(reversed(rows))

    async def all_messages(self, session: ChatSession) -> list[ChatMessage]:
        return (
            await ChatMessage.filter(session=session)
            .order_by("created_at", "id")
            .prefetch_related("source_links__drug")
        )

    async def create_message(self, session: ChatSession, **fields: Any) -> ChatMessage:
        return await ChatMessage.create(session=session, **fields)

    async def add_sources(self, message: ChatMessage, sources: list[dict[str, Any]]) -> None:
        """sources: item_seq, text_id, dosage_id, excerpt. item_seq는 drugs.id로 바꿔 저장한다."""
        if not sources:
            return
        seqs = {s["item_seq"] for s in sources}
        drug_ids = dict(await Drug.filter(item_seq__in=seqs).values_list("item_seq", "id"))
        await MessageSource.bulk_create(
            [
                MessageSource(
                    message=message,
                    source_type=s["source_type"],
                    drug_id=drug_ids.get(s["item_seq"]),
                    text_id=s.get("text_id"),
                    dosage_id=s.get("dosage_id"),
                    excerpt=s["excerpt"],
                )
                for s in sources
            ]
        )

    async def get_message(self, message_id: int) -> ChatMessage | None:
        return await ChatMessage.get_or_none(id=message_id).prefetch_related("session")

    async def feedback_exists(self, message: ChatMessage, user_id: int) -> bool:
        return await MessageFeedback.filter(message=message, user_id=user_id).exists()

    async def create_feedback(self, message: ChatMessage, user_id: int, **fields: Any) -> MessageFeedback:
        return await MessageFeedback.create(message=message, user_id=user_id, **fields)
