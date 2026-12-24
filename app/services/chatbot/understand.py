"""질문 이해: 증상·운전 예정·시간대·약 이름·의도 추출 (LLM 우선, 실패 시 규칙)."""

import re

from app.services.chatbot import llm
from app.services.chatbot.population import POPULATION_INTENTS
from app.services.chatbot.types import ChatState, Extraction, Intent

# 응급은 놓치지 않는 쪽이 먼저라 '얼굴이 부으면'처럼 가정한 말도 잡는다.
# 의식은 '의식하지 않고', '무의식중에'처럼 상태를 말하지 않는 표현만 뺀다
EMERGENCY_RE = re.compile(
    r"호흡곤란|숨[이을]?\s*(못|막|차)|기절|쓰러|경련|발작|아나필락시스|심한\s*두드러기"
    r"|(?<!무)의식(?!\s*(?:하|적|주)|[을를]?\s*(?:안|못)\s*하)|무의식\s*상태|정신[을이]?\s*(?:잃|못\s*차)"
    r"|숨\s*(쉬기|쉬는\s*게)?\s*[가이]?\s*(힘들|어렵|안\s*쉬)|가슴.*(아프|아파|통증|조여|조이)|흉통"
    # 손목, 발목, 목요일은 목이 붓는 것이 아니고, '막혀'의 '혀'도 뺀다
    r"|(?:입술|얼굴|(?<![가-힣])목(?!요일)|(?<![가-힣])혀|혓바닥).*(?:붓|부[었어은으웠])"
)

# 과다복용: 이미 먹었다는 말(_TAKEN)이 있고, 양이 분명히 많거나 실수라고 말한 때만 본다.
# '한꺼번에 먹어도 돼요?'는 아직 먹지 않은 질문이고, '두 알 먹었어요'는 정상 복용일 수 있다
_TAKEN = (
    r"(?<!\s안)(?<!\s안\s)(?<!못)(?<!못\s)"
    r"(?:먹었|먹은|먹어\s*[버서]|먹고\s*(?:말|토|속)|먹였|먹인|드셨|드신|복용했|복용한|복용하였|삼켰|삼킨|털어\s*넣)"
)
_PILL = r"(?:알|정|개|캡슐|포|봉지)"
# 한 번에 5알 이상
_MANY = (
    r"(?:(?<![\d.])(?:[5-9]|[1-9]\d+)|(?<![가-힣])(?:다섯|여섯|일곱|여덟|아홉|열(?:\s*[가-힣]{1,2})?|스무|스물[가-힣]{0,2}|수십))"
    rf"\s*{_PILL}"
)
# 양과 '먹었'이 이어진 말인지 본다. '10알 처방받아서 한 알 먹었어요'의 10알은 먹은 양이 아니다
_AMOUNT_TO_TAKEN = r"(?:\s|[을를이나씩]|정도|쯤|넘게|이상|한꺼번에|한\s*번에|실수로|모두|전부|통째로|다|약)*"
_MISTAKE = (
    r"(?:실수|잘못|착각|깜[빡박]|헷갈|(?:먹은|드신|복용한)\s*(?:줄|걸|거|것[을도]?)\s*(?:도\s*)?(?:모르|몰|잊|까먹))"
)
_EXTRA = rf"(?:(?:두|세|네|(?<!\d)[2-4])\s*(?:{_PILL}|번(?!\s*째))|(?<![가-힣])[또더](?![가-힣]))"
OVERDOSE_RE = re.compile(
    r"과다\s*복용|너무\s*많이\s*먹"
    rf"|많이\s*{_TAKEN}|한꺼번에[^.?!\n]{{0,15}}?{_TAKEN}"
    rf"|{_MANY}{_AMOUNT_TO_TAKEN}{_TAKEN}"
    rf"|(?:두|세|네|몇|\d)\s*배[^.?!\n]{{0,8}}?{_TAKEN}"
    rf"|(?:(?<![가-힣])(?:한|두|세)\s+|한|\d\s*)(?:통|판){_AMOUNT_TO_TAKEN}{_TAKEN}|통째로\s*(?:다\s*)?{_TAKEN}"
    rf"|{_MISTAKE}[^.?!\n]{{0,20}}?{_EXTRA}[^.?!\n]{{0,10}}?{_TAKEN}"
    rf"|{_EXTRA}[^.?!\n]{{0,8}}?{_MISTAKE}[^.?!\n]{{0,8}}?{_TAKEN}"
    rf"|{_EXTRA}\s*{_TAKEN}[^?!\n]{{0,10}}?(?:실수|착각)"
)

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
    "어지럼",
    "메스꺼",
]
_SYMPTOM_NORMAL = {
    "열이": "발열",
    "목이 아": "인후통",
    "어지러": "어지러움",
    "어지럼": "어지러움",
    "메스꺼": "메스꺼움",
}

DRIVING_RE = re.compile(r"운전|운행|차\s*몰|핸들")
_TIME_RULES = [
    ("새벽", re.compile(r"새벽")),
    ("야간", re.compile(r"밤|야간")),
    ("주간", re.compile(r"낮|아침|오전|오후|출근")),
]
# 운전 예정: 운전 단어만으로는 정하지 않는다. '운전할 때 주의할 점'은 일반 질문이고,
# 때('오늘 밤', '8시')나 계획('운전해야', '운전하는 중')을 말해야 예정으로 본다
_DRIVING_WHEN_RE = re.compile(r"오늘|내일|모레|이따|곧|아침|저녁|밤|낮(?![아은추게])|새벽|오전|오후|출근|퇴근|\d+\s*시")
_DRIVING_PLAN_RE = re.compile(
    r"(운전|운행)[을은]?\s*(해야|할\s*(거|예정|계획|일)|하려|하러|할게|합니다|하는데|하는\s*중|하고\s*(있|가)|중)"
    r"|(운전|운행)\s*(일|직|기사)|운전하면서|차를?\s*몰[고아]"
)
# '어지러움이 생기면', '어지러우면 어떻게'처럼 가정한 증상은 지금 겪는 증상이 아니다
_HYPOTHETICAL_AFTER_RE = re.compile(
    r"^[가-힣]{0,3}\s*(?:(?:생기|나|오|있|심하|느껴지)(?:으)?면|(?:우|하)면|(?:생길|날|올|느껴질)\s*때)"
)

INTENTS: list[tuple[Intent, re.Pattern[str]]] = [
    ("missed_dose", re.compile(r"놓쳤|잊었|깜빡|못\s*먹")),
    ("food", re.compile(r"자몽|우유|커피|주스|쥬스|음식|녹차")),
    ("driving", re.compile(r"운전|운행|기계\s*조작|차\s*몰|핸들")),
    ("drowsy", re.compile(r"졸[음려리릴린]|나른|잠")),
    ("dizzy", re.compile(r"어지[러럼]|현기증")),
    ("alcohol", re.compile(r"(?<![가-힣])술(?![폰파피])|음주|알코올|과음|(?<!정)맥주|(?<!국)소주|와인")),
    # 대상(임신/수유, 소아, 고령)은 복용법보다 먼저 본다: "아이는 얼마나 먹여요?"는 성인 용량이 아니라 소아 문장이 필요하다
    ("pregnancy", re.compile(r"임신|임부|임산부|수유|모유")),
    (
        "child",
        re.compile(
            r"(?<![가-힣])(?:아이|아기|애기|애|어린이|소아|유아|영아|신생아|청소년|초등학생|중학생)"
            r"(?=들|[가는은도한에의인랑]|용(?![가-힣]*(?:정|캡슐|시럽|액|산|과립))|\s|[?!.,]|$)"
            r"|(?<!\d)(?:\d|1[0-8])\s*(?:살|세(?![대트]))|\d+\s*개월\s*(?:된|아기|아이|아가)"
        ),
    ),
    (
        "elderly",
        re.compile(r"고령|(?<!티)노인|어르신|(?<!\d)(?:6[5-9]|[7-9]\d)\s*(?:살|세)|(?<!\d)[6-9]0\s*대|할머니|할아버지"),
    ),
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
- 운전 예정은 사용자가 운전할 때('오늘 밤', '내일 8시')나 계획('운전해야 해요', '운전하는 중')을 직접 말했을 때만 true다.
  '운전할 때 주의할 점이 있나요?', '운전해도 되나요?'처럼 일반적으로 묻는 질문은 운전 예정이 아니므로 비워 둔다.
- 증상은 사용자가 지금 겪고 있다고 말한 것만 넣는다. '어지러움이 생기면 어떻게 하나요?'처럼 가정한 증상은 넣지 않는다.
- 의약품 이름은 사용자가 쓴 그대로 옮긴다. '감기약'처럼 일반 명칭은 의약품 이름이 아니다.
- 약을 추천하거나 새로 떠올리지 않는다.
- 의도: driving(운전), drowsy(졸음), dizzy(어지러움), alcohol(음주), food(음식·음료 상호작용),
  missed_dose(복용을 놓침), dosage(복용법), interaction(다른 약과 함께), side_effect(부작용),
  pregnancy(임신/수유 중 복용), child(소아/청소년 복용), elderly(고령자 복용), general(그 외)
  임신/수유, 소아, 고령자의 복용을 물으면 용량을 묻더라도 dosage가 아니라 pregnancy, child, elderly로 한다.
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


def _current_symptom(q: str, symptom: str) -> bool:
    """질문에 나온 증상 가운데 가정('~하면', '~생길 때')이 아닌 것이 하나라도 있으면 True."""
    return any(not _HYPOTHETICAL_AFTER_RE.match(q[m.end() :]) for m in re.finditer(re.escape(symptom), q))


def is_driving_planned(q: str) -> bool:
    return bool(DRIVING_RE.search(q)) and bool(_DRIVING_WHEN_RE.search(q) or _DRIVING_PLAN_RE.search(q))


def rule_extract(question: str) -> Extraction:
    q = question.strip()
    symptoms = list(dict.fromkeys(_SYMPTOM_NORMAL.get(s, s) for s in SYMPTOMS if s in q and _current_symptom(q, s)))
    driving = bool(DRIVING_RE.search(q))
    planned = is_driving_planned(q)
    driving_time = next((label for label, rx in _TIME_RULES if rx.search(q)), None) if planned else None
    intent: Intent = next((name for name, rx in INTENTS if rx.search(q)), "general")
    drugs = _drug_mentions(q)
    choice = _choice_number(q)
    emergency = bool(EMERGENCY_RE.search(q) or OVERDOSE_RE.search(q))
    in_scope = bool(
        symptoms or drugs or driving or emergency or choice or intent != "general" or _IN_SCOPE_RE.search(q)
    )
    return Extraction(
        symptoms=symptoms,
        driving_planned=True if planned else None,
        driving_time=driving_time,  # type: ignore[arg-type]
        drug_mentions=drugs,
        intent=intent,
        is_emergency=emergency,
        is_in_scope=in_scope,
        choice_number=choice,
    )


# 앞 질문을 이어 묻는 말인지 볼 때 지우는 말. 약 이름과 이 말을 빼고 남는 것이 없으면 이어 묻는 말이다
_FOLLOWUP_WORDS = re.compile(
    r"그럼|그러면|그리고|혹시|[이그]\s*약|[이그]거|저는|제가|조금|좀|더|자세(?:히|하게)|쉽게|다시"
    r"|알려|설명|말(?:씀)?해|주세요|주실래요|줄래요?|줘요?|부탁(?:해요?|드려요|드립니다)|해\s*주"
    r"|왜|이유[가는]?|그런가요|그런\s*거예요|그래요?|정말|진짜|어때요?|어떤가요|괜찮(?:아요?|나요|을까요)"
    r"|(?:먹|복용\s*하)고\s*있(?:어요?|습니다|는데요?)|복용\s*중|먹는\s*중|먹어요|이에요|예요|입니다|인데요?|이랑|하고"
)
_FOLLOWUP_REST = re.compile(r"[\s?!.,~]|은|는|이|가|도|을|를|요|네|예|응")
_QUESTION_RE = re.compile(r"\?|[나까가래]요|돼요?|되나|뭐|무슨|무엇|어디|어떻|언제|얼마")


def is_followup(question: str, ex: Extraction, had_drugs: bool) -> bool:
    """앞 질문의 주제를 이어받을 질문인지. 새로운 내용을 물으면 False.
    True: '2번', '그럼 부루펜은요?', '더 자세히 알려줘' / False: '어디에 쓰는 약이에요?', '보관은 어떻게 해요?'"""
    if ex.choice_number is not None:
        return True
    if not had_drugs and ex.drug_mentions and not _QUESTION_RE.search(question):
        return True  # 약 이름을 되물은 뒤의 대답 ("타이레놀 먹으려고요")
    rest = question
    for name in ex.drug_mentions:
        rest = re.sub(re.escape(name), " ", rest, flags=re.IGNORECASE)
    return not _FOLLOWUP_REST.sub("", _FOLLOWUP_WORDS.sub(" ", rest))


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
    # LLM이 '아이는 얼마나 먹여요?'를 복용법으로 봐도 소아 문장을 찾게 한다
    population = rule.intent in POPULATION_INTENTS and ex.intent in ("general", "dosage")
    return ex.model_copy(
        update={
            "intent": rule.intent if population else ex.intent,
            # 질문에 운전 단어가 없으면 LLM이 운전 예정을 만들어 내지 않게 한다
            "driving_planned": ex.driving_planned if DRIVING_RE.search(question) else None,
            "driving_time": ex.driving_time if DRIVING_RE.search(question) else None,
            "is_emergency": ex.is_emergency or rule.is_emergency,
            "choice_number": rule.choice_number if rule.choice_number is not None else ex.choice_number,
            "is_in_scope": ex.is_in_scope or rule.choice_number is not None,
        }
    )
