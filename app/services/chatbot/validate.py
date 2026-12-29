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
NO_EVIDENCE_NOTICE = (
    "이 질문과 관련된 내용을 공식 자료에서 찾지 못했어요. 괜찮다는 뜻은 아니니 의사, 약사에게 확인하세요."
)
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
# 앱이 대신 허락하거나 안전하다고 단정하는 말을 거른다. '운전할 수 있는지 확인하세요', '운전해도 된다는 뜻은 아닙니다'처럼
# 확인을 권하거나 부정하는 말은 두어야 하므로, 단정하는 말끝(_CAN, _NONE)만 본다
_ADVERB = r"(?:(?:별|큰|크게|별로|전혀|거의|특별한|아무런?)\s*)*"
_NOT_ASSERTED = r"(?!\s*(?:은지|는지|을지|다는\s*(?:뜻|의미|말|보장)|다고\s*(?:단정|말|할|볼|보기)))"
_OK = rf"(?:됩니다|돼요|되요|되는\s*약(?!인지|이\s*아)|(?:괜찮|무방하?|(?:문제|상관)[가는은이]?\s*없){_NOT_ASSERTED})"
_CAN = r"수[는도]?\s*있(?:습니다|어요|으며|으니|지만|고(?!\s*없)|는\s*약(?!인지|이\s*아))"
_NONE = r"(?:없|(?:주|미치|되|끼치)지\s*않)(?:습니다|어요|아요|으며|으니|으므로|고|는\s*약(?!인지|이\s*아))"
_DO = r"(?:(?:운전|운행|복용|투약|투여|병용|사용|섭취|음주)[을를은는도]?\s*(?:하셔|하여|해)|드셔|먹어|마셔|마시셔)도"

# '임의로 복용을 중단하지 마세요', '용량을 줄이거나 늘리지 마세요'처럼 말리는 말과 '약을 끊기 전에 상의하세요'는 둔다
_NOT_ADVISED = r"(?!(?:하|추)?(?:거나\s*[가-힣\s]{1,15}?)?(?:지\s*(?:마|말)|기\s*전))"

FORBIDDEN_PATTERNS: list[re.Pattern[str]] = [
    re.compile(rf"{_DO}\s*{_ADVERB}{_OK}"),
    re.compile(rf"(?:운전|운행)[을은는도]?\s*(?:하실|할)\s*{_CAN}"),
    re.compile(
        rf"(?:운전|운행)(?:\s*능력|\s*하시?는\s*데|\s*하시?기)?(?:에|에는|에도|은|는)?\s*{_ADVERB}"
        rf"(?:영향|지장|문제|무리)[을를이가은는도]?\s*{_ADVERB}{_NONE}"
    ),
    # '식사와 함께 복용할 수 있습니다'는 복용법이라 둔다
    re.compile(
        r"(?<!식사와)(?<!식사와\s)(?:함께|같이|동시에)[^.?!\n]{0,15}?"
        rf"(?:(?:복용|투여|사용|섭취)\s*(?:하실|할)|드실|먹을|마실)\s*{_CAN}"
    ),
    re.compile(rf"병용\s*(?:하실|할)\s*{_CAN}|(?<![가-힣])술[을은도]?\s*(?:마실|드실)\s*{_CAN}"),
    re.compile(r"안전한\s*(?:약|의약품|편)(?:입니다|이에요|예요|이며|이고|이므로|이니)"),
    re.compile(r"운전[이은]?\s*가능"),
    re.compile(r"안전합니다|안전해요"),
    re.compile(rf"(복용|투약|약)[을를]?\s*(?:중단|중지|멈추|끊){_NOT_ADVISED}"),
    re.compile(r"끊으세요"),
    # '술을 드시지 마세요'는 약을 끊으라는 말이 아니라 원문의 음주 금지를 옮긴 말이라 둔다
    re.compile(r"(?:복용하지|(?<!술을\s)(?<!술은\s)(?<!알코올을\s)(?<!알코올은\s)드시지)\s*마세요"),
    re.compile(r"그만\s*(드세요|드셔)"),
    re.compile(rf"용량을\s*(?:늘리|줄이){_NOT_ADVISED}"),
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


def no_evidence_notices(drugs: list[DrugInfo], intent: Intent, found_seqs: set[str]) -> list[str]:
    """여러 약을 물었는데 일부만 근거가 있으면, 근거가 없는 약을 이름과 함께 알린다.
    LLM이 그 약을 말없이 빼면 '이 약은 괜찮다'로 읽힌다. 모두 근거가 없으면 답 자체가 '확인되지 않습니다'라 붙이지 않고,
    운전 질문은 required_notices가 약마다 안내하므로 뺀다."""
    if intent in _DRIVING_INTENTS or not found_seqs:
        return []
    names = [d.item_name.split("(")[0] for d in drugs if d.item_seq not in found_seqs]
    return [f"{', '.join(dict.fromkeys(names))}: {NO_EVIDENCE_NOTICE}"] if names else []


def finalize(answer: str, notices: list[str]) -> str:
    extra = [n for n in notices if n not in answer]
    return "\n".join([answer, *extra]) if extra else answer
