"""근거 기반 답변 생성: LLM(구조화 출력) 우선, 실패·금지 표현 시 규칙 기반."""

import re
from typing import Any

from app.services.chatbot import llm
from app.services.chatbot.types import AnswerOut, ChatState, DrugInfo, Evidence, GeneratedAnswer, Intent
from app.services.chatbot.validate import DRIVING_LABELS, DRIVING_TYPES, has_forbidden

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
- 복용량·횟수·단위 숫자는 원문 그대로 쓰고 바꾸거나 계산하지 않는다.
- 응급 증상(호흡곤란, 의식저하, 심한 알레르기 반응 등)이 언급되면 즉시 119 또는 가까운 응급실을 안내한다.
- 사용자가 앞서 말한 운전 예정·시간대·증상이 있으면 summary 첫 문장에서 언급한다.
- summary는 1~2문장 결론, points는 사용자가 할 행동 0~3개(각 한 문장)로 쓴다.
- 근거로 쓴 문서는 [1], [2]처럼 번호로 표시한다.
- 한국어 존댓말, 쉬운 말로 쓴다. 마크다운 기호를 쓰지 않는다."""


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


def rule_answer(state: ChatState, drugs: list[DrugInfo], evidence: list[Evidence], intent: Intent) -> AnswerOut:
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
    points = [f"[{i}] {clip(e.text)}" for i, e in enumerate(evidence[:2], 1)]
    points.append("정확한 판단은 의사·약사와 상담하세요.")
    return AnswerOut(summary=summary, points=points[:MAX_POINTS])


async def generate(
    state: ChatState,
    drugs: list[DrugInfo],
    evidence: list[Evidence],
    question: str,
    history: list[dict[str, Any]],
    intent: Intent = "general",
) -> GeneratedAnswer:
    prompt = build_user_prompt(state, drugs, evidence, question)
    messages = [*history[-12:], {"role": "user", "content": prompt}]
    out = await llm.parse(CHAT_SYSTEM, prompt, AnswerOut, messages=messages, max_tokens=2000)
    if out is not None:
        points = out.points[:MAX_POINTS]
        if not any(has_forbidden(t) for t in [out.summary, *points]):
            return GeneratedAnswer(summary=out.summary, points=points, engine=llm.last_model or "llm")
    fallback = rule_answer(state, drugs, evidence, intent)
    return GeneratedAnswer(summary=fallback.summary, points=fallback.points, engine="rule")
