from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.apis.v1.serializers import medication_response
from app.dependencies.security import get_request_user
from app.dtos.medications import (
    MedicationConfirmRequest,
    MedicationCreateRequest,
    MedicationResponse,
    MedicationUpdateRequest,
)
from app.models.users import User
from app.services.medications import MedicationService

medication_router = APIRouter(prefix="/medications", tags=["medications"])


@medication_router.get("", response_model=list[MedicationResponse])
async def list_medications(
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[MedicationService, Depends(MedicationService)],
    document_id: Annotated[int | None, Query()] = None,
    active_only: Annotated[bool, Query(description="true면 확인(저장)된 복용 중인 약만")] = False,
) -> list[MedicationResponse]:
    meds = await service.list_for_user(user, document_id=document_id, active_only=active_only)
    return [medication_response(m) for m in meds]


@medication_router.post("", response_model=MedicationResponse, status_code=status.HTTP_201_CREATED)
async def create_medication(
    body: MedicationCreateRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[MedicationService, Depends(MedicationService)],
) -> MedicationResponse:
    """검색(drug_id) 또는 직접 입력(raw_name)으로 복약 항목 추가. 바로 활성화됨."""
    med = await service.create_manual(user, body.model_dump(exclude_none=True))
    return medication_response(med)


@medication_router.post("/confirm", response_model=list[MedicationResponse])
async def confirm_medications(
    body: MedicationConfirmRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[MedicationService, Depends(MedicationService)],
) -> list[MedicationResponse]:
    """OCR 결과 여러 개를 한 번에 확인 처리 (확인 후에만 가이드·분석에 사용)."""
    meds = await service.confirm_many(user, body.medication_ids)
    for m in meds:
        await m.fetch_related("drug")
    return [medication_response(m) for m in meds]


@medication_router.get("/{medication_id}", response_model=MedicationResponse)
async def get_medication(
    medication_id: int,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[MedicationService, Depends(MedicationService)],
) -> MedicationResponse:
    return medication_response(await service.get(user, medication_id))


@medication_router.patch("/{medication_id}", response_model=MedicationResponse)
async def update_medication(
    medication_id: int,
    body: MedicationUpdateRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[MedicationService, Depends(MedicationService)],
) -> MedicationResponse:
    """OCR 결과 수정·약 선택(drug_id)·확인. 바뀐 값은 medication_corrections에 기록."""
    data = body.model_dump(exclude_unset=True)
    confirm = data.pop("confirm", False)
    med = await service.update(user, medication_id, data, confirm=confirm)
    return medication_response(med)


@medication_router.delete("/{medication_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_medication(
    medication_id: int,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[MedicationService, Depends(MedicationService)],
) -> None:
    await service.delete(user, medication_id)
