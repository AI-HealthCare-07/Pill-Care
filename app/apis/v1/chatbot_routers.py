from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, status
from fastapi.responses import ORJSONResponse as Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.dtos.chatbot import (
    ChatMessageRequest,
    ChatMessageResponse,
    DrugItem,
    DrugSearchResponse,
    FeedbackRequest,
    FeedbackResponse,
    HistoryResponse,
    Preset,
    PresetsResponse,
)
from app.repositories.user_repository import UserRepository
from app.services.chatbot.drug_lookup import find_candidates
from app.services.chatbot.pipeline import PRESETS
from app.services.chatbot.service import ChatbotError, ChatbotService, Owner
from app.services.chatbot.validate import DRIVING_SAFETY_NOTICE
from app.services.jwt import JwtService

chatbot_router = APIRouter(prefix="/chatbot", tags=["chatbot"])

_optional_bearer = HTTPBearer(auto_error=False)


async def get_owner(
    credential: Annotated[HTTPAuthorizationCredentials | None, Depends(_optional_bearer)],
    x_session_token: Annotated[str | None, Header(alias="X-Session-Token", max_length=64)] = None,
) -> Owner:
    """로그인(JWT) 사용자 또는 X-Session-Token. 둘 다 없으면 새 세션 토큰을 발급한다."""
    if credential is not None:
        verified = JwtService().verify_jwt(token=credential.credentials, token_type="access")
        user = await UserRepository().get_user(verified.payload["user_id"])
        if user is not None:
            return Owner(user_id=user.id, session_token=None)
    if x_session_token:
        return Owner(user_id=None, session_token=x_session_token)
    return Owner.anonymous_new()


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


@chatbot_router.post("/messages", response_model=ChatMessageResponse)
async def post_message(
    req: ChatMessageRequest,
    owner: Annotated[Owner, Depends(get_owner)],
    service: Annotated[ChatbotService, Depends(ChatbotService)],
) -> Response:
    try:
        result = await service.send(owner, req)
    except ChatbotError as e:
        return _error(e)
    return Response(result.model_dump(mode="json"))


@chatbot_router.get("/sessions/{chat_session_id}/messages", response_model=HistoryResponse)
async def get_history(
    chat_session_id: UUID,
    owner: Annotated[Owner, Depends(get_owner)],
    service: Annotated[ChatbotService, Depends(ChatbotService)],
) -> Response:
    try:
        result = await service.history(owner, chat_session_id)
    except ChatbotError as e:
        return _error(e)
    return Response(result.model_dump(mode="json"))


@chatbot_router.post(
    "/messages/{message_id}/feedback", response_model=FeedbackResponse, status_code=status.HTTP_201_CREATED
)
async def post_feedback(
    message_id: UUID,
    req: FeedbackRequest,
    owner: Annotated[Owner, Depends(get_owner)],
    service: Annotated[ChatbotService, Depends(ChatbotService)],
) -> Response:
    try:
        result = await service.feedback(owner, message_id, req)
    except ChatbotError as e:
        return _error(e)
    return Response(result.model_dump(mode="json"), status_code=status.HTTP_201_CREATED)
