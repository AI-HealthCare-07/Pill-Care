from typing import Annotated, Any

from fastapi import APIRouter, Depends, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from app.dependencies.security import get_request_user
from app.models.guides import ConsultQuestionnaire
from app.models.users import User
from app.services.consultations import ConsultationService, render_card_html

consultation_router = APIRouter(prefix="/consultations", tags=["consultations"])


class ConsultationRequest(BaseModel):
    discomfort_text: Annotated[str | None, Field(None, max_length=300, description="불편한 점")]
    other_medications_text: Annotated[str | None, Field(None, max_length=300, description="함께 먹는 약·건강기능식품")]


def q_dict(q: ConsultQuestionnaire) -> dict[str, Any]:
    return {
        "questionnaire_id": q.id,
        "status": q.status,
        "questions": q.questions,
        "card_content": q.card_content,
        "safety_passed": q.safety_passed,
        "latency_ms": q.latency_ms,
        "created_at": q.created_at,
    }


@consultation_router.post("", status_code=status.HTTP_201_CREATED)
async def create_questionnaire(
    body: ConsultationRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[ConsultationService, Depends(ConsultationService)],
) -> dict[str, Any]:
    """생활정보·복약 목록을 바탕으로 의료진 상담 질문지·카드 생성."""
    return q_dict(await service.create(user, body.discomfort_text, body.other_medications_text))


@consultation_router.get("/{questionnaire_id}")
async def get_questionnaire(
    questionnaire_id: int,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[ConsultationService, Depends(ConsultationService)],
) -> dict[str, Any]:
    return q_dict(await service.get(user, questionnaire_id))


@consultation_router.get("/{questionnaire_id}/export", response_class=HTMLResponse)
async def export_questionnaire(
    questionnaire_id: int,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[ConsultationService, Depends(ConsultationService)],
) -> HTMLResponse:
    """인쇄용 HTML. 브라우저에서 '인쇄 → PDF로 저장'으로 PDF 생성 (서버 PDF·PNG 변환은 미구현)."""
    q = await service.get(user, questionnaire_id)
    return HTMLResponse(render_card_html(q.card_content or {}))
