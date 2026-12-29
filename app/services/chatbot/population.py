"""임신/수유, 소아, 고령 질문의 근거 고르기.

이 문장들은 원문에서 제목이나 목록 아래에 짧게 적혀 있어 문장만 떼면 뜻이 사라진다
("다음과 같은 사람은 이 약을 복용하지 말 것" 아래의 "3) 만3개월 미만의 영아"). 그래서 줄 단위로 읽으며
- 목록 항목은 바로 위 목록 제목과 함께
- '소아에 대한 투여' 같은 제목 아래의 글은 제목과 함께
- 나머지는 대상 단어가 든 문장만
고른다. 원문 글자는 바꾸지 않고 고른 줄만 이어 붙인다.
"""

import re

from app.services.chatbot.text_utils import TAG_PATTERNS, space_glued, split_chunks, split_sentences
from app.services.chatbot.types import Intent

POPULATION_INTENTS: tuple[Intent, ...] = ("pregnancy", "child", "elderly")
SECTIONS = ("DOSAGE", "WARNING", "CAUTION")
MAX_CHARS = 250
_MAX_WARNING_CHARS = 500

_NUMBERED = re.compile(r"^\s*(?:\(?\d+\)|\(?[가-하]\)|[①-⑳]|[-•∙·ㆍ▪])")
# "다음과 같은 사람은 이 약을 복용하지 말 것", "다음 환자에는 신중히 투여할 것"
_LIST_HEAD = re.compile(r"다음.{0,40}(?:사람|환자|경우|여성|대상)")
_FORBID = re.compile(r"말\s*것|않는다|않습니다|마십시오|금기|금지")
_TOPIC_END = re.compile(r"(?:투여|사용|복용|주의)\s*$")
_HEADING_CHARS = 45
_LIST_HEAD_CHARS = 120
_DOSE_QUESTION = re.compile(r"얼마|몇\s*(?:번|알|정|회|mg|ml)|용량|용법|나눠|줄여")
_NURSING = re.compile(r"수유|모유|젖")
_PREGNANT = re.compile(r"임신|임부|임산부|태아")

_BREASTFED = re.compile(r"모유|수유")
_CHILD_PATIENT = re.compile(r"소아|어린이|청소년|세\s*(?:미만|이하)")

# 용법에 먹을 수 있는 나이만 적힌 줄 ("만 12세 이상 및 성인: 1회 1정"). '소아'라는 말이 없어도 아이 질문의 답이다
_FROM_AGE = re.compile(r"(?<![\d.])([1-9]|1\d)\s*세\s*(?:이상|부터|[~∼～〜])")
_ADULT = re.compile(r"성인|어른")

# 용량이 적힌 줄. 짧고 마침표가 없어도("1회 1정, 1일 3회") 제목이 아니다
_DOSE = re.compile(r"\d\s*(?:회|정|캡슐|포|방울|매|병|m[gL]|㎎|㎖|밀리|그램|g(?![a-z]))", re.IGNORECASE)
_OTHER_GROUP = re.compile(r"^\W*(?:\d+\W+)?(?:성인|어른|노인|고령)|^[^:：]{0,40}(?:성인|어른)[^:：]{0,20}[:：]")
# 줄 앞의 항목 번호. 종류("1.", "1)", "(1)", "가.", "①", "○")와 순서로 다음 항목이 시작됐는지 안다
_MARKER = re.compile(r"^\s*(?:(\(?)(\d+|[가-하])([.)])(?!\d)|([①-⑳])|([○●◦•∙·ㆍ▪*\-]|o(?=\s*[가-힣])))")

# 점수: 복용 금지 목록 > 상의, 신중 목록 > 제목 아래 글 > 용법 > 나이만 적힌 용법 > 그 밖의 문장
_SCORE_FORBID, _SCORE_CONSULT, _SCORE_TOPIC, _SCORE_DOSAGE, _SCORE_OTHER = 6.0, 5.0, 4.5, 4.0, 3.0
_SCORE_FROM_AGE = 3.5
_DOSE_BONUS = 3.0
_MATCH_BONUS = 1.5

# 필수 경고: 이 대상에게 쓰지 말라는 문장(_BAN)과 상의·신중 문장(_CONSULT).
# '투여하지 않은 환자', '영향을 미치지 않는다'는 경고가 아니라서, 쓰는 동사에 붙은 '하지 말라'는 말끝만 본다
_BAN = re.compile(
    r"(?:투여|복용|사용|섭취|수유|먹이|먹)\s*(?:를|을)?\s*(?:하)?지\s*(?:말|마[십세시]|않는다|않습니다|않아야|않도록|않는\s*것)"
    r"|(?:투여|복용|사용|수유)\S{0,4}\s*(?:안\s*[된됩되]|아니\s*[된됩되])"
    r"|(?:투여|복용|사용|수유)\S{0,2}\s*(?:피한다|피해야|피하여야|피하십|피하세|피하는\s*것|금한다)"
    r"|금기|금지|권장(?:되지|하지)\s*않"
)
# "12세 이상의", "증상의", "임상의"의 "상의"는 빼고, 붙여 쓴 "의사와상의"는 잡는다
_CONSULT = re.compile(
    r"(?:(?<![가-힣])|(?<=[와과게께]))상의|상담|신중|확립되(?:어\s*있)?지\s*않"
    r"|유익성이.{0,30}위험.{0,12}(?:상회|크|클)"  # "치료상의 유익성이 위험성을 상회하는 경우에만 투여한다"
)
# 임신 확인 뒤나 수유 중의 '중단한다'는 금지 다음으로 중요하지만, 소아·고령에서는 대개 부작용이 생겼을 때의 조치다
_STOP = re.compile(r"(?:투여|복용|사용|수유)\S{0,2}\s*중단(?:한다|해야|하여야|하십)")
# "1일 75 mg/kg을 초과하여", "최대 용량으로 투여하지 않는다"는 용량 상한이라 금지보다 뒤에 둔다
_LIMIT = re.compile(r"초과|최대\s*용량|권장\s*용량\s*이상|(?:mg|밀리그램|IU)\S*\s*이상\S*\s*투여")
# 경고처럼 보이지만 이 대상에게 쓰지 말라는 말이 아닌 문장 (용량 조절 안내, 주사 앰플 취급 안내)
_NOT_WARNING = re.compile(r"용량\s*조[절정]\S*\s*(?:권장|필요)|유리\s*파편")
_REFERENCE = re.compile(r"\([^()]*(?:참조|참고|대한\s*투여)[^()]*\)?")  # "(6. 임부, 고령자에 대한 투여 참조)"
_NURSING_BAN = re.compile(r"수유\S{0,2}\s*(?:권장|중단|피|금|하지)")
_EXCEPTION = re.compile(r"^(?:다만|단)[\s,]")
RANK_BAN, RANK_STOP, RANK_CONSULT = 0, 1, 2


def _tagged(text: str, intent: Intent) -> bool:
    if intent == "child" and _BREASTFED.search(text) and not _CHILD_PATIENT.search(text):
        return False  # "모유로 이행되어 영아에서 …"는 수유부 이야기다
    return bool(TAG_PATTERNS[intent].search(text))


def _warning_rank(text: str, intent: Intent) -> int | None:
    if _NOT_WARNING.search(text) or (intent == "child" and _NURSING_BAN.search(text)):
        return None
    if _BAN.search(text):
        return RANK_CONSULT if _LIMIT.search(text) else RANK_BAN
    if intent == "pregnancy" and _STOP.search(text):
        return RANK_STOP
    return RANK_CONSULT if _CONSULT.search(text) else None


def is_only_from_age(section: str, text: str) -> bool:
    """용법에서 먹을 수 있는 나이만 보고 고른 줄인지 ('소아' 같은 말이 없음)."""
    return section == "DOSAGE" and bool(_FROM_AGE.search(text)) and not _tagged(text, "child")


def is_adult_only(text: str) -> bool:
    """어른에게만 해당하는 용법인지 ("18세 이상", "성인 (17세 이상)"). 나이가 여럿이면 가장 낮은 나이로 본다."""
    ages = [int(age) for age in _FROM_AGE.findall(text)]
    return bool(ages) and min(ages) >= (17 if _ADULT.search(text) else 18)


def _is_about(text: str, intent: Intent) -> bool:
    """다른 항을 가리키는 괄호를 빼고도 이 대상 이야기인지."""
    return _tagged(_REFERENCE.sub("", text), intent)


def _sentences_with_exception(line: str) -> list[str]:
    """문장으로 나누되 "다만, 꼭 필요한 경우 …" 같은 예외는 앞 문장에 붙여 둔다 (떼면 경고의 뜻이 달라진다)."""
    out: list[str] = []
    for s in split_sentences(space_glued(line)):
        if out and _EXCEPTION.match(s):
            out[-1] = f"{out[-1]} {s}"
        else:
            out.append(s)
    return out


def _is_heading(line: str) -> bool:
    return len(line) <= _HEADING_CHARS and not line.endswith((".", ","))


def _is_age_heading(line: str) -> bool:
    """나이만 적히고 용량은 다음 줄에 있는 용법 제목인지 ("만 12세 이상 소아 및 성인:")."""
    return _is_heading(line) and "|" not in line and not _DOSE.search(line)


def _continues_dose(line: str) -> bool:
    """나이 제목 아래에 이어지는 용량 설명인지. 다른 대상, 다음 제목, 표의 줄이 나오면 끝난다."""
    if "|" in line or _OTHER_GROUP.search(line) or _FROM_AGE.search(line):
        return False
    if any(_tagged(line, intent) for intent in POPULATION_INTENTS):
        return False
    return bool(_DOSE.search(line)) or not _is_heading(line)


def _marker(line: str) -> tuple[str, bool] | None:
    """(번호 종류, 첫 항목인지). 번호가 없으면 None."""
    m = _MARKER.match(line)
    if m is None:
        return None
    if m[5]:
        return "bullet", True
    if m[4]:
        return "circled", m[4] == "①"
    return f"{m[1]}{'1' if m[2].isdigit() else '가'}{m[3]}", m[2] in ("1", "가")


def _tagged_sentences(line: str, intent: Intent) -> str:
    return " ".join(s for s in split_sentences(line) if _tagged(s, intent))


class _LinePicker:
    """섹션 원문을 한 줄씩 읽으며 지금 어느 목록이나 제목 아래인지 기억한다."""

    def __init__(self, intent: Intent, base: float) -> None:
        self.intent = intent
        self.base = base
        self.reads_from_age = intent == "child" and base == _SCORE_DOSAGE  # 다른 항목의 나이는 대개 임상시험 대상이다
        self.list_head = ""
        self.topic: list[str] = []
        self.age_head: int | None = None  # 용량을 이어 붙일 나이 제목의 out 위치
        self.age_mark = ""  # 그 제목의 항목 번호 종류
        self.age_marks: set[str] = set()  # 그 제목 아래에서 시작한 항목 번호의 종류
        self.out: list[tuple[str, float]] = []
        self.warnings: list[tuple[str, int]] = []

    def close_topic(self) -> None:
        if len(self.topic) > 1:  # 제목만 있고 내용이 없으면 버린다
            for i, chunk in enumerate(split_chunks("\n".join(self.topic), MAX_CHARS)):
                self.out.append((chunk, max(_SCORE_TOPIC - i * 0.3, _SCORE_OTHER)))
        self.topic = []

    def _start(self, line: str, numbered: bool) -> bool:
        """제목 줄이면 지금 위치를 바꾸고 True."""
        heading, tagged = _is_heading(line), _tagged(line, self.intent)
        is_topic = heading and tagged and bool(_TOPIC_END.search(line))
        # "다음 환자에게는 신중히 투여할 것 : 임산부"처럼 한 줄에 다 적힌 것은 제목이 아니라 내용이다
        is_list = (
            not numbered
            and not (tagged and ":" in line)
            and len(line) <= _LIST_HEAD_CHARS
            and bool(_LIST_HEAD.search(line))
        )
        if not (is_topic or is_list or (heading and not tagged and not numbered)):
            return False
        self.close_topic()
        self.topic = [line] if is_topic else []
        self.list_head = line if is_list and not is_topic else ""
        return True

    def feed(self, line: str) -> None:
        self._extend_age_heading(line)
        self._pick(line)
        if self.reads_from_age and _is_age_heading(line) and self.out and self.out[-1][0] == line:
            self.age_head = len(self.out) - 1
            self.age_marks = set()
            mark = _marker(line)
            self.age_mark = mark[0] if mark else ""

    def _is_next_section(self, line: str) -> bool:
        """ "2. 소아" 다음의 "3. 분만시 통증"처럼 나이 제목이 끝나고 다른 항목이 시작됐는지."""
        mark = _marker(line)
        if mark is None:
            return False
        kind, first = mark
        if kind == self.age_mark or (kind not in self.age_marks and not first):
            return True
        self.age_marks.add(kind)
        return False

    def _extend_age_heading(self, line: str) -> None:
        """용량 줄에는 '소아'라는 말이 없어 따로 뽑히지 않으므로, 앞의 나이 제목에 붙인다."""
        if self.age_head is None:
            return
        text, score = self.out[self.age_head]
        added = 0
        sentences = split_sentences(line) if _continues_dose(line) and not self._is_next_section(line) else []
        for s in sentences:
            if len(text) + 1 + len(s) > MAX_CHARS:
                break
            text, added = f"{text} {s}", added + 1
        self.out[self.age_head] = (text, score)
        if not sentences or added < len(sentences):
            self.age_head = None

    def _pick(self, line: str) -> None:
        numbered = bool(_NUMBERED.match(line))
        started = self._start(line, numbered)
        # "만 15세 이상 : 1회 2정"은 짧아서 제목으로 보이지만 내용이다
        if self.reads_from_age and not self.topic and not _tagged(line, self.intent):
            sentences = " ".join(s for s in split_sentences(line) if _FROM_AGE.search(s))
            self.out.extend((c, _SCORE_FROM_AGE) for c in split_chunks(sentences, MAX_CHARS))
        if started:
            return
        in_list = bool(self.list_head) and (numbered or _is_heading(line))
        self._add_warnings(line, in_list)
        if self.topic:
            self.topic.append(line)
        elif _tagged(line, self.intent):
            self._add_tagged(line, in_list)

    def _add_warnings(self, line: str, in_list: bool) -> None:
        # "8) 말초 신경병증: 60세 이상은 …"처럼 설명에만 나이가 나오는 항목은 이 대상에 대한 금지가 아니다
        if in_list and len(line) <= MAX_CHARS and _is_about(line.split(":")[0], self.intent):
            text = f"{self.list_head} {line}"
            rank = _warning_rank(text, self.intent)
            if rank is not None:
                self.warnings.append((text, rank))
                return
        for s in _sentences_with_exception(line):
            rank = _warning_rank(s, self.intent)
            if rank is None or len(s) > _MAX_WARNING_CHARS:
                continue
            if _is_about(s, self.intent):
                self.warnings.append((s, rank))
            elif self.topic and not any(_tagged(s, other) for other in POPULATION_INTENTS):
                # 제목을 떼면 누구 이야기인지 알 수 없는 문장 ("임부에 대한 투여" 아래의 "투여하지 않는다.")
                self.warnings.append((f"{self.topic[0]} {s}", rank))

    def _add_tagged(self, line: str, in_list: bool) -> None:
        if in_list:
            score = _SCORE_FORBID if _FORBID.search(self.list_head) else _SCORE_CONSULT
            body = line if len(line) <= MAX_CHARS else _tagged_sentences(line, self.intent)
            self.out.append((f"{self.list_head} {body}", score))
        else:
            chunks = split_chunks(_tagged_sentences(line, self.intent), MAX_CHARS)
            self.out.extend((c, self.base) for c in chunks)


def _read(text: str, intent: Intent, base: float) -> _LinePicker:
    picker = _LinePicker(intent, base)
    for line in text.split("\n"):
        if line.strip():
            picker.feed(line.strip())
    picker.close_topic()
    return picker


def pick_population_lines(texts: dict[str, str], intent: Intent, question: str) -> list[tuple[str, str, float]]:
    """{섹션: 원문}에서 대상(임신/수유, 소아, 고령)에 맞는 근거를 [(섹션, 글, 점수)]로 돌려준다. 없으면 빈 목록."""
    out: list[tuple[str, str, float]] = []
    for sec in SECTIONS:
        base = _SCORE_DOSAGE if sec == "DOSAGE" else _SCORE_OTHER
        for text, score in _read(texts.get(sec) or "", intent, base).out:
            if sec == "DOSAGE" and _DOSE_QUESTION.search(question):
                score += _DOSE_BONUS
            if intent == "pregnancy" and any(rx.search(question) and rx.search(text) for rx in (_NURSING, _PREGNANT)):
                score += _MATCH_BONUS  # 수유를 물으면 임신보다 수유 문장을 먼저
            out.append((sec, text, score))
    return out


def pick_population_warnings(texts: dict[str, str], intent: Intent, question: str) -> list[tuple[str, str]]:
    """대상(임신/수유, 소아, 고령)에게 쓰지 말라거나 상의하라는 문장을 [(섹션, 글)]로 돌려준다. 금지 문장이 먼저다."""
    found = [
        (rank, sec, text)
        for sec in SECTIONS
        for text, rank in _read(texts.get(sec) or "", intent, _SCORE_OTHER).warnings
        if not _off_topic(text, intent, question)
    ]
    found.sort(key=lambda f: f[0])  # 안정 정렬: 순위가 같으면 섹션·원문 순서 그대로
    return [(sec, text) for _, sec, text in found]


def _off_topic(text: str, intent: Intent, question: str) -> bool:
    """임신만 물었는데 수유 이야기만 있는 문장, 또는 그 반대."""
    if intent != "pregnancy":
        return False
    asked = [rx for rx in (_NURSING, _PREGNANT) if rx.search(question)]
    return bool(asked) and not any(rx.search(text) for rx in asked)
