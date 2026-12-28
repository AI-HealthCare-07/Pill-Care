"""챗봇 한 턴: 추출 → 상태 누적 → 약 특정 → 근거 검색 → 안전 검증 → 답변 생성."""

from typing import Any

from app.models.chat import SafetyFlag
from app.repositories.drug_repository import drug_summaries, get_drug_bundles
from app.services.chatbot.drug_lookup import find_candidates, guess_mentions
from app.services.chatbot.generate import generate, to_answer_text
from app.services.chatbot.population import POPULATION_INTENTS
from app.services.chatbot.retrieve import (
    caution_card,
    driving_caution_lines,
    driving_cautions,
    drug_info,
    mandatory_warnings,
    select_evidence,
)
from app.services.chatbot.state import merge
from app.services.chatbot.text_utils import TAG_PATTERNS, josa
from app.services.chatbot.types import (
    ChatState,
    DrivingCaution,
    DrugCandidate,
    Evidence,
    Extraction,
    Intent,
    TurnResult,
)
from app.services.chatbot.understand import OVERDOSE_RE, extract, is_followup, rule_extract
from app.services.chatbot.validate import (
    ASK_DRUG_ANSWER,
    EMERGENCY_ANSWER,
    OUT_OF_SCOPE_ANSWER,
    OVERDOSE_ANSWER,
    finalize,
    no_evidence_notices,
    required_notices,
)

DRIVING_INTENTS: set[Intent] = {"driving", "drowsy", "dizzy"}  # 운전 질문: 강조 카드(caution_card)를 붙인다

PRESETS: list[dict[str, Any]] = [
    {
        "button_number": 1,
        "preset_id": "Q1",
        "question_text": "이 약은 졸음을 유발하나요?",
        "intent": "drowsy",
        "voice_trigger_phrases": ["1번", "1번 선택", "첫 번째"],
    },
    {
        "button_number": 2,
        "preset_id": "Q2",
        "question_text": "운전할 때 주의할 사항이 있나요?",
        "intent": "driving",
        "voice_trigger_phrases": ["2번", "2번 선택", "두 번째"],
    },
    {
        "button_number": 3,
        "preset_id": "Q3",
        "question_text": "처방전에는 언제 먹으라고 적혀 있나요?",
        "intent": "dosage",
        "voice_trigger_phrases": ["3번", "3번 선택", "세 번째"],
    },
    {
        "button_number": 4,
        "preset_id": "Q4",
        "question_text": "어지러움이 생기면 어떻게 해야 하나요?",
        "intent": "dizzy",
        "voice_trigger_phrases": ["4번", "4번 선택", "네 번째"],
    },
]
_PRESET_INTENT: dict[str, Intent] = {p["preset_id"]: p["intent"] for p in PRESETS}
_PRESET_TEXT: dict[str, str] = {p["preset_id"]: p["question_text"] for p in PRESETS}

Q_DROWSY, Q_DRIVING, Q_DOSAGE, Q_DIZZY = (p["question_text"] for p in PRESETS)
Q_INTERACTION = "같이 먹으면 안 되는 약"
Q_MISSED = "복용 시간을 놓쳤어요"
FOLLOWUPS: dict[str, list[str]] = {
    "driving": [Q_DROWSY, Q_DIZZY],
    "drowsy": [Q_DRIVING, Q_DOSAGE],
    "dizzy": [Q_DRIVING, Q_DROWSY],
    "alcohol": [Q_DRIVING, Q_INTERACTION],
    "food": [Q_INTERACTION, Q_MISSED],
    "missed_dose": [Q_INTERACTION, Q_DIZZY],
    "dosage": [Q_MISSED, Q_DRIVING],
    "interaction": [Q_MISSED, Q_DRIVING],
    "side_effect": [Q_DRIVING, Q_DIZZY],
    "general": [Q_DROWSY, Q_DRIVING],
}
_ALERT_TAGS = ("driving", "drowsy", "dizzy")
MAX_EVIDENCE = 6


async def _selected(item_seqs: list[str]) -> list[DrugCandidate]:
    return [DrugCandidate(**r) for r in await drug_summaries(item_seqs)]


async def _fixed(
    text: str,
    state: ChatState,
    ex: Extraction,
    intent: Intent,
    *,
    safety_flag: SafetyFlag | None = None,
    in_scope: bool = True,
    candidates: list[DrugCandidate] | None = None,
    consult: bool = False,
) -> TurnResult:
    return TurnResult(
        answer=text,
        summary=text,
        points=[],
        selected_drugs=await _selected(state.item_seqs),
        state=state,
        extracted=ex,
        drug_candidates=candidates or [],
        safety_flag=safety_flag,
        is_within_scope=in_scope,
        medical_consult_recommended=consult,
        suggested_followups=[] if safety_flag else FOLLOWUPS.get(intent, FOLLOWUPS["general"]),
    )


def _add(seqs: list[str], seq: str) -> list[str]:
    return seqs if seq in seqs else [*seqs, seq]


async def _with_dictionary_names(question: str, ex: Extraction) -> Extraction:
    """'게보린 하루에 몇 번?'처럼 제형 접미사 없는 상표명은 약 이름 사전에서 직접 찾는다."""
    if ex.drug_mentions or ex.choice_number is not None:
        return ex
    guessed = await guess_mentions(question, skip=ex.symptoms)
    return ex.model_copy(update={"drug_mentions": guessed, "is_in_scope": True}) if guessed else ex


async def _resolve_drugs(
    state: ChatState, ex: Extraction, intent: Intent, asked: str
) -> tuple[ChatState, list[str], list[str], TurnResult | None]:
    """3. 이전 턴 후보 번호 선택, 4. 질문에 나온 약 특정.

    돌려주는 값: (상태, 이번 질문의 약, 찾지 못한 이름, 되물어야 하면 그 응답)
    """
    turn_drugs: list[str] = []
    mentions = list(ex.drug_mentions)
    if state.pending_candidates and ex.choice_number and 1 <= ex.choice_number <= len(state.pending_candidates):
        chosen = state.pending_candidates[ex.choice_number - 1]
        turn_drugs = [*state.pending_turn_drugs, chosen.item_seq]
        mentions = [*state.pending_mentions, *mentions]
        state = state.model_copy(
            update={
                "item_seqs": _add(state.item_seqs, chosen.item_seq),
                "pending_candidates": [],
                "pending_mentions": [],
                "pending_turn_drugs": [],
                "pending_question": "",
            }
        )

    not_found: list[str] = []
    for i, mention in enumerate(mentions):
        found = await find_candidates(mention)
        if not found:
            not_found.append(mention)
            continue
        if len(found) > 1:
            state = state.model_copy(
                update={
                    "pending_candidates": found,
                    "pending_mentions": mentions[i + 1 :],
                    "pending_turn_drugs": turn_drugs,
                    "pending_question": asked,
                }
            )
            lines = "\n".join(f"{n}. {c.item_name}" for n, c in enumerate(found, 1))
            quoted = f"'{mention}'"
            msg = f"{quoted}{josa(quoted, '과', '와')} 비슷한 이름의 약이 여러 개 있어요. 번호로 골라 주세요.\n{lines}"
            return state, turn_drugs, not_found, await _fixed(msg, state, ex, intent, candidates=found)
        state = state.model_copy(update={"item_seqs": _add(state.item_seqs, found[0].item_seq)})
        turn_drugs = _add(turn_drugs, found[0].item_seq)

    if not_found and not state.item_seqs:
        names = ", ".join(f"'{n}'" for n in not_found)
        msg = f"{names}{josa(names, '을', '를')} 식약처 자료에서 찾지 못했어요. 약 봉투나 포장에 적힌 정확한 이름을 알려주세요."
        return state, turn_drugs, not_found, await _fixed(msg, state, ex, intent)
    return state, turn_drugs, not_found, None


def _keep_every_drug(evidence: list[Evidence]) -> list[Evidence]:
    """근거를 앞에서부터 MAX_EVIDENCE개로 줄이되, 약마다 가장 앞선 근거 1개는 남긴다 (순서는 그대로).
    근거가 있는 약이 MAX_EVIDENCE개보다 많으면 약 수만큼 둔다. 빠진 약은 '공식 자료에 없음'으로 답하게 되기 때문이다."""
    first: dict[str, int] = {}
    for i, e in enumerate(evidence):
        first.setdefault(e.item_seq, i)
    others = [i for i in range(len(evidence)) if i not in first.values()]
    keep = [*first.values(), *others[: max(0, MAX_EVIDENCE - len(first))]]
    return [evidence[i] for i in sorted(keep)]


def _gather_evidence(bundles: list[dict[str, Any]], intent: Intent, question: str) -> list[Evidence]:
    found = [e for b in bundles for e in select_evidence(b, intent, question, k=4)]
    return _keep_every_drug(sorted(found, key=lambda e: e.score, reverse=True))


def _with_caution_evidence(
    cautions: list[DrivingCaution], evidence: list[Evidence], targets: list[str]
) -> list[Evidence]:
    """운전 질문이면 운전주의 근거 문장(화면 강조와 같은 문장)을 참고 문서 맨 앞에 둔다.
    분류 근거가 부작용 목록의 '졸음'뿐인 약도 LLM이 그 근거를 보고 답하게 한다 (화면과 답이 어긋나지 않게)."""
    first = [e for c in cautions if c.item_seq in targets for e in c.evidence]
    rest = [e for e in evidence if not any(e.text in f.text or f.text in e.text for f in first)]
    return _keep_every_drug(first + rest)


def _with_mandatory(mandatory: list[Evidence], evidence: list[Evidence], intent: Intent) -> list[Evidence]:
    """필수 경고를 먼저 두고 남은 자리를 검색 근거로 채운다.
    임신·소아·고령 근거는 여러 문장을 묶은 글이라, 경고가 들어 있어도 나머지 설명이 사라지지 않게 남긴다."""
    keep_longer = intent in POPULATION_INTENTS
    rest = [
        e for e in evidence if not any(e.text in m.text or (not keep_longer and m.text in e.text) for m in mandatory)
    ]
    return _keep_every_drug(mandatory + rest)


def _final_evidence(
    bundles: list[dict[str, Any]], cautions: list[DrivingCaution], targets: list[str], intent: Intent, asked: str
) -> list[Evidence]:
    """검색 근거에 운전주의 문장(운전 질문)이나 음주·상호작용·임신·소아·고령 필수 경고를 앞세운다."""
    evidence = _gather_evidence(bundles, intent, asked)
    if intent in DRIVING_INTENTS:
        return _with_caution_evidence(cautions, evidence, targets)
    mandatory = [e for b in bundles for e in mandatory_warnings(b, intent, asked)]
    return _with_mandatory(mandatory, evidence, intent) if mandatory else evidence


def _with_prescribed(
    summary: str, intent: Intent, targets: list[str], prescribed: dict[str, tuple[str, str]] | None
) -> str:
    """[백엔드 머지] 복용법 질문은 사용자가 확인한 처방 복용법을 먼저 보여준다 (가이드에 연결된 대화일 때)."""
    if intent != "dosage" or not prescribed:
        return summary
    lines = [f"- {prescribed[s][0]}: {prescribed[s][1]}" for s in targets if s in prescribed]
    if not lines:
        return summary
    return "\n".join(["처방전(직접 확인한 내용) 기준:", *lines, "", "공식 허가 용법:", summary])


def _asked_question(state: ChatState, ex: Extraction, question: str) -> str:
    """후보 번호를 고른 답('1번')이면 번호를 묻기 전 질문을 앞에 붙인다. '1번'만으로는 근거를 찾을 수 없다."""
    picked = ex.choice_number and 1 <= ex.choice_number <= len(state.pending_candidates)
    return f"{state.pending_question}\n{question}" if picked and state.pending_question else question


def _resolve_intent(state: ChatState, ex: Extraction, question: str, had_drugs: bool) -> tuple[ChatState, Intent]:
    """이번 질문의 주제. 약은 계속 기억하지만 주제는 이어 묻는 말일 때만 앞 질문에서 이어받는다.
    운전 질문 뒤의 '어디에 쓰는 약이에요?'를 운전 질문으로 보면 근거를 찾지 못한다."""
    intent: Intent = ex.intent
    if intent == "general" and state.last_intent and is_followup(question, ex, had_drugs):
        intent = state.last_intent
    return (state.model_copy(update={"last_intent": intent}) if ex.is_in_scope else state), intent


async def answer_turn(
    state: ChatState,
    history: list[dict[str, Any]],
    question: str,
    preset_id: str | None = None,
    selected_item_seqs: list[str] | None = None,
    prescribed: dict[str, tuple[str, str]] | None = None,
) -> TurnResult:
    had_drugs = bool(state.item_seqs)
    if selected_item_seqs is not None:
        state = state.model_copy(update={"item_seqs": list(dict.fromkeys(selected_item_seqs))})

    # 1. 추출 → 상태 누적
    # 추천 질문 버튼은 문구와 의도가 정해져 있어 LLM 분석을 생략한다 (답이 약 1초 빨라진다).
    # 문구가 조금이라도 다르면 증상이나 응급 상황을 말했을 수 있으므로 반드시 LLM으로 분석한다
    is_button = preset_id is not None and question.strip() == _PRESET_TEXT.get(preset_id)
    ex = await _with_dictionary_names(question, rule_extract(question) if is_button else await extract(question, state))
    if preset_id in _PRESET_INTENT:
        # 추천 질문 버튼은 정해진 문구라 사용자의 운전 예정이나 증상을 말한 것이 아니다
        ex = ex.model_copy(
            update={"intent": _PRESET_INTENT[preset_id], "driving_planned": None, "driving_time": None, "symptoms": []}
        )
    state = merge(state, ex)
    state, intent = _resolve_intent(state, ex, question, had_drugs)

    # 2. 응급·과다복용
    if OVERDOSE_RE.search(question):
        return await _fixed(OVERDOSE_ANSWER, state, ex, intent, safety_flag=SafetyFlag.ESCALATED, consult=True)
    if ex.is_emergency:
        return await _fixed(EMERGENCY_ANSWER, state, ex, intent, safety_flag=SafetyFlag.ESCALATED, consult=True)

    asked = _asked_question(state, ex, question)
    state, turn_drugs, not_found, early = await _resolve_drugs(state, ex, intent, asked)
    if early is not None:
        return early

    # 5. 범위 밖 / 6. 약 없음
    # 상담할 약을 골라 둔 상태면 '날씨 어때?' 같은 질문도 답을 만들고 약 안내를 붙였다.
    # 약이 있어도 LLM과 규칙 둘 다 범위 밖이라고 보면 거절한다 (한쪽만이면 답한다: 약 질문을 잘못 막지 않게)
    out_of_scope = not ex.is_in_scope and (not state.item_seqs or not rule_extract(question).is_in_scope)
    if out_of_scope:
        return await _fixed(OUT_OF_SCOPE_ANSWER, state, ex, intent, safety_flag=SafetyFlag.REFUSED, in_scope=False)
    if not state.item_seqs:
        return await _fixed(ASK_DRUG_ANSWER, state, ex, intent)

    # 7. 근거 검색 (운전주의 문장은 이번 질문 약이 아니어도 상담 중인 모든 약에서 찾아 맨 앞에 둔다)
    targets = turn_drugs or state.item_seqs
    bundles = await get_drug_bundles(targets)
    all_bundles = bundles if set(targets) == set(state.item_seqs) else await get_drug_bundles(state.item_seqs)
    cautions = [c for b in all_bundles if (c := driving_cautions(b)) is not None]
    evidence = _final_evidence(bundles, cautions, targets, intent, asked)

    # 8. 생성 → 안전 고지
    infos = [drug_info(b) for b in bundles]
    shown = tuple(e.text for c in cautions for e in c.evidence)
    gen = await generate(state, infos, evidence, asked, history, intent=intent, shown=shown)
    notices = required_notices(infos, intent) + no_evidence_notices(infos, intent, {e.item_seq for e in evidence})
    if not_found:
        names = ", ".join(f"'{n}'" for n in not_found)
        notices.append(f"{names}{josa(names, '은', '는')} 식약처 자료에서 찾지 못해 이번 답변에서 제외했어요.")
    summary = finalize(gen.summary, notices)
    summary = _with_prescribed(summary, intent, targets, prescribed)

    # 9. 안전 플래그
    alert = any(TAG_PATTERNS[t].search(e.text) for e in evidence for t in _ALERT_TAGS)
    # 결론·행동 안내를 먼저, 운전주의 원문은 뒤에 (화면은 분류 이름표를 위에 두고 원문은 '더보기'로 접는다)
    answer = "\n".join([to_answer_text(summary, gen.points), *driving_caution_lines(cautions)])
    return TurnResult(
        answer=answer,
        summary=summary,
        points=gen.points,
        selected_drugs=await _selected(state.item_seqs),
        state=state,
        extracted=ex,
        # 답변 속 [n] 번호가 어긋나지 않게 운전주의 근거는 뒤에 붙인다 (답변에서는 끝에 원문 줄로)
        evidence=evidence + [e for c in cautions for e in c.evidence if e.text not in {x.text for x in evidence}],
        safety_flag=SafetyFlag.ESCALATED if alert else None,
        is_within_scope=True,
        medical_consult_recommended=True,
        suggested_followups=FOLLOWUPS.get(intent, FOLLOWUPS["general"]),
        engine=gen.engine,
        driving_cautions=cautions,
        caution_card=caution_card(cautions, answer) if intent in DRIVING_INTENTS else None,
    )
