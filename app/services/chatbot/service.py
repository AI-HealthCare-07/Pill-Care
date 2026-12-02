"""챗봇 API 서비스: 세션 소유 확인, 파이프라인 실행, 대화·근거 저장."""

import secrets
import time
from dataclasses import dataclass
from uuid import UUID

from app.dtos.chatbot import (
    ChatMessageRequest,
    ChatMessageResponse,
    Citation,
    DrugItem,
    Extracted,
    FeedbackRequest,
    FeedbackResponse,
    HistoryMessage,
    HistoryResponse,
    NumberedDrug,
)
from app.models.chat import ChatMessage, ChatSession, Role
from app.repositories.chat_repository import ChatRepository
from app.repositories.drug_repository import drug_summaries
from app.services.chatbot.pipeline import answer_turn
from app.services.chatbot.types import ChatState
from app.services.chatbot.validate import DRIVING_SAFETY_NOTICE, SOURCE_NAME

SESSION_NOT_FOUND = "해당 챗봇 대화 세션을 찾을 수 없습니다."
MESSAGE_NOT_FOUND = "피드백을 남길 챗봇 메시지를 찾을 수 없습니다."
FEEDBACK_EXISTS = "이미 피드백을 남긴 메시지입니다."


class ChatbotError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


@dataclass
class Owner:
    """요청자: 로그인 사용자(user_id) 또는 비로그인 세션 토큰."""

    user_id: int | None
    session_token: str | None

    @classmethod
    def anonymous_new(cls) -> "Owner":
        return cls(user_id=None, session_token=secrets.token_urlsafe(24))

    def owns(self, session: ChatSession) -> bool:
        if self.user_id is not None:
            return session.user_id == self.user_id  # type: ignore[attr-defined]
        return self.session_token is not None and session.session_token == self.session_token


class ChatbotService:
    def __init__(self) -> None:
        self.repo = ChatRepository()

    async def _owned_session(self, owner: Owner, session_id: UUID) -> ChatSession:
        session = await self.repo.get_session(session_id)
        if session is None or not owner.owns(session):
            raise ChatbotError(404, SESSION_NOT_FOUND)
        return session

    async def send(self, owner: Owner, req: ChatMessageRequest) -> ChatMessageResponse:
        started = time.perf_counter()
        if req.chat_session_id:
            session = await self._owned_session(owner, req.chat_session_id)
        else:
            session = await self.repo.create_session(owner.user_id, owner.session_token)
            if req.guide_id:
                session.guide_id = req.guide_id

        recent = await self.repo.recent_messages(session)
        history = [{"role": m.role.value.lower(), "content": m.content} for m in recent]
        result = await answer_turn(
            ChatState.model_validate(session.state or {}),
            history,
            req.question,
            preset_id=req.preset_id,
            selected_item_seqs=req.item_seqs,
        )
        latency_ms = int((time.perf_counter() - started) * 1000)

        await self.repo.create_message(session, role=Role.USER, input_type=req.input_mode, content=req.question)
        message = await self.repo.create_message(
            session,
            role=Role.ASSISTANT,
            content=result.answer,
            safety_flag=result.safety_flag,
            is_within_scope=result.is_within_scope,
            extracted={
                "extraction": result.extracted.model_dump(),
                "summary": result.summary,
                "points": result.points,
            },
            engine=result.engine[:50],
            latency_ms=latency_ms,
        )
        await self.repo.add_sources(
            message,
            [
                {
                    "item_seq": e.item_seq,
                    "text_id": e.text_id,
                    "dosage_id": e.dosage_id,
                    "section": e.section,
                    "item_name": e.item_name[:500],
                    "source_name": SOURCE_NAME,
                    "excerpt": e.text,
                }
                for e in result.evidence
            ],
        )
        session.state = result.state.model_dump()
        if not session.title:
            session.title = req.question[:30]
        await session.save()

        ex = result.extracted
        return ChatMessageResponse(
            chat_session_id=session.id,
            session_token=owner.session_token,
            message_id=message.id,
            answer=result.answer,
            summary=result.summary,
            points=result.points,
            selected_drugs=[DrugItem(**d.model_dump()) for d in result.selected_drugs],
            is_within_scope=result.is_within_scope,
            safety_flag=result.safety_flag,
            citations=[
                Citation(item_name=e.item_name, source_name=SOURCE_NAME, excerpt=e.text) for e in result.evidence
            ],
            suggested_followups=result.suggested_followups,
            medical_consult_recommended=result.medical_consult_recommended,
            driving_safety_notice=DRIVING_SAFETY_NOTICE,
            latency_ms=latency_ms,
            extracted=Extracted(
                symptoms=ex.symptoms,
                driving_planned=ex.driving_planned,
                driving_time=ex.driving_time,
                drug_names=ex.drug_mentions,
                intent=ex.intent,
            ),
            drug_candidates=[NumberedDrug(number=i, **c.model_dump()) for i, c in enumerate(result.drug_candidates, 1)],
        )

    async def history(self, owner: Owner, session_id: UUID) -> HistoryResponse:
        session = await self._owned_session(owner, session_id)
        messages = await self.repo.all_messages(session)
        state = ChatState.model_validate(session.state or {})
        return HistoryResponse(
            chat_session_id=session.id,
            guide_id=session.guide_id,
            title=session.title,
            summary=session.summary,
            selected_drugs=[DrugItem(**d) for d in await drug_summaries(state.item_seqs)],
            messages=[self._history_message(m) for m in messages],
        )

    @staticmethod
    def _history_message(m: ChatMessage) -> HistoryMessage:
        extra = m.extracted or {}
        return HistoryMessage(
            message_id=m.id,
            role=m.role,
            input_type=m.input_type,
            content=m.content,
            summary=extra.get("summary"),
            points=extra.get("points") or [],
            safety_flag=m.safety_flag,
            citations=[
                Citation(item_name=s.item_name, source_name=s.source_name, excerpt=s.excerpt) for s in m.sources
            ],
            created_at=m.created_at,
        )

    async def feedback(self, owner: Owner, message_id: UUID, req: FeedbackRequest) -> FeedbackResponse:
        message = await self.repo.get_message(message_id)
        if message is None or not owner.owns(message.session):
            raise ChatbotError(404, MESSAGE_NOT_FOUND)
        if await self.repo.feedback_exists(message):
            raise ChatbotError(409, FEEDBACK_EXISTS)
        fb = await self.repo.create_feedback(message, rating=req.rating, reason=req.reason, comment=req.comment)
        return FeedbackResponse(
            feedback_id=fb.id, message_id=message.id, rating=fb.rating, reason=fb.reason, created_at=fb.created_at
        )
