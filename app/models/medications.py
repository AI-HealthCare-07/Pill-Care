from enum import StrEnum

from tortoise import fields, models

from app.models.documents import Document
from app.models.drugs import Drug
from app.models.users import User


class MatchStatus(StrEnum):
    AUTO_MATCHED = "AUTO_MATCHED"  # 유사도 높음, 자동 연결
    NEEDS_CONFIRM = "NEEDS_CONFIRM"  # 후보 있음, 사용자 확인 필요 (FR-042, SAF-004)
    CONFIRMED = "CONFIRMED"  # 사용자가 확인
    UNMATCHED = "UNMATCHED"  # 후보 없음 (FR-013)


class InputMethod(StrEnum):
    OCR = "OCR"
    SEARCH = "SEARCH"  # OCR 실패 시 검색해서 추가
    MANUAL = "MANUAL"


class Medication(models.Model):
    """사용자 개인의 복약 항목 (처방 용량·기간). 약 공통 정보는 drugs."""

    id = fields.BigIntField(primary_key=True)
    user: fields.ForeignKeyRelation[User] = fields.ForeignKeyField(
        "models.User", related_name="medications", on_delete=fields.CASCADE, db_index=True
    )
    document: fields.ForeignKeyNullableRelation[Document] = fields.ForeignKeyField(
        "models.Document", related_name="medications", on_delete=fields.SET_NULL, null=True, db_index=True
    )
    drug: fields.ForeignKeyNullableRelation[Drug] = fields.ForeignKeyField(
        "models.Drug", related_name="medications", on_delete=fields.SET_NULL, null=True, db_index=True
    )
    raw_name = fields.CharField(max_length=200)
    match_status = fields.CharEnumField(enum_type=MatchStatus, max_length=20)
    match_score = fields.DecimalField(max_digits=4, decimal_places=3, null=True)
    match_candidates: fields.JSONField[list[dict[str, object]]] = fields.JSONField(null=True)
    confirmed_at = fields.DatetimeField(null=True)
    prescription_text = fields.CharField(max_length=300, null=True)
    dose_per_time = fields.DecimalField(max_digits=6, decimal_places=2, null=True)
    dose_per_time_max = fields.DecimalField(max_digits=6, decimal_places=2, null=True)
    dose_unit = fields.CharField(max_length=20, null=True)
    times_per_day = fields.SmallIntField(null=True)
    times_per_day_max = fields.SmallIntField(null=True)
    route = fields.CharField(max_length=30, null=True)
    total_days = fields.SmallIntField(null=True)
    condition_text = fields.CharField(max_length=300, null=True)
    start_date = fields.DateField(null=True)
    end_date = fields.DateField(null=True)
    is_active = fields.BooleanField(default=False)
    input_method = fields.CharEnumField(enum_type=InputMethod, max_length=10)
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    corrections: fields.ReverseRelation["MedicationCorrection"]

    class Meta:
        table = "medications"


class MedicationCorrection(models.Model):
    """사용자가 OCR 결과를 고친 기록 (OCR·매칭 개선 근거)."""

    id = fields.BigIntField(primary_key=True)
    medication: fields.ForeignKeyRelation[Medication] = fields.ForeignKeyField(
        "models.Medication", related_name="corrections", on_delete=fields.CASCADE, db_index=True
    )
    field = fields.CharField(max_length=30)
    before_value = fields.CharField(max_length=300, null=True)
    after_value = fields.CharField(max_length=300, null=True)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "medication_corrections"
