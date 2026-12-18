"""진료 질문지 카드 저장 API (프론트 2차 #/questions, 형식: frontend_v5/API_QUESTION_CARDS.md).

로그인(JWT)·비로그인(X-Session-Token) 모두 get_request_user로 사용자를 찾고, 본인 카드만 조회·수정·삭제한다.
약·알러지·증상은 건강정보라 로그에 남기지 않는다.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field

from app.dependencies.security import get_request_user
from app.models.guides import QuestionCard
from app.models.users import User

question_card_router = APIRouter(prefix="/question-cards", tags=["question-cards"])

Item = Annotated[str, Field(min_length=1, max_length=60)]
# 생활 습관 한 줄 (예: "직업·운전 형태: 야간 택시 운전기사", "운전: 매일, 하루 평균 3.5시간")
LifeLine = Annotated[str, Field(min_length=1, max_length=120)]
NOT_FOUND = "질문지를 찾을 수 없습니다."


class QuestionCardRequest(BaseModel):
    medications: list[Item] = Field(default_factory=list, max_length=50)
    allergies: list[Item] = Field(default_factory=list, max_length=50)
    symptoms: list[Item] = Field(default_factory=list, max_length=50)
    lifestyle: list[LifeLine] = Field(default_factory=list, max_length=10)


def card_dict(card: QuestionCard) -> dict[str, Any]:
    return {
        "card_id": f"qc_{card.id}",
        "medications": card.medications,
        "allergies": card.allergies,
        "symptoms": card.symptoms,
        "lifestyle": card.lifestyle,
        "created_at": card.created_at,
        "updated_at": card.updated_at,
    }


def _clean(values: list[str]) -> list[str]:
    return list(dict.fromkeys(" ".join(v.split()) for v in values if v.strip()))


async def _owned(user: User, card_id: str) -> QuestionCard:
    raw = card_id.removeprefix("qc_")
    # '²' 같은 유니코드 숫자나 BIGINT를 넘는 숫자는 500 대신 404
    valid = raw.isascii() and raw.isdigit() and len(raw) <= 18
    card = await QuestionCard.get_or_none(id=int(raw), user_id=user.id) if valid else None
    if card is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    return card


@question_card_router.get("")
async def list_cards(
    user: Annotated[User, Depends(get_request_user)],
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=50)] = 20,
) -> dict[str, Any]:
    query = QuestionCard.filter(user_id=user.id)
    cards = await query.order_by("-updated_at", "-id").offset((page - 1) * size).limit(size)
    return {"items": [card_dict(c) for c in cards], "total": await query.count()}


@question_card_router.post("", status_code=status.HTTP_201_CREATED)
async def create_card(body: QuestionCardRequest, user: Annotated[User, Depends(get_request_user)]) -> dict[str, Any]:
    card = await QuestionCard.create(
        user=user,
        medications=_clean(body.medications),
        allergies=_clean(body.allergies),
        symptoms=_clean(body.symptoms),
        lifestyle=_clean(body.lifestyle),
    )
    return card_dict(card)


@question_card_router.put("/{card_id}")
async def update_card(
    card_id: str, body: QuestionCardRequest, user: Annotated[User, Depends(get_request_user)]
) -> dict[str, Any]:
    card = await _owned(user, card_id)
    card.medications = _clean(body.medications)
    card.allergies = _clean(body.allergies)
    card.symptoms = _clean(body.symptoms)
    card.lifestyle = _clean(body.lifestyle)
    await card.save()
    return card_dict(card)


@question_card_router.delete("/{card_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_card(card_id: str, user: Annotated[User, Depends(get_request_user)]) -> Response:
    await (await _owned(user, card_id)).delete()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@question_card_router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def delete_all_cards(user: Annotated[User, Depends(get_request_user)]) -> Response:
    await QuestionCard.filter(user_id=user.id).delete()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
