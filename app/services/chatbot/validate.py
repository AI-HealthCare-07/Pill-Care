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
    "공식 자료에 운전 관련 주의 안내가 없어요(주의 없음). "
    "운전해도 안전하다는 뜻은 아니므로 졸리거나 어지러우면 운전을 멈추고 의사·약사에게 확인하세요."
)
NOT_ANALYZED_NOTICE = "아직 운전 주의 분석 전인 약이에요. 운전해도 안전하다는 뜻은 아니므로 의사·약사에게 확인하세요."
DRIVING_SAFETY_NOTICE = "주행 중 휴대전화 조작은 위험합니다. 반드시 안전한 곳에 정차한 후 이용해 주세요."
SOURCE_NAME = "식약처 의약품개요정보(e약은요)"

# 팀 주의정보 분류체계: 유형과 계기판 4단계 이름 (12/17 팀 확정, 결과 화면 DRIVING_CODE_INFO와 같은 값)
# DW-04 '주의 없음'은 공식 자료에 운전 주의 문구가 없다는 뜻이지 운전해도 안전하다는 뜻이 아니다 (SAF-002)
DRIVING_TYPES = {
    "DW-01": "운전 회피 관련 명시적 경고",
    "DW-02": "졸음·진정 관련 주의",
    "DW-03": "어지러움, 시야, 인지 등 운전 관련 주의",
    "DW-04": "공식 자료에 운전 주의 문구 없음",
}
DRIVING_LABELS = {
    "DW-01": "운전 삼가",
    "DW-02": "졸음 주의",
    "DW-03": "집중 주의",
    "DW-04": "주의 없음",
}
# 운전주의 분류가 아직 없는 약 (dw_code_broad NULL). '주의 없음'(녹색)과 섞지 않는다
NOT_ANALYZED = ""
NOT_ANALYZED_LABEL = "분석 전"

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


def forbidden_match(text: str) -> str | None:
    """금지 표현에 걸린 부분 (로그용). 없으면 None."""
    return next((m.group(0) for p in FORBIDDEN_PATTERNS if (m := p.search(text))), None)


def required_notices(drugs: list[DrugInfo], intent: Intent) -> list[str]:
    """운전 질문에 붙이는 필수 안내. 약이 여럿이면 어느 약 이야기인지 약 이름을 앞에 붙인다
    (운전 삼가 약과 주의 없음 약을 같이 물었을 때 '주의 안내가 없어요'가 모든 약 이야기로 읽히지 않게)."""
    if intent not in _DRIVING_INTENTS:
        return []
    by_notice: dict[str, list[str]] = {}
    for d in drugs:
        if d.has_driving_warning:
            continue
        notice = NOT_ANALYZED_NOTICE if d.driving_class == NOT_ANALYZED else NO_DRIVING_TEXT_NOTICE
        by_notice.setdefault(notice, []).append(d.item_name.split("(")[0])
    if len(drugs) <= 1:
        return list(by_notice)
    return [f"{', '.join(dict.fromkeys(names))}: {notice}" for notice, names in by_notice.items()]


def finalize(answer: str, notices: list[str]) -> str:
    extra = [n for n in notices if n not in answer]
    return "\n".join([answer, *extra]) if extra else answer
