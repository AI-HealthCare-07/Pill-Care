from enum import StrEnum
from typing import TYPE_CHECKING, Any

from tortoise import fields, models

if TYPE_CHECKING:
    from app.models.users import User


class Role(StrEnum):
    USER = "USER"
    ASSISTANT = "ASSISTANT"


class InputType(StrEnum):
    TEXT = "TEXT"
    BUTTON = "BUTTON"
    VOICE = "VOICE"


class SafetyFlag(StrEnum):
    ESCALATED = "ESCALATED"
    REFUSED = "REFUSED"


class Rating(StrEnum):
    UP = "UP"
    DOWN = "DOWN"


class FeedbackReason(StrEnum):
    HARD_TO_UNDERSTAND = "HARD_TO_UNDERSTAND"
    WRONG_INFO = "WRONG_INFO"
    NOT_HELPFUL = "NOT_HELPFUL"


class ChatSession(models.Model):
    id = fields.UUIDField(primary_key=True)
    user: fields.ForeignKeyNullableRelation["User"] = fields.ForeignKeyField(
        "models.User", related_name="chat_sessions", null=True, on_delete=fields.CASCADE
    )
    session_token = fields.CharField(max_length=64, null=True, db_index=True)
    guide_id = fields.CharField(max_length=64, null=True)
    title = fields.CharField(max_length=200, null=True)
    summary = fields.TextField(null=True)
    state: fields.JSONField[dict[str, Any]] = fields.JSONField(default=dict)
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    messages: fields.ReverseRelation["ChatMessage"]

    class Meta:
        table = "chat_sessions"


class ChatMessage(models.Model):
    id = fields.UUIDField(primary_key=True)
    session: fields.ForeignKeyRelation[ChatSession] = fields.ForeignKeyField(
        "models.ChatSession", related_name="messages", on_delete=fields.CASCADE
    )
    role = fields.CharEnumField(enum_type=Role)
    input_type = fields.CharEnumField(enum_type=InputType, null=True)
    content = fields.TextField()
    safety_flag = fields.CharEnumField(enum_type=SafetyFlag, null=True)
    is_within_scope = fields.BooleanField(default=True)
    extracted: fields.JSONField[dict[str, Any] | None] = fields.JSONField(null=True)
    engine = fields.CharField(max_length=50, null=True)
    latency_ms = fields.IntField(null=True)
    created_at = fields.DatetimeField(auto_now_add=True)

    sources: fields.ReverseRelation["MessageSource"]

    class Meta:
        table = "chat_messages"
        ordering = ["created_at"]


class MessageSource(models.Model):
    id = fields.IntField(primary_key=True)
    message: fields.ForeignKeyRelation[ChatMessage] = fields.ForeignKeyField(
        "models.ChatMessage", related_name="sources", on_delete=fields.CASCADE
    )
    item_seq = fields.CharField(max_length=20)  # drugs.item_seq
    text_id = fields.BigIntField(null=True)  # drug_texts.id (원문 문장 근거)
    dosage_id = fields.BigIntField(null=True)  # drug_dosages.id (용법 규칙 근거)
    section = fields.CharField(max_length=20, null=True)  # 원문 섹션 또는 정형 데이터 종류
    item_name = fields.CharField(max_length=500)
    source_name = fields.CharField(max_length=100)
    excerpt = fields.TextField()

    class Meta:
        table = "message_sources"


class MessageFeedback(models.Model):
    id = fields.UUIDField(primary_key=True)
    message: fields.OneToOneRelation[ChatMessage] = fields.OneToOneField(
        "models.ChatMessage", related_name="feedback", on_delete=fields.CASCADE
    )
    rating = fields.CharEnumField(enum_type=Rating)
    reason = fields.CharEnumField(enum_type=FeedbackReason, null=True)
    comment = fields.TextField(null=True)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "message_feedback"
