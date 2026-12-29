"""근거 기반 답변 생성: LLM(구조화 출력) 우선, LLM 실패나 결론의 금지 표현이면 규칙 기반."""

import logging
import re
from typing import Any

from app.services.chatbot import llm
from app.services.chatbot.text_utils import plain_text, split_sentences, without_repeats
from app.services.chatbot.types import AnswerOut, ChatState, DrugInfo, Evidence, GeneratedAnswer, Intent
from app.services.chatbot.validate import DRIVING_LABELS, DRIVING_TYPES, forbidden_match

log = logging.getLogger("pillcare.chatbot")

MAX_POINTS = 3
# 근거 종류 → LLM 입력·화면에 쓰는 한글 이름 (원문 섹션 + 정형 데이터)
SECTION_LABELS = {
    "EFFICACY": "효능",
    "DOSAGE": "복용법",
    "WARNING": "경고",
    "CAUTION": "주의사항",
    "INTERACTION": "상호작용",
    "SIDE_EFFECT": "부작용",
    "DOSAGE_RULE": "용법 규칙",
    "DOSAGE_GUIDE": "복용 안내",
    "SIDE_EFFECT_LIST": "부작용 목록",
    "ACTION": "처치 방법",
    "SYMPTOMS": "효능 증상",
}
POINT_CHARS = 120
# 원문의 복용 중지 문구 ('이 약의 복용을 즉각 중지하고 의사, 약사와 상의할 것')
_STOP_RE = re.compile(r"(복용|투여|사용)[을를]?\s*(즉각|즉시)?\s*중[지단]")
_CITE_RE = re.compile(r"\[(\d+)\]")
# 원문 문장 끝 ('~할 것.', '~한다.'). split_sentences는 '것.'에서 나누지 않아 따로 쓴다
_ORIGINAL_END_RE = re.compile(r"[것다음함요]\.(?=\s|$)")
_SENTENCE_END = re.compile(r"[다요]\.(?=\s|$)|\.\s")


def clip(text: str, limit: int = POINT_CHARS) -> str:
    """limit 이하로 자르되 숫자·단위 중간에서 자르지 않는다 (원문 수치 보존)."""
    if len(text) <= limit:
        return text
    window = text[:limit]
    ends = list(_SENTENCE_END.finditer(window))
    if ends and ends[-1].end() > limit // 2:
        out = window[: ends[-1].end()].rstrip()
    else:
        space = window.rfind(" ")
        out = window[:space] if space > 0 else window
        out = re.sub(r"[\d.,~～\-]+$", "", out).rstrip()
    return out + "…"


CHAT_SYSTEM = """너는 '운전해도 되약?' 서비스의 복약 상담 챗봇이다.
- [참고 문서]로 주어진 식약처 공식 문구(e약은요)만 근거로 답한다. 문서에 없는 내용은 '공식 자료에서 확인되지 않습니다'라고 말하고 의사·약사 상담을 권한다.
- 운전 관련 문구가 없는 약을 '운전해도 안전하다'고 말하지 않는다.
- [약 정보]의 운전주의 분류를 따른다: DW-01 운전 삼가, DW-02 졸음 주의, DW-03 집중 주의, DW-04 주의 없음(공식 자료에 운전 주의 문구가 없을 뿐, 안전하다는 뜻이 아님).
- 진단, 처방 변경, 복용 중단, 용량 변경을 지시하지 않는다.
  '복용을 중지', '복용하지 마세요', '드시지 마세요', '끊으세요' 같은 표현은 원문을 옮길 때도 쓰지 않는다.
  원문이 복용 중지를 말하면 '이런 증상이 나타나면 의사, 약사와 상의하세요'로, 함께 먹지 말라는 내용은
  '함께 드시기 전에 의사, 약사에게 확인하세요'로 쓴다. 이때 그 내용이 나온 문서 번호를 [n]으로 꼭 붙인다.
- 술만은 예외다. 원문이 약과 술을 함께 하지 말라거나 피하라고 하면 '확인하세요'로 약하게 바꾸지 말고,
  술 질문의 summary 첫 문장에 '이 약을 드시는 동안 술을 마시지 마세요 [n]'처럼 분명히 쓴다.
  약을 먹지 말라는 말이 아니라 술을 마시지 말라는 말로 쓰고, 이미 마신 경우는 '의사, 약사에게 확인하세요'로 쓴다.
  원문이 술에 대해 상의나 주의만 말하거나 많이 마시는 사람만 말하면 금지로 바꾸지 않고 원문만큼만 쓴다.
- '운전 가능', '운전해도 됩니다', '안전합니다'는 '운전 가능 여부'처럼 묻는 말로도 쓰지 않는다. '운전해도 될지'로 쓴다.
- '운전할 수 있습니다', '운전에 문제가 없습니다', '복용해도 됩니다', '함께 드실 수 있습니다', '괜찮습니다'처럼 허락하는 말을 쓰지 않는다.
  원문에 있는 내용이면 '식사와 관계없이 복용합니다'처럼 사실만 쓰고, 아니면 '의사, 약사에게 확인하세요'로 쓴다.
- 복용량·횟수·단위 숫자는 원문 그대로 쓰고 바꾸거나 계산하지 않는다.
- 응급 증상(호흡곤란, 의식저하, 심한 알레르기 반응 등)이 언급되면 즉시 119 또는 가까운 응급실을 안내한다.
- 사용자가 앞서 말한 운전 예정·시간대·증상이 있으면 summary 첫 문장에서 언급한다.
  없으면 '운전 일정은 없지만'처럼 없다는 말도 쓰지 않는다.
- summary는 1~2문장 결론, points는 사용자가 할 행동 0~3개(각 한 문장)로 쓴다.
- 짧게 쓴다. summary는 100자 안팎, points는 각 50자 안팎으로 쓰고 같은 내용을 되풀이하지 않는다.
  다만 [참고 문서]에 적힌 위험과 하지 말라는 내용은 짧게 쓰려고 빼지 않는다.
- 근거로 쓴 문서는 [1], [2]처럼 번호로 표시한다.
- 사용자에게 '참고 문서', '제공된 문서'라는 말을 쓰지 않는다. 근거가 없으면 '공식 자료에서 확인되지 않습니다'라고 쓴다.
- 한국어 존댓말, 쉬운 말로 쓴다. 마크다운 기호를 쓰지 않는다."""


def _stop_original(line: str, evidence: list[Evidence]) -> str | None:
    """'상의하세요' 문장이 인용한 문서에 복용 중지 원문이 있으면 그 문장을 한 줄로 돌려준다."""
    if "상의" not in line:
        return None
    for n in dict.fromkeys(int(x) for x in _CITE_RE.findall(line)):
        if not 1 <= n <= len(evidence):
            continue
        for sentence in split_sentences(evidence[n - 1].text):
            if m := _STOP_RE.search(sentence):
                return f"주의사항 원문 [{n}]: {_sentence_around(sentence, m.start(), m.end())}"
    return None


_LEAD_CHARS = 50  # 긴 문장에서 중지 문구 앞에 남길 글자 수


def _sentence_around(text: str, start: int, end: int) -> str:
    """text에서 start~end를 포함한 한 문장 ('~할 것.'까지). 길면 중지 문구가 빠지지 않게 앞을 줄인다."""
    before = [b.end() for b in _ORIGINAL_END_RE.finditer(text, 0, start)]
    after = _ORIGINAL_END_RE.search(text, end)
    s_start, s_end = (before[-1] if before else 0), (after.end() if after else len(text))
    sentence = text[s_start:s_end].strip()
    if len(sentence) <= POINT_CHARS:
        return sentence
    cut = max(s_start, start - _LEAD_CHARS)
    space = text.find(" ", cut, start)
    head = text[space + 1 if space >= 0 else cut : s_end].strip()
    return clip(("…" if cut > s_start else "") + head)


def with_stop_original(summary: str, points: list[str], evidence: list[Evidence]) -> list[str]:
    """LLM은 원문의 '복용을 중지'를 '의사, 약사와 상의하세요'로 바꿔 쓴다. 원래 뜻이 흐려지지 않게
    그 문장 바로 아래(결론이면 행동 안내 맨 앞)에 공식 원문을 한 줄 붙인다. 답 하나에 한 줄만."""
    if original := _stop_original(summary, evidence):
        return [original, *points]
    for i, p in enumerate(points):
        if original := _stop_original(p, evidence):
            return [*points[: i + 1], original, *points[i + 1 :]]
    return points


def to_answer_text(summary: str, points: list[str]) -> str:
    return "\n".join([summary, *(f"· {p}" for p in points)])


def build_user_prompt(state: ChatState, drugs: list[DrugInfo], evidence: list[Evidence], question: str) -> str:
    situation = []
    if state.symptoms:
        situation.append(f"- 증상: {', '.join(state.symptoms)}")
    if state.driving_planned:
        situation.append(f"- 운전 예정: 예 ({state.driving_time or '시간대 미상'})")
    drug_lines = [
        f"- {d.item_name}: 운전주의 분류 {d.driving_class or '없음'} ({DRIVING_TYPES.get(d.driving_class, '분석 전')}), "
        f"졸음 문구 {'있음' if d.has_drowsiness else '없음'}, "
        f"음주 문구 {'있음' if d.has_alcohol else '없음'}"
        for d in drugs
    ]
    docs = [
        f"[{i}] {e.item_name} / {SECTION_LABELS.get(e.section, e.section)}: {e.text}" for i, e in enumerate(evidence, 1)
    ]
    return "\n".join(
        [
            "[사용자 상황]",
            *(situation or ["- 알려진 정보 없음"]),
            "",
            "[약 정보]",
            *drug_lines,
            "",
            "[참고 문서]",
            *(docs or ["- 없음"]),
            "",
            "[질문]",
            question,
        ]
    )


def rule_answer(
    state: ChatState, drugs: list[DrugInfo], evidence: list[Evidence], intent: Intent, shown: tuple[str, ...] = ()
) -> AnswerOut:
    """shown은 화면이 운전주의 원문으로 따로 보여 주는 문장이다. 행동 안내에서 되풀이하지 않는다."""
    names = ", ".join(d.item_name for d in drugs) or "이 약"
    # 운전주의 분류(DW-01~03)가 있는 약만 분류 이름을 붙인다. DW-04(주의 없음)인데 원문에 졸음 단어만 있는 약은
    # '주의 없음' 이름표와 "주의사항이 있습니다"가 한 문장에 같이 나오지 않게 따로 말한다
    warned = [d for d in drugs if d.has_driving_warning]
    drowsy_only = [d for d in drugs if not d.has_driving_warning and d.has_drowsiness]
    if intent in ("driving", "drowsy", "dizzy") and (warned or drowsy_only):
        parts = []
        if warned:
            labeled = ", ".join(f"{d.item_name}({DRIVING_LABELS.get(d.driving_class, '')})" for d in warned)
            parts.append(f"⚠ {labeled}: 운전 관련 주의사항이 있습니다.")
        if drowsy_only:
            parts.append(
                f"{', '.join(d.item_name for d in drowsy_only)}: 운전 주의 문구는 없지만 공식 문서에 졸음 관련 내용이 있습니다."
            )
        if any(d.driving_class == "DW-01" for d in warned):
            parts.append("공식 자료에 운전을 피하라는 경고가 있으니 운전하지 마세요.")
        summary = " ".join(parts)
        if state.driving_planned:
            summary += (
                f" 앞서 {state.driving_time + ' ' if state.driving_time else ''}운전을 하신다고 말씀하셨는데요,"
                " 복용 전 의사 또는 약사와 상담하시기 바랍니다."
            )
    elif not evidence:
        summary = f"{names}의 공식 자료에서 관련 내용이 확인되지 않습니다."
    else:
        summary = f"{names}의 공식 문서에서 찾은 내용이에요."
    driving = intent in ("driving", "drowsy", "dizzy")
    # 운전 질문만 원문 블록과 겹치는 문장을 뺀다. 음주·음식 질문에서는 같은 문장이 그 질문의 답일 수 있다
    hidden = shown if driving else ()
    fresh = [(i, e) for i, e in enumerate(evidence, 1) if not any(e.text in s or s in e.text for s in hidden)]
    points = [f"[{i}] {clip(plain_text(e.text))}" for i, e in fresh[:2]]
    points.append("정확한 판단은 의사·약사와 상담하세요.")
    if shown and driving and (warned or drowsy_only):
        # 경고 원문은 '더보기'에 있으므로, 행동 안내에는 부작용 나열 대신 할 일을 적는다
        points = [
            "졸리거나 어지러우면 운전과 기계 조작을 하지 마세요.",
            "운전해야 한다면 먼저 의사·약사에게 확인하세요.",
        ]
    return AnswerOut(summary=summary, points=points[:MAX_POINTS])


async def generate(
    state: ChatState,
    drugs: list[DrugInfo],
    evidence: list[Evidence],
    question: str,
    history: list[dict[str, Any]],
    intent: Intent = "general",
    shown: tuple[str, ...] = (),
) -> GeneratedAnswer:
    prompt = build_user_prompt(state, drugs, evidence, question)
    messages = [*history[-12:], {"role": "user", "content": prompt}]
    out = await llm.parse(CHAT_SYSTEM, prompt, AnswerOut, messages=messages, max_tokens=2000)
    if out is not None:
        # 행동 안내(points)에 금지 표현이 있으면 그 문장만 빼고 LLM 답을 쓴다. 결론(summary)이 걸리면 규칙 기반으로 바꾼다
        points = []
        summary = plain_text(out.summary)
        for p in map(plain_text, out.points[:MAX_POINTS]):
            if hit := forbidden_match(p):
                log.warning("챗봇 답의 행동 안내 한 줄을 금지 표현으로 뺌 (%s)", hit)
            else:
                points.append(p)
        if hit := forbidden_match(summary):
            log.warning("챗봇 답의 결론이 금지 표현에 걸려 규칙 기반으로 바꿈 (%s)", hit)
        else:
            summary, points = without_repeats(summary, points)
            points = [plain_text(p) for p in with_stop_original(summary, points, evidence)]
            return GeneratedAnswer(summary=summary, points=points, engine=llm.last_model or "llm")
    fallback = rule_answer(state, drugs, evidence, intent, shown)
    return GeneratedAnswer(summary=fallback.summary, points=fallback.points, engine="rule")
