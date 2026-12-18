"""가이드·근거·피드백·상담 질문지 테이블과 공용 enum.

[챗봇] 표시는 챗봇 파트가 백엔드 원본에 더한 값이다.
"""

from enum import StrEnum
from typing import Any

from tortoise import fields, models

from app.models.drugs import Drug, DrugDosage, DrugDrivingWarning
from app.models.enums import JobStatus
from app.models.users import User


class SourceType(StrEnum):
    DRUG = "DRUG"
    DOSAGE = "DOSAGE"
    DRIVING_WARNING = "DRIVING_WARNING"
    HEALTH_INFO = "HEALTH_INFO"
    DRUG_TEXT = "DRUG_TEXT"  # [챗봇] 의약품 원문 문장 (drug_texts)


class RatingType(StrEnum):
    UP = "UP"
    DOWN = "DOWN"


class FeedbackReason(StrEnum):
    HARD_TO_UNDERSTAND = "HARD_TO_UNDERSTAND"
    WRONG_INFO = "WRONG_INFO"
    NOT_HELPFUL = "NOT_HELPFUL"


class HealthContent(models.Model):
    """생활 가이드 근거로 쓰는 건강정보 (의약품 DB에 없는 테이블이라 가이드 쪽에 둠)."""

    id = fields.BigIntField(primary_key=True)
    title = fields.CharField(max_length=200)
    body = fields.TextField()
    source_name = fields.CharField(max_length=100)
    source_url = fields.CharField(max_length=500, null=True)
    license = fields.CharField(max_length=30, null=True)
    fetched_at = fields.DatetimeField(null=True)

    class Meta:
        table = "health_contents"


class Guide(models.Model):
    id = fields.BigIntField(primary_key=True)
    user: fields.ForeignKeyRelation[User] = fields.ForeignKeyField(
        "models.User", related_name="guides", on_delete=fields.CASCADE, db_index=True
    )
    regenerated_from: fields.ForeignKeyNullableRelation["Guide"] = fields.ForeignKeyField(
        "models.Guide", related_name="regenerations", on_delete=fields.SET_NULL, null=True
    )
    # 같은 입력(약·용량·생활정보) + 같은 프롬프트 버전·모델이면 같은 가이드를 재사용
    input_hash = fields.CharField(max_length=64)
    input_snapshot: fields.JSONField[dict[str, Any]] = fields.JSONField()
    content: fields.JSONField[dict[str, Any]] = fields.JSONField(null=True)
    model = fields.CharField(max_length=50)
    prompt_version = fields.CharField(max_length=20)
    temperature = fields.DecimalField(max_digits=3, decimal_places=2, null=True)
    latency_ms = fields.IntField(null=True)
    status = fields.CharEnumField(enum_type=JobStatus, max_length=20, default=JobStatus.PENDING)
    error_message = fields.TextField(null=True)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "guides"
        indexes = (("input_hash", "prompt_version", "model"),)


class GuideSource(models.Model):
    """가이드 근거. drug/dosage/driving_warning/health_content 중 정확히 하나만 채움 (코드에서 보장)."""

    id = fields.BigIntField(primary_key=True)
    guide: fields.ForeignKeyRelation[Guide] = fields.ForeignKeyField(
        "models.Guide", related_name="sources", on_delete=fields.CASCADE, db_index=True
    )
    source_type = fields.CharEnumField(enum_type=SourceType, max_length=20)
    drug: fields.ForeignKeyNullableRelation[Drug] = fields.ForeignKeyField(
        "models.Drug", related_name=False, on_delete=fields.SET_NULL, null=True
    )
    dosage: fields.ForeignKeyNullableRelation[DrugDosage] = fields.ForeignKeyField(
        "models.DrugDosage", related_name=False, on_delete=fields.SET_NULL, null=True
    )
    driving_warning: fields.ForeignKeyNullableRelation[DrugDrivingWarning] = fields.ForeignKeyField(
        "models.DrugDrivingWarning", related_name=False, on_delete=fields.SET_NULL, null=True
    )
    health_content: fields.ForeignKeyNullableRelation[HealthContent] = fields.ForeignKeyField(
        "models.HealthContent", related_name=False, on_delete=fields.SET_NULL, null=True
    )

    class Meta:
        table = "guide_sources"


class GuideFeedback(models.Model):
    """가이드 피드백. 탈퇴·가이드 삭제 후에도 품질 평가 근거로 보관 (논의 안건 3):
    guide·user 연결만 끊기고(SET NULL) 행은 남는다. 어떤 생성 설정에 대한 평가였는지 model·prompt_version을 복사해 둔다."""

    id = fields.BigIntField(primary_key=True)
    guide: fields.ForeignKeyNullableRelation[Guide] = fields.ForeignKeyField(
        "models.Guide", related_name="feedbacks", on_delete=fields.SET_NULL, null=True, db_index=True
    )
    # 탈퇴해도 피드백은 보관 (논의 안건 3)
    user: fields.ForeignKeyNullableRelation[User] = fields.ForeignKeyField(
        "models.User", related_name=False, on_delete=fields.SET_NULL, null=True
    )
    rating = fields.CharEnumField(enum_type=RatingType, max_length=10)
    reason = fields.CharEnumField(enum_type=FeedbackReason, max_length=30, null=True)
    comment = fields.TextField(null=True)  # 탈퇴 시 삭제 배치에서 비움 (자유 입력이라 개인정보 가능)
    model = fields.CharField(max_length=50, null=True)
    prompt_version = fields.CharField(max_length=20, null=True)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "guide_feedback"


class ConsultQuestionnaire(models.Model):
    """의료진 상담용 질문지·카드 (FR 상담 질문지)."""

    id = fields.BigIntField(primary_key=True)
    user: fields.ForeignKeyRelation[User] = fields.ForeignKeyField(
        "models.User", related_name="consult_questionnaires", on_delete=fields.CASCADE, db_index=True
    )
    discomfort_text = fields.TextField(null=True)
    other_medications_text = fields.TextField(null=True)
    input_snapshot: fields.JSONField[dict[str, Any]] = fields.JSONField()
    questions: fields.JSONField[list[str]] = fields.JSONField(null=True)
    card_content: fields.JSONField[dict[str, Any]] = fields.JSONField(null=True)
    safety_passed = fields.BooleanField(default=False)
    model = fields.CharField(max_length=50)
    prompt_version = fields.CharField(max_length=20)
    latency_ms = fields.IntField(null=True)
    status = fields.CharEnumField(enum_type=JobStatus, max_length=20, default=JobStatus.PENDING)
    error_message = fields.TextField(null=True)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "consult_questionnaires"


class QuestionCard(models.Model):
    """진료 질문지 카드 (프론트 #/questions). 사용자가 직접 담은 복용약·알러지·증상 목록과 저장 당시 생활 습관.
    비로그인도 세션 사용자(users.is_demo)로 저장되므로 user는 항상 있음. 계정 삭제 시 함께 삭제."""

    id = fields.BigIntField(primary_key=True)
    user: fields.ForeignKeyRelation[User] = fields.ForeignKeyField(
        "models.User", related_name="question_cards", on_delete=fields.CASCADE, db_index=True
    )
    medications: fields.JSONField[list[str]] = fields.JSONField(default=list)
    allergies: fields.JSONField[list[str]] = fields.JSONField(default=list)
    symptoms: fields.JSONField[list[str]] = fields.JSONField(default=list)
    # 저장 당시 생활 습관(내 정보의 직업·운전·음주를 줄 글로). 지난 질문지를 열어도 그때 내용이 그대로 보이게 함
    lifestyle: fields.JSONField[list[str]] = fields.JSONField(default=list)
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    class Meta:
        table = "question_cards"
        indexes = (("user_id", "updated_at"),)
