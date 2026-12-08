from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.dependencies.security import get_request_user
from app.models.chat import ChatInputType, ChatMessage, ChatPresetQuestion, ChatSession
from app.models.guides import FeedbackReason, RatingType
from app.models.users import User
from app.services.chat_service import DISCLAIMER, DRIVING_SAFETY_NOTICE, ChatService

chat_router = APIRouter(prefix="/chat", tags=["chat"])


class SessionCreateRequest(BaseModel):
    document_id: int | None = Field(None, description="특정 처방전 기준으로 대화할 때")
    guide_id: int | None = None


class MessageCreateRequest(BaseModel):
    content: Annotated[str | None, Field(None, min_length=1, max_length=500)]
    preset_question_id: int | None = Field(None, description="버튼식 질문을 누른 경우 (content 대신)")


class FeedbackRequest(BaseModel):
    rating: RatingType
    reason: FeedbackReason | None = None
    comment: Annotated[str | None, Field(None, max_length=500)]


class VoiceCommandRequest(BaseModel):
    recognized_text: Annotated[str, Field(min_length=1, max_length=100, description="STT 결과 (예: '3번')")]


def session_dict(s: ChatSession) -> dict[str, Any]:
    return {
        "chat_session_id": s.id,
        "document_id": s.document_id,  # type: ignore[attr-defined]
        "title": s.title,
        "summary": s.summary,
        "created_at": s.created_at,
        "updated_at": s.updated_at,
    }


def message_dict(m: ChatMessage) -> dict[str, Any]:
    return {
        "message_id": m.id,
        "role": m.role,
        "input_type": m.input_type,
        "content": m.content,
        "sources": m.sources or [],
        "safety_flag": m.safety_flag,
        "latency_ms": m.latency_ms,
        "created_at": m.created_at,
    }


def preset_dict(p: ChatPresetQuestion) -> dict[str, Any]:
    return {"preset_question_id": p.id, "order_no": p.order_no, "question_text": p.question_text}


@chat_router.get("/presets")
async def list_presets(
    _: Annotated[User, Depends(get_request_user)], service: Annotated[ChatService, Depends(ChatService)]
) -> list[dict[str, Any]]:
    """버튼식 추천 질문 목록 (음성 '3번' 명령의 번호 기준)."""
    return [preset_dict(p) for p in await service.presets()]


@chat_router.post("/sessions", status_code=status.HTTP_201_CREATED)
async def create_session(
    body: SessionCreateRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[ChatService, Depends(ChatService)],
) -> dict[str, Any]:
    return session_dict(await service.create_session(user, body.document_id, body.guide_id))


@chat_router.get("/sessions")
async def list_sessions(
    user: Annotated[User, Depends(get_request_user)], service: Annotated[ChatService, Depends(ChatService)]
) -> list[dict[str, Any]]:
    return [session_dict(s) for s in await service.list_sessions(user)]


@chat_router.get("/sessions/{session_id}/messages")
async def list_messages(
    session_id: int,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[ChatService, Depends(ChatService)],
) -> dict[str, Any]:
    session = await service.get_session(user, session_id)
    return {**session_dict(session), "messages": [message_dict(m) for m in await service.messages(session)]}


@chat_router.post("/sessions/{session_id}/messages", status_code=status.HTTP_201_CREATED)
async def send_message(
    session_id: int,
    body: MessageCreateRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[ChatService, Depends(ChatService)],
) -> dict[str, Any]:
    """질문 → 공식 근거 기반 답변. 응답에 출처·안전 플래그·참고 안내 문구 포함."""
    session = await service.get_session(user, session_id)
    if body.preset_question_id:
        preset = await service.preset_by_id(body.preset_question_id)
        user_msg, answer = await service.ask(user, session, preset.question_text, ChatInputType.BUTTON, preset)
    elif body.content:
        user_msg, answer = await service.ask(user, session, body.content)
    else:
        raise HTTPException(status_code=422, detail="content 또는 preset_question_id가 필요합니다.")
    return {
        "question": message_dict(user_msg),
        "answer": message_dict(answer),
        "disclaimer": DISCLAIMER,
        "driving_safety_notice": DRIVING_SAFETY_NOTICE,
    }


@chat_router.post("/sessions/{session_id}/voice-commands")
async def voice_command(
    session_id: int,
    body: VoiceCommandRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[ChatService, Depends(ChatService)],
) -> dict[str, Any]:
    """음성 인식 결과('3번', '삼 번')를 버튼식 질문으로 연결 (STT는 클라이언트에서 처리)."""
    session = await service.get_session(user, session_id)
    result, answer, number = await service.voice_command(user, session, body.recognized_text)
    return {
        "result": result,
        "parsed_number": number,
        "answer": message_dict(answer) if answer else None,
        "guide_text": None if answer else "번호를 다시 말씀해 주세요. 예: '1번'",
        "driving_safety_notice": DRIVING_SAFETY_NOTICE,
    }


@chat_router.post("/messages/{message_id}/feedback", status_code=status.HTTP_201_CREATED)
async def message_feedback(
    message_id: int,
    body: FeedbackRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[ChatService, Depends(ChatService)],
) -> dict[str, Any]:
    fb = await service.add_feedback(user, message_id, body.rating, body.reason, body.comment)
    return {"feedback_id": fb.id, "detail": "피드백이 저장되었습니다."}
