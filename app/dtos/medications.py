from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any

from pydantic import BaseModel, Field

from app.models.medications import InputMethod, MatchStatus


class DrugBrief(BaseModel):
    drug_id: int
    item_seq: str
    item_name: str
    entp_name: str | None


class MedicationResponse(BaseModel):
    id: int
    document_id: int | None
    drug: DrugBrief | None
    raw_name: str
    match_status: MatchStatus
    match_score: float | None
    match_candidates: list[dict[str, Any]] | None
    prescription_text: str | None
    dose_per_time: float | None
    dose_per_time_max: float | None
    dose_unit: str | None
    times_per_day: int | None
    times_per_day_max: int | None
    route: str | None
    total_days: int | None
    condition_text: str | None
    start_date: date | None
    end_date: date | None
    is_active: bool
    input_method: InputMethod
    confirmed_at: datetime | None
    requires_user_confirmation: bool


class MedicationFields(BaseModel):
    raw_name: Annotated[str | None, Field(None, max_length=200)]
    dose_per_time: Annotated[Decimal | None, Field(None, gt=0, max_digits=6, decimal_places=2)]
    dose_per_time_max: Annotated[Decimal | None, Field(None, gt=0, max_digits=6, decimal_places=2)]
    dose_unit: Annotated[str | None, Field(None, max_length=20)]
    times_per_day: Annotated[int | None, Field(None, ge=1, le=12)]
    times_per_day_max: Annotated[int | None, Field(None, ge=1, le=12)]
    route: Annotated[str | None, Field(None, max_length=30)]
    total_days: Annotated[int | None, Field(None, ge=1, le=365)]
    condition_text: Annotated[str | None, Field(None, max_length=300)]
    start_date: date | None = None


class MedicationCreateRequest(MedicationFields):
    drug_id: int | None = None


class MedicationUpdateRequest(MedicationFields):
    drug_id: int | None = None
    confirm: bool = Field(False, description="true면 사용자 확인 완료 처리 (복약 목록에 활성화)")


class MedicationConfirmRequest(BaseModel):
    medication_ids: Annotated[list[int], Field(min_length=1)]
