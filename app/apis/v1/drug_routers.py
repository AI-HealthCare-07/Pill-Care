from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query

from app.dependencies.security import get_request_user
from app.models.users import User
from app.services.drugs import DrugService, drug_brief

drug_router = APIRouter(prefix="/drugs", tags=["drugs"])


@drug_router.get("/search")
async def search_drugs(
    _: Annotated[User, Depends(get_request_user)],
    service: Annotated[DrugService, Depends(DrugService)],
    keyword: Annotated[str, Query(min_length=2, max_length=50, description="약 이름·성분명 (2자 이상)")],
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=50)] = 10,
) -> dict[str, Any]:
    """의약품명·성분명 검색 (OCR 실패 시 직접 추가용, FR-008)."""
    total, drugs = await service.search(keyword, page, size)
    return {"total_count": total, "page": page, "size": size, "items": [drug_brief(d) for d in drugs]}


@drug_router.get("/{item_seq}")
async def get_drug(
    item_seq: str,
    _: Annotated[User, Depends(get_request_user)],
    service: Annotated[DrugService, Depends(DrugService)],
) -> dict[str, Any]:
    """의약품 기본정보 + 공식 원문(섹션별) + 운전 주의 분석 + 출처."""
    return await service.detail(await service.get_by_item_seq(item_seq))


@drug_router.get("/{item_seq}/similar")
async def similar_drugs(
    item_seq: str,
    _: Annotated[User, Depends(get_request_user)],
    service: Annotated[DrugService, Depends(DrugService)],
) -> dict[str, Any]:
    """의료진 상담용 비교: 같은 성분·같은 약효군 의약품 목록. 대체 복용 권고가 아님."""
    drug = await service.get_by_item_seq(item_seq)
    items = await service.similar(drug)
    return {
        "base": drug_brief(drug),
        "items": [drug_brief(d) for d in items],
        "notice": "같은 성분·약효군 목록은 의료진 상담 참고용이며, 약을 바꿔 복용하라는 안내가 아닙니다.",
    }
