"""챗봇 테이블 6개. 백엔드(feat/backend) app/models/chat.py 구조를 그대로 따른다.

[챗봇] 표시: 백엔드 원본에 더한 칸
- chat_sessions.state: 대화 흐름 기억 (고른 약, 증상, 운전 계획 등)
- chat_messages.extracted: 질문에서 뽑은 약·의도, 요약·요점, 답변 범위 여부
- message_sources.text, excerpt: 근거 원문(drug_texts) id와 답변에 쓴 문장. 엑셀을 다시 적재해도 그때 근거가 남는다
[백엔드 머지 때] 칸(document·guide·health_content)은 백엔드 병합 때 되살림
"""

from enum import StrEnum
from typing import Any

from tortoise import fields, models

from app.models.documents import Document
from app.models.drugs import Drug, DrugDosage, DrugDrivingWarning, DrugText
from app.models.guides import FeedbackReason, Guide, HealthContent, RatingType, SourceType
from app.models.users import User


class ChatRole(StrEnum):
    USER = "USER"
    ASSISTANT = "ASSISTANT"


class ChatInputType(StrEnum):
    TEXT = "TEXT"  # 자유 입력 (FR-021)
    BUTTON = "BUTTON"  # 버튼식 질문 (FR-051)
    VOICE = "VOICE"  # 음성 (FR-052~053)


class SafetyFlag(StrEnum):
    ESCALATED = "ESCALATED"  # 응급·위험 신호 → 의료기관 안내
    REFUSED = "REFUSED"  # 진단·처방 변경 등 답변 범위 밖 (FR-026)


class VoiceResult(StrEnum):
    MATCHED = "MATCHED"
    INVALID_NUMBER = "INVALID_NUMBER"
    NOT_RECOGNIZED = "NOT_RECOGNIZED"
    FREE_QUESTION = "FREE_QUESTION"  # 번호가 아닌 말 → 질문 내용으로 보고 챗봇에 그대로 물음


class ChatPresetQuestion(models.Model):
    id = fields.IntField(primary_key=True)
    order_no = fields.SmallIntField(unique=True)
    question_text = fields.CharField(max_length=200)
    is_active = fields.BooleanField(default=True)

    class Meta:
        table = "chat_preset_questions"


class ChatSession(models.Model):
    id = fields.BigIntField(primary_key=True)
    user: fields.ForeignKeyRelation[User] = fields.ForeignKeyField(
        "models.User", related_name="chat_sessions", on_delete=fields.CASCADE, db_index=True
    )
    document: fields.ForeignKeyNullableRelation[Document] = fields.ForeignKeyField(
        "models.Document", related_name=False, on_delete=fields.SET_NULL, null=True
    )
    guide: fields.ForeignKeyNullableRelation[Guide] = fields.ForeignKeyField(
        "models.Guide", related_name=False, on_delete=fields.SET_NULL, null=True
    )
    title = fields.CharField(max_length=100, null=True)
    summary = fields.TextField(null=True)
    state: fields.JSONField[dict[str, Any]] = fields.JSONField(default=dict)  # [챗봇]
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    class Meta:
        table = "chat_sessions"


class ChatMessage(models.Model):
    id = fields.BigIntField(primary_key=True)
    session: fields.ForeignKeyRelation[ChatSession] = fields.ForeignKeyField(
        "models.ChatSession", related_name="messages", on_delete=fields.CASCADE, db_index=True
    )
    role = fields.CharEnumField(enum_type=ChatRole, max_length=10)
    input_type = fields.CharEnumField(enum_type=ChatInputType, max_length=10, null=True)
    preset_question: fields.ForeignKeyNullableRelation[ChatPresetQuestion] = fields.ForeignKeyField(
        "models.ChatPresetQuestion", related_name=False, on_delete=fields.SET_NULL, null=True
    )
    content = fields.TextField()
    sources: fields.JSONField[list[dict[str, Any]]] = fields.JSONField(null=True)
    safety_flag = fields.CharEnumField(enum_type=SafetyFlag, max_length=20, null=True)
    extracted: fields.JSONField[dict[str, Any] | None] = fields.JSONField(null=True)  # [챗봇]
    model = fields.CharField(max_length=50, null=True)
    input_tokens = fields.IntField(null=True)
    output_tokens = fields.IntField(null=True)
    latency_ms = fields.IntField(null=True)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "chat_messages"


class MessageFeedback(models.Model):
    """챗봇 답변 피드백. 대화·회원이 지워져도 연결만 끊기고 보관 (논의 안건 3). 답변 모델을 복사해 둔다."""

    id = fields.BigIntField(primary_key=True)
    message: fields.ForeignKeyNullableRelation[ChatMessage] = fields.ForeignKeyField(
        "models.ChatMessage", related_name="feedbacks", on_delete=fields.SET_NULL, null=True, db_index=True
    )
    user: fields.ForeignKeyNullableRelation[User] = fields.ForeignKeyField(
        "models.User", related_name=False, on_delete=fields.SET_NULL, null=True
    )
    rating = fields.CharEnumField(enum_type=RatingType, max_length=10)
    reason = fields.CharEnumField(enum_type=FeedbackReason, max_length=30, null=True)
    comment = fields.TextField(null=True)
    model = fields.CharField(max_length=50, null=True)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "message_feedback"


class MessageSource(models.Model):
    id = fields.BigIntField(primary_key=True)
    message: fields.ForeignKeyRelation[ChatMessage] = fields.ForeignKeyField(
        "models.ChatMessage", related_name="source_links", on_delete=fields.CASCADE, db_index=True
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
    text: fields.ForeignKeyNullableRelation[DrugText] = fields.ForeignKeyField(  # [챗봇]
        "models.DrugText", related_name=False, on_delete=fields.SET_NULL, null=True
    )
    excerpt = fields.TextField(null=True)  # [챗봇] 답변에 쓴 문장 그대로

    class Meta:
        table = "message_sources"


class VoiceCommandLog(models.Model):
    id = fields.BigIntField(primary_key=True)
    user: fields.ForeignKeyRelation[User] = fields.ForeignKeyField(
        "models.User", related_name=False, on_delete=fields.CASCADE, db_index=True
    )
    session: fields.ForeignKeyNullableRelation[ChatSession] = fields.ForeignKeyField(
        "models.ChatSession", related_name=False, on_delete=fields.SET_NULL, null=True
    )
    message: fields.ForeignKeyNullableRelation[ChatMessage] = fields.ForeignKeyField(
        "models.ChatMessage", related_name=False, on_delete=fields.SET_NULL, null=True
    )
    recognized_text = fields.CharField(max_length=100)
    parsed_number = fields.SmallIntField(null=True)
    preset_question: fields.ForeignKeyNullableRelation[ChatPresetQuestion] = fields.ForeignKeyField(
        "models.ChatPresetQuestion", related_name=False, on_delete=fields.SET_NULL, null=True
    )
    result = fields.CharEnumField(enum_type=VoiceResult, max_length=20)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "voice_command_logs"
