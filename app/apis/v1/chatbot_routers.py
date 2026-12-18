from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import ORJSONResponse as Response

from app.dependencies.security import get_request_user
from app.dtos.chatbot import (
    ChatMessageRequest,
    ChatMessageResponse,
    DrivingQuestionsResponse,
    DrugItem,
    DrugSearchResponse,
    FeedbackRequest,
    FeedbackResponse,
    HistoryResponse,
    Preset,
    PresetsResponse,
)
from app.models.users import User
from app.services.chatbot.driving_questions import driving_question_buttons
from app.services.chatbot.drug_lookup import find_candidates
from app.services.chatbot.pipeline import PRESETS
from app.services.chatbot.service import ChatbotError, ChatbotService
from app.services.chatbot.validate import DRIVING_SAFETY_NOTICE

# 대화·피드백은 회원 전용 (비회원 제외 결정). 추천 질문·약 검색은 로그인 없이 볼 수 있다.
chatbot_router = APIRouter(prefix="/chatbot", tags=["chatbot"])


def _error(e: ChatbotError) -> Response:
    return Response({"error_detail": e.message}, status_code=e.status_code)


@chatbot_router.get("/presets", response_model=PresetsResponse)
async def get_presets() -> Response:
    body = PresetsResponse(
        driving_safety_notice=DRIVING_SAFETY_NOTICE,
        presets=[Preset(**{k: v for k, v in p.items() if k != "intent"}) for p in PRESETS],
    )
    return Response(body.model_dump())


@chatbot_router.get("/drugs", response_model=DrugSearchResponse)
async def search_drugs(q: Annotated[str, Query(min_length=1, max_length=50)]) -> Response:
    items = [DrugItem(**c.model_dump()) for c in await find_candidates(q, limit=10)]
    return Response(DrugSearchResponse(items=items).model_dump())


@chatbot_router.get("/driving-questions", response_model=DrivingQuestionsResponse)
async def get_driving_questions(
    item_seqs: Annotated[list[Annotated[str, Query(max_length=20)]] | None, Query(max_length=20)] = None,
) -> Response:
    """'운전 관련 질문' 버튼. 1번(감기약)은 고른 약에 졸음 유발 항히스타민제가 있을 때만 준다."""
    questions = await driving_question_buttons(item_seqs or [])
    return Response(DrivingQuestionsResponse.model_validate({"questions": questions}).model_dump())


@chatbot_router.post("/messages", response_model=ChatMessageResponse)
async def post_message(
    req: ChatMessageRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[ChatbotService, Depends(ChatbotService)],
) -> Response:
    try:
        result = await service.send(user, req)
    except ChatbotError as e:
        return _error(e)
    return Response(result.model_dump(mode="json"))


@chatbot_router.get("/sessions/{chat_session_id}/messages", response_model=HistoryResponse)
async def get_history(
    chat_session_id: int,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[ChatbotService, Depends(ChatbotService)],
) -> Response:
    try:
        result = await service.history(user, chat_session_id)
    except ChatbotError as e:
        return _error(e)
    return Response(result.model_dump(mode="json"))


@chatbot_router.post(
    "/messages/{message_id}/feedback", response_model=FeedbackResponse, status_code=status.HTTP_201_CREATED
)
async def post_feedback(
    message_id: int,
    req: FeedbackRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[ChatbotService, Depends(ChatbotService)],
) -> Response:
    try:
        result = await service.feedback(user, message_id, req)
    except ChatbotError as e:
        return _error(e)
    return Response(result.model_dump(mode="json"), status_code=status.HTTP_201_CREATED)
