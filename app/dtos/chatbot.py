from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field, computed_field

from app.models.chat import ChatInputType, ChatRole, SafetyFlag
from app.models.guides import FeedbackReason, RatingType
from app.services.chatbot.validate import DRIVING_LABELS, NOT_ANALYZED_LABEL


class ChatMessageRequest(BaseModel):
    chat_session_id: int | None = None
    guide_id: int | None = Field(
        default=None, description="가이드 화면에서 연 상담이면 가이드 id (그 가이드의 약 기준으로 답함)"
    )
    document_id: str | None = None
    question: Annotated[str, Field(min_length=1, max_length=500)]
    preset_id: str | None = None
    input_mode: ChatInputType = ChatInputType.TEXT
    item_seqs: list[Annotated[str, Field(max_length=20)]] | None = Field(
        default=None, description="화면에서 고른 상담할 약 (주면 세션의 약 목록을 이것으로 맞춤)"
    )


class Citation(BaseModel):
    item_name: str
    source_name: str
    excerpt: str


class DrugItem(BaseModel):
    item_seq: str
    item_name: str
    driving_class: str

    @computed_field  # type: ignore[prop-decorator]
    @property
    def driving_label(self) -> str:
        return DRIVING_LABELS.get(self.driving_class, NOT_ANALYZED_LABEL)


class NumberedDrug(DrugItem):
    number: int


class Extracted(BaseModel):
    symptoms: list[str]
    driving_planned: bool | None
    driving_time: str | None
    drug_names: list[str]
    intent: str


class DrivingCautionItem(BaseModel):
    """운전주의 분류(DW-01~03) 약의 운전 관련 원문 문장. 화면에서 강조 상자로 보여 준다."""

    item_seq: str
    item_name: str
    driving_class: str
    driving_label: str
    sentences: list[str]


class CautionOriginal(BaseModel):
    item_name: str
    text: str


class CautionCard(BaseModel):
    """운전 질문 답변의 강조 카드 (frontend_v5/js/pages/chat.js cautionCard). guide는 답변 전체, original은 운전주의 원문."""

    title: str
    guide: str
    original: list[CautionOriginal]
    source_label: str
    original_caption: str


class ChatMessageResponse(BaseModel):
    chat_session_id: int
    message_id: int
    answer: str
    summary: str
    points: list[str]
    selected_drugs: list[DrugItem]
    is_within_scope: bool
    safety_flag: SafetyFlag | None
    citations: list[Citation]
    suggested_followups: list[str]
    medical_consult_recommended: bool
    driving_safety_notice: str
    latency_ms: int
    extracted: Extracted
    drug_candidates: list[NumberedDrug]
    driving_cautions: list[DrivingCautionItem] = []
    caution_card: CautionCard | None = None
    # LLM이 쓴 답이면 True. 규칙 기반 답(LLM 실패, 금지 표현, 응급, 범위 밖 질문)은 False → 화면이 "AI 설명" 이름표를 정함
    ai_generated: bool = False


class Preset(BaseModel):
    button_number: int
    preset_id: str
    question_text: str
    voice_trigger_phrases: list[str]


class PresetsResponse(BaseModel):
    driving_safety_notice: str
    presets: list[Preset]


class DrivingQuestion(BaseModel):
    question_id: str
    question_text: str
    reason: str | None = Field(
        None, description="조건이 맞아 보여 주는 문항이면 화면에 보일 안내 (예: [운전삼가] 성분이 있어 보여드려요)"
    )
    matched_drug: str | None = Field(None, description="조건에 맞은 약 이름 (감기약 문항만)")
    matched_ingredient: str | None = Field(None, description="조건에 맞은 성분 (예: 클로르페니라민)")


class DrivingQuestionsResponse(BaseModel):
    questions: list[DrivingQuestion]


class DrugSearchResponse(BaseModel):
    items: list[DrugItem]


class HistoryMessage(BaseModel):
    message_id: int
    role: ChatRole
    input_type: ChatInputType | None
    content: str
    summary: str | None = None
    points: list[str] = Field(default_factory=list)
    safety_flag: SafetyFlag | None
    citations: list[Citation]
    created_at: datetime
    ai_generated: bool = False


class HistoryResponse(BaseModel):
    chat_session_id: int
    guide_id: int | None
    title: str | None
    summary: str | None
    selected_drugs: list[DrugItem]
    messages: list[HistoryMessage]


class FeedbackRequest(BaseModel):
    rating: RatingType
    reason: FeedbackReason | None = None
    comment: Annotated[str | None, Field(default=None, max_length=1000)]


class FeedbackResponse(BaseModel):
    feedback_id: int
    message_id: int
    rating: RatingType
    reason: FeedbackReason | None
    created_at: datetime
