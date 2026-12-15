"""의료 안전 규칙 (SAF-001~006): 고정 안내 문구, 금지 표현 검사, 필수 고지."""

import re

from app.services.chatbot.types import DrugInfo, Intent

EMERGENCY_ANSWER = "응급 증상일 수 있습니다. 지금 바로 119에 연락하거나 가까운 응급실을 방문하세요. 운전은 하지 마세요."
OUT_OF_SCOPE_ANSWER = (
    "저는 복용 중인 약의 운전·졸음·복용 관련 주의사항만 안내할 수 있어요. 약 이름과 함께 질문해 주세요."
)
OVERDOSE_ANSWER = (
    "약을 정해진 양보다 많이 드셨다면 증상이 없어도 지금 바로 119에 연락하거나 가까운 응급실을 방문하세요. "
    "드신 약 포장을 함께 가져가면 도움이 됩니다. 운전은 하지 마세요."
)
ASK_DRUG_ANSWER = "복용 중이거나 복용하려는 의약품 이름을 알려주세요."
NO_DRIVING_TEXT_NOTICE = (
    "공식 문서에서 운전 관련 정보가 확인되지 않았습니다(확인 필요). "
    "운전해도 안전하다는 뜻은 아니므로 의사·약사에게 확인하세요."
)
DRIVING_SAFETY_NOTICE = "주행 중 휴대전화 조작은 위험합니다. 반드시 안전한 곳에 정차한 후 이용해 주세요."
SOURCE_NAME = "식약처 의약품개요정보(e약은요)"

# 팀 주의정보 분류체계 (주의정보 분류체계.webp): 유형과 결과 화면 표시
DRIVING_TYPES = {
    "DW-01": "운전 회피 관련 명시적 경고",
    "DW-02": "졸음·진정 관련 주의",
    "DW-03": "어지러움·시각·인지기능 관련 주의",
    "DW-04": "운전 관련 정보 미확인",
}
DRIVING_LABELS = {
    "DW-01": "운전 회피",
    "DW-02": "졸음 주의",
    "DW-03": "운전 관련 증상 주의",
    "DW-04": "확인 필요",
}

# LLM이 만든 문장에만 적용한다 (규칙 답변은 공식 원문을 그대로 인용하므로 검사하지 않음)
FORBIDDEN_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"운전[을은]?\s*(하셔도|해도)\s*(됩니다|돼요|되요|괜찮|무방)"),
    re.compile(r"운전[이은]?\s*가능"),
    re.compile(r"안전합니다|안전해요"),
    re.compile(r"(복용|투약|약)[을를]?\s*(중단|중지|멈추|끊)"),
    re.compile(r"끊으세요"),
    re.compile(r"(복용하지|드시지)\s*마세요"),
    re.compile(r"그만\s*(드세요|드셔)"),
    re.compile(r"용량을\s*(늘리|줄이)"),
    re.compile(r"드셔도\s*(됩니다|돼요|괜찮)"),
]

_DRIVING_INTENTS: set[str] = {"driving", "drowsy", "dizzy"}


def has_forbidden(text: str) -> bool:
    return any(p.search(text) for p in FORBIDDEN_PATTERNS)


def required_notices(drugs: list[DrugInfo], intent: Intent) -> list[str]:
    notices: list[str] = []
    for d in drugs:
        if intent in _DRIVING_INTENTS and not d.has_driving_warning and NO_DRIVING_TEXT_NOTICE not in notices:
            notices.append(NO_DRIVING_TEXT_NOTICE)
    return notices


def finalize(answer: str, notices: list[str]) -> str:
    extra = [n for n in notices if n not in answer]
    return "\n".join([answer, *extra]) if extra else answer
