"""임신/수유, 소아, 고령 질문의 근거 고르기.

이 문장들은 원문에서 제목이나 목록 아래에 짧게 적혀 있어 문장만 떼면 뜻이 사라진다
("다음과 같은 사람은 이 약을 복용하지 말 것" 아래의 "3) 만3개월 미만의 영아"). 그래서 줄 단위로 읽으며
- 목록 항목은 바로 위 목록 제목과 함께
- '소아에 대한 투여' 같은 제목 아래의 글은 제목과 함께
- 나머지는 대상 단어가 든 문장만
고른다. 원문 글자는 바꾸지 않고 고른 줄만 이어 붙인다.
"""

import re

from app.services.chatbot.text_utils import TAG_PATTERNS, split_chunks, split_sentences
from app.services.chatbot.types import Intent

POPULATION_INTENTS: tuple[Intent, ...] = ("pregnancy", "child", "elderly")
SECTIONS = ("DOSAGE", "WARNING", "CAUTION")
MAX_CHARS = 250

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

# 점수: 복용 금지 목록 > 상의, 신중 목록 > 제목 아래 글 > 용법 > 그 밖의 문장
_SCORE_FORBID, _SCORE_CONSULT, _SCORE_TOPIC, _SCORE_DOSAGE, _SCORE_OTHER = 6.0, 5.0, 4.5, 4.0, 3.0
_DOSE_BONUS = 3.0
_MATCH_BONUS = 1.5


def _tagged(text: str, intent: Intent) -> bool:
    if intent == "child" and _BREASTFED.search(text) and not _CHILD_PATIENT.search(text):
        return False  # "모유로 이행되어 영아에서 …"는 수유부 이야기다
    return bool(TAG_PATTERNS[intent].search(text))


def _is_heading(line: str) -> bool:
    return len(line) <= _HEADING_CHARS and not line.endswith((".", ","))


def _tagged_sentences(line: str, intent: Intent) -> str:
    return " ".join(s for s in split_sentences(line) if _tagged(s, intent))


class _LinePicker:
    """섹션 원문을 한 줄씩 읽으며 지금 어느 목록이나 제목 아래인지 기억한다."""

    def __init__(self, intent: Intent, base: float) -> None:
        self.intent = intent
        self.base = base
        self.list_head = ""
        self.topic: list[str] = []
        self.out: list[tuple[str, float]] = []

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
        numbered = bool(_NUMBERED.match(line))
        if self._start(line, numbered):
            return
        if self.topic:
            self.topic.append(line)
        elif _tagged(line, self.intent):
            self._add_tagged(line, in_list=bool(self.list_head) and (numbered or _is_heading(line)))

    def _add_tagged(self, line: str, in_list: bool) -> None:
        if in_list:
            score = _SCORE_FORBID if _FORBID.search(self.list_head) else _SCORE_CONSULT
            body = line if len(line) <= MAX_CHARS else _tagged_sentences(line, self.intent)
            self.out.append((f"{self.list_head} {body}", score))
        else:
            chunks = split_chunks(_tagged_sentences(line, self.intent), MAX_CHARS)
            self.out.extend((c, self.base) for c in chunks)


def _pick_lines(text: str, intent: Intent, base: float) -> list[tuple[str, float]]:
    picker = _LinePicker(intent, base)
    for line in text.split("\n"):
        if line.strip():
            picker.feed(line.strip())
    picker.close_topic()
    return picker.out


def pick_population_lines(texts: dict[str, str], intent: Intent, question: str) -> list[tuple[str, str, float]]:
    """{섹션: 원문}에서 대상(임신/수유, 소아, 고령)에 맞는 근거를 [(섹션, 글, 점수)]로 돌려준다. 없으면 빈 목록."""
    out: list[tuple[str, str, float]] = []
    for sec in SECTIONS:
        base = _SCORE_DOSAGE if sec == "DOSAGE" else _SCORE_OTHER
        for text, score in _pick_lines(texts.get(sec) or "", intent, base):
            if sec == "DOSAGE" and _DOSE_QUESTION.search(question):
                score += _DOSE_BONUS
            if intent == "pregnancy" and any(rx.search(question) and rx.search(text) for rx in (_NURSING, _PREGNANT)):
                score += _MATCH_BONUS  # 수유를 물으면 임신보다 수유 문장을 먼저
            out.append((sec, text, score))
    return out
