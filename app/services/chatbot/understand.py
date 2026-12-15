"""질문 이해: 증상·운전 예정·시간대·약 이름·의도 추출 (LLM 우선, 실패 시 규칙)."""

import re

from app.services.chatbot import llm
from app.services.chatbot.types import ChatState, Extraction, Intent

EMERGENCY_RE = re.compile(
    r"호흡곤란|숨[이을]?\s*(못|막|차)|의식|기절|쓰러|경련|아나필락시스|심한\s*두드러기|입술.*붓"
    r"|숨\s*(쉬기|쉬는\s*게)?\s*[가이]?\s*(힘들|어렵|안\s*쉬)|가슴.*(아프|아파|통증|조여|조이)|흉통"
    r"|얼굴.*붓|목.*붓|혀.*붓"
)
OVERDOSE_RE = re.compile(r"과다\s*복용|한꺼번에|너무\s*많이\s*먹|많이\s*먹었|두\s*배로\s*먹었")

SYMPTOMS = [
    "콧물",
    "코막힘",
    "기침",
    "가래",
    "두통",
    "발열",
    "열이",
    "인후통",
    "목이 아",
    "소화불량",
    "설사",
    "변비",
    "불면",
    "알레르기",
    "가려움",
    "통증",
    "어지러",
    "메스꺼",
]
_SYMPTOM_NORMAL = {"열이": "발열", "목이 아": "인후통", "어지러": "어지러움", "메스꺼": "메스꺼움"}

DRIVING_RE = re.compile(r"운전|운행|차\s*몰|핸들")
_TIME_RULES = [
    ("새벽", re.compile(r"새벽")),
    ("야간", re.compile(r"밤|야간")),
    ("주간", re.compile(r"낮|오전|오후|출근")),
]

INTENTS: list[tuple[Intent, re.Pattern[str]]] = [
    ("missed_dose", re.compile(r"놓쳤|잊었|깜빡|못\s*먹")),
    ("food", re.compile(r"자몽|우유|커피|주스|쥬스|음식|녹차")),
    ("driving", re.compile(r"운전|운행|기계\s*조작|차\s*몰|핸들")),
    ("drowsy", re.compile(r"졸[음려리릴린]|나른|잠")),
    ("dizzy", re.compile(r"어지러|현기증")),
    ("alcohol", re.compile(r"(?<![가-힣])술(?![폰파피])|음주|알코올|과음|맥주|소주|와인")),
    ("dosage", re.compile(r"언제|얼마|몇\s*(번|알|정|회)|복용\s*(법|방법|시간)|용법|용량|먹어야|식후|식전")),
    ("interaction", re.compile(r"같이|함께|병용|다른\s*약|영양제|건강기능")),
    ("side_effect", re.compile(r"부작용|두드러기")),
]

# 제형 접미사로 끝나는 약 이름 토큰
_DRUG_SUFFIX_RE = re.compile(
    r"[가-힣A-Za-z0-9]+?(정|캡슐|시럽|액|산|과립|주|크림|연고|패취|약)(?![가-힣A-Za-z0-9]*(정|캡슐|시럽))"
)
_DRUG_TOKEN_RE = re.compile(r"[가-힣A-Za-z0-9]+")
# '아모디핀 먹는 중'처럼 접미사 없는 이름: 먹다/복용 앞 토큰
_BEFORE_VERB_RE = re.compile(r"([가-힣A-Za-z0-9]{3,})\s*(?:을|를|이|가)?\s*(?:먹|복용|드시)")
# '타이레놀 500mg'처럼 용량 앞 이름
_BEFORE_DOSE_RE = re.compile(r"([가-힣A-Za-z]{2,})\s*\d+(?:\.\d+)?\s*(?:mg|밀리그램|mL|ml|g|정|알)")
# '타이레놀이랑', '코푸정하고'처럼 조사가 붙은 이름
_WITH_PARTICLE_RE = re.compile(r"([가-힣A-Za-z0-9]{3,}?)(?:이랑|랑|하고)(?![가-힣])")
GENERIC_WORDS = _GENERIC = {
    "감기약",
    "두통약",
    "혈압약",
    "당뇨약",
    "처방약",
    "상비약",
    "진통제",
    "수면제",
    "소화제",
    "이번주",
    "다음주",
    "지난주",
    "매주",
    "소주",
    "맥주",
    "양주",
    "식사",
    "음식",
    "오늘",
    "아침",
    "저녁",
    "점심",
    "매일",
    "같이",
    "함께",
}
_ENDING_CHARS = tuple("고면서도요에게지니데후전는은랑과와가다밥")
_IN_SCOPE_RE = re.compile(r"약|복용|먹|부작용|처방|증상|아프|아파|졸|어지|운전")
_CHOICE_DIGIT_RE = re.compile(r"^\s*([1-5])\s*번")
_CHOICE_WORD_RE = re.compile(r"^\s*(첫|두|세|네|다섯)\s*번\s*째")
_CHOICE_WORDS = {"첫": 1, "두": 2, "세": 3, "네": 4, "다섯": 5}

EXTRACT_SYSTEM = """너는 복약 상담 챗봇의 질문 분석기다.
사용자 질문에서 증상, 운전 예정 여부, 운전 시간대, 의약품 이름, 질문 의도를 추출한다.
- 질문에 없는 값은 비워 둔다. 추측하지 않는다.
- 의약품 이름은 사용자가 쓴 그대로 옮긴다. '감기약'처럼 일반 명칭은 의약품 이름이 아니다.
- 약을 추천하거나 새로 떠올리지 않는다.
- 의도: driving(운전), drowsy(졸음), dizzy(어지러움), alcohol(음주), food(음식·음료 상호작용),
  missed_dose(복용을 놓침), dosage(복용법), interaction(다른 약과 함께), side_effect(부작용), general(그 외)
- 응급 증상(호흡곤란, 의식저하, 심한 알레르기 반응 등)이면 is_emergency를 true로 한다.
- 복약·증상·운전과 관계없는 질문이면 is_in_scope를 false로 한다."""


def _plausible_name(name: str, found: list[str]) -> bool:
    if name in _GENERIC or len(name) < 2 or re.search(r"\d", name[:2]):
        return False
    if re.fullmatch(r"[\d.,]+\s*[A-Za-z가-힣]{0,3}", name):  # 500mg, 10알 같은 용량 표기
        return False
    if name.endswith(_ENDING_CHARS):
        return False
    return not any(name in f or f in name for f in found)


def _drug_mentions(q: str) -> list[str]:
    found: list[str] = []
    for token in _DRUG_TOKEN_RE.findall(q):
        m = _DRUG_SUFFIX_RE.match(token)
        if not m:
            continue
        name = m.group(0)
        if name in _GENERIC or len(name) < 3 or re.match(r"\d", name):
            continue
        if name.endswith("약") and not re.search(r"[A-Za-z0-9]", name):
            continue  # '먹는약'·'처방약' 같은 일반어 제외, 'A감기약'은 허용
        found.append(name)
    for rx in (_WITH_PARTICLE_RE, _BEFORE_DOSE_RE, _BEFORE_VERB_RE):
        for m in rx.finditer(q):
            name = m.group(1)
            if _plausible_name(name, found):
                found.append(name)
    return list(dict.fromkeys(found))


def _choice_number(q: str) -> int | None:
    if len(q.strip()) > 10:
        return None
    if m := _CHOICE_DIGIT_RE.match(q):
        return int(m.group(1))
    if m := _CHOICE_WORD_RE.match(q):
        return _CHOICE_WORDS[m.group(1)]
    return None


def rule_extract(question: str) -> Extraction:
    q = question.strip()
    symptoms = list(dict.fromkeys(_SYMPTOM_NORMAL.get(s, s) for s in SYMPTOMS if s in q))
    driving = bool(DRIVING_RE.search(q))
    driving_time = next((label for label, rx in _TIME_RULES if rx.search(q)), None) if driving else None
    intent: Intent = next((name for name, rx in INTENTS if rx.search(q)), "general")
    drugs = _drug_mentions(q)
    choice = _choice_number(q)
    emergency = bool(EMERGENCY_RE.search(q) or OVERDOSE_RE.search(q))
    in_scope = bool(
        symptoms or drugs or driving or emergency or choice or intent != "general" or _IN_SCOPE_RE.search(q)
    )
    return Extraction(
        symptoms=symptoms,
        driving_planned=True if driving else None,
        driving_time=driving_time,  # type: ignore[arg-type]
        drug_mentions=drugs,
        intent=intent,
        is_emergency=emergency,
        is_in_scope=in_scope,
        choice_number=choice,
    )


def _state_summary(state: ChatState) -> str:
    parts = []
    if state.symptoms:
        parts.append(f"증상: {', '.join(state.symptoms)}")
    if state.driving_planned:
        parts.append(f"운전 예정: {state.driving_time or '시간 미상'}")
    return "[이전 대화에서 알게 된 정보] " + ("; ".join(parts) if parts else "없음")


async def extract(question: str, state: ChatState) -> Extraction:
    rule = rule_extract(question)
    ex = await llm.parse(EXTRACT_SYSTEM, f"{_state_summary(state)}\n\n[질문]\n{question}", Extraction)
    if ex is None:
        return rule
    return ex.model_copy(
        update={
            "is_emergency": ex.is_emergency or rule.is_emergency,
            "choice_number": rule.choice_number if rule.choice_number is not None else ex.choice_number,
            "is_in_scope": ex.is_in_scope or rule.choice_number is not None,
        }
    )
