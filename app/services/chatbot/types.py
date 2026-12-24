"""챗봇 파이프라인이 주고받는 데이터 형식. DB·FastAPI에 의존하지 않는다."""

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.models.chat import SafetyFlag

Intent = Literal[
    "driving",
    "drowsy",
    "dizzy",
    "alcohol",
    "food",
    "missed_dose",
    "dosage",
    "interaction",
    "side_effect",
    "pregnancy",
    "child",
    "elderly",
    "general",
]


class Extraction(BaseModel):
    """한 번의 사용자 질문에서 뽑은 정보."""

    symptoms: list[str] = Field(default_factory=list, description="사용자가 말한 증상 (예: 콧물, 기침)")
    driving_planned: bool | None = Field(default=None, description="운전할 예정이거나 운전 중이면 true")
    driving_time: Literal["주간", "야간", "새벽"] | None = Field(default=None, description="운전 시간대")
    drug_mentions: list[str] = Field(default_factory=list, description="질문에 나온 의약품 이름 그대로")
    intent: Intent = Field(default="general", description="질문 의도")
    is_emergency: bool = Field(default=False, description="호흡곤란·의식저하 등 응급 증상 언급")
    is_in_scope: bool = Field(default=True, description="복약·증상·운전 관련 질문이면 true")
    choice_number: int | None = Field(default=None, description="'2번'처럼 번호를 고른 경우 그 번호")


class DrugCandidate(BaseModel):
    item_seq: str
    item_name: str
    driving_class: str = "DW-04"


class ChatState(BaseModel):
    """세션에 누적되는 대화 상태 (chat_sessions.state)."""

    symptoms: list[str] = Field(default_factory=list)
    driving_planned: bool | None = None
    driving_time: str | None = None
    item_seqs: list[str] = Field(default_factory=list)
    pending_candidates: list[DrugCandidate] = Field(default_factory=list)
    pending_mentions: list[str] = Field(default_factory=list)  # 후보 선택 뒤 이어서 찾을 약 이름
    pending_turn_drugs: list[str] = Field(default_factory=list)  # 후보를 묻기 전 같은 질문에서 확정된 약
    pending_question: str = ""  # 후보를 묻기 전 질문 (번호를 고르면 이 질문에 답한다)
    last_intent: Intent | None = None


class Evidence(BaseModel):
    """답변 근거. 원문 문장(section = drug_texts 섹션) 또는 정형 데이터 한 줄.

    정형 데이터 section: DOSAGE_RULE·DOSAGE_GUIDE(drug_dosages), SIDE_EFFECT_LIST(drug_side_effects),
    ACTION(drug_actions), SYMPTOMS(drug_symptoms).
    """

    item_seq: str
    item_name: str
    section: str
    text: str
    score: float
    text_id: int | None = None  # drug_texts.id
    dosage_id: int | None = None  # drug_dosages.id


class DrugInfo(BaseModel):
    """안전 규칙·답변 생성에 쓰는 약 요약."""

    item_seq: str
    item_name: str
    driving_class: str = "DW-04"  # 팀 주의정보 분류체계 (validate.DRIVING_TYPES)
    has_driving_warning: bool
    has_drowsiness: bool
    has_alcohol: bool


class AnswerOut(BaseModel):
    """LLM 답변 구조 (목업: 한 줄 요약 + 행동 지침 목록)."""

    summary: str = Field(description="1~2문장 결론")
    points: list[str] = Field(default_factory=list, description="사용자가 할 행동 0~3개, 각 한 문장")


class GeneratedAnswer(BaseModel):
    summary: str
    points: list[str]
    engine: str


class DrivingCaution(BaseModel):
    """운전주의 분류(DW-01~03) 약의 운전 관련 원문 문장. 답변 맨 앞과 응답 driving_cautions 칸에 쓴다."""

    item_seq: str
    item_name: str
    driving_class: str
    driving_label: str
    sentences: list[str] = Field(default_factory=list)  # 원문 그대로 (없으면 분류만 표시)
    evidence: list["Evidence"] = Field(default_factory=list, exclude=True)


class TurnResult(BaseModel):
    """한 턴 처리 결과. API 응답과 DB 저장의 원천."""

    answer: str
    summary: str
    points: list[str] = Field(default_factory=list)
    selected_drugs: list[DrugCandidate] = Field(default_factory=list)
    state: ChatState
    extracted: Extraction
    evidence: list[Evidence] = Field(default_factory=list)
    drug_candidates: list[DrugCandidate] = Field(default_factory=list)
    safety_flag: SafetyFlag | None = None
    is_within_scope: bool = True
    medical_consult_recommended: bool = False
    suggested_followups: list[str] = Field(default_factory=list)
    engine: str = "rule"
    driving_cautions: list[DrivingCaution] = Field(default_factory=list)
    caution_card: dict[str, Any] | None = None  # 운전 질문일 때 화면 강조 카드
