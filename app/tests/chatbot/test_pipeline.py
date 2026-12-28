from unittest.mock import AsyncMock

from tortoise.contrib.test import TestCase

from app.models.chat import SafetyFlag
from app.services.chatbot import llm
from app.services.chatbot.pipeline import MAX_EVIDENCE, _keep_every_drug, _with_caution_evidence, answer_turn
from app.services.chatbot.types import ChatState, DrivingCaution, Evidence, Extraction
from app.services.chatbot.validate import (
    ASK_DRUG_ANSWER,
    EMERGENCY_ANSWER,
    NO_DRIVING_TEXT_NOTICE,
    NO_EVIDENCE_NOTICE,
    OUT_OF_SCOPE_ANSWER,
    OVERDOSE_ANSWER,
)
from app.tests.chatbot.seed import A, B, C, E, seed_drugs


def _evidence(seq: str, n: int, score: float = 1.0) -> Evidence:
    return Evidence(item_seq=seq, item_name=seq, section="CAUTION", text=f"{seq} 문장 {n}", score=score)


def test_every_drug_keeps_evidence_when_many_drugs():
    # 약이 4개 이상이면 마지막 자리를 서로 덮어써서 근거가 없는 약이 생기던 문제
    for count in (4, 6, 8):
        seqs = [f"약{i}" for i in range(count)]
        out = _keep_every_drug([_evidence(s, n) for s in seqs for n in range(4)])
        assert {e.item_seq for e in out} == set(seqs) and len(out) == max(MAX_EVIDENCE, count)


def test_few_drugs_keep_top_evidence_in_order():
    found = [_evidence("가", n) for n in range(4)] + [_evidence("나", n) for n in range(4)]
    assert _keep_every_drug(found) == found[:MAX_EVIDENCE]


def test_every_drug_keeps_caution_sentence_when_many_drugs():
    seqs = [f"약{i}" for i in range(5)]
    cautions = [
        DrivingCaution(
            item_seq=s,
            item_name=s,
            driving_class="DW-02",
            driving_label="",
            evidence=[_evidence(s, 1), _evidence(s, 2)],
        )
        for s in seqs
    ]
    out = _with_caution_evidence(cautions, [_evidence("주의 없음 약", 1)], [*seqs, "주의 없음 약"])
    assert {e.item_seq for e in out} == {*seqs, "주의 없음 약"}


class TestPipeline(TestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        await seed_drugs()
        self._orig_parse = llm.parse
        llm.parse = AsyncMock(return_value=None)  # 규칙 경로로 고정

    async def asyncTearDown(self):
        llm.parse = self._orig_parse
        await super().asyncTearDown()

    async def test_figure2_two_turns(self):
        r1 = await answer_turn(ChatState(), [], "오늘 밤에 운전해야 하는데 콧물이 계속 나요.")
        assert r1.summary == ASK_DRUG_ANSWER and r1.points == []
        assert r1.state.driving_time == "야간" and r1.state.symptoms == ["콧물"]
        r2 = await answer_turn(r1.state, [], "테스트코감정인데, 먹으면 졸릴까요?")
        assert r2.state.item_seqs == [A]
        assert "졸음" in r2.summary and "야간 운전" in r2.summary
        assert r2.safety_flag == SafetyFlag.ESCALATED and r2.evidence
        assert r2.selected_drugs[0].item_seq == A
        # 답변은 요약으로 시작하고 운전주의 원문은 마지막 줄
        assert r2.answer.startswith(r2.summary)
        assert (
            r2.answer.split("\n")[-1]
            == "[운전주의] 테스트코감정(클로르페니라민말레산염): 이 약은 졸음을 유발할 수 있으므로 자동차 운전 등 위험한 기계조작을 하지 마십시오."
        )
        assert [c.item_seq for c in r2.driving_cautions] == [A]

    async def test_multiple_candidates_then_choice(self):
        r1 = await answer_turn(ChatState(), [], "테스트코감 먹으면 졸려요?")
        assert [c.item_seq for c in r1.drug_candidates] == [A, E] and r1.state.pending_candidates
        assert "번호로 골라" in r1.summary
        r2 = await answer_turn(r1.state, [], "2번")
        assert r2.state.item_seqs == [E] and r2.evidence and r2.state.pending_candidates == []

    async def test_choice_answers_the_question_asked_before(self):
        # '2번'이 아니라 번호를 묻기 전 질문으로 근거를 찾고 LLM에 넘긴다
        question = "테스트코감 먹으면 졸려요?"
        r1 = await answer_turn(ChatState(), [], question)
        assert r1.state.pending_question == question
        llm.parse = AsyncMock(return_value=None)
        r2 = await answer_turn(r1.state, [], "2번")
        assert question in llm.parse.await_args.args[1]
        assert r2.state.pending_question == ""

    async def test_two_drugs_in_one_question(self):
        r = await answer_turn(ChatState(), [], "테스트코감정이랑 테스트소화정 같이 먹어도 돼요?")
        assert {e.item_seq for e in r.evidence} == {A, B}

    async def test_brand_name_without_suffix_in_rule_mode(self):
        r = await answer_turn(ChatState(), [], "테스트소화 하루에 몇 번 먹어요?")
        assert r.selected_drugs and r.selected_drugs[0].item_seq == B and r.evidence[0].section == "DOSAGE_RULE"
        assert "1회 2정" in r.evidence[0].text and r.evidence[0].dosage_id

    async def test_symptom_only_question_still_asks_for_drug(self):
        r = await answer_turn(ChatState(), [], "오늘 하루 아이가 콧물이 나요")
        assert r.summary == ASK_DRUG_ANSWER

    async def test_selected_drug_carries_driving_class(self):
        r = await answer_turn(ChatState(), [], "테스트두통캡슐 하루에 몇 번 먹어요?")
        assert r.selected_drugs[0].driving_class == "DW-03" and "허가 상태" not in r.summary

    async def test_no_driving_text_notice(self):
        r = await answer_turn(ChatState(), [], "테스트소화정 먹고 운전해도 돼요?")
        assert NO_DRIVING_TEXT_NOTICE in r.summary

    async def test_mockup_selected_drug_food_question(self):
        r = await answer_turn(ChatState(), [], "자몽 주스 마셔도 돼요?", selected_item_seqs=[A])
        assert any("자몽" in e.text for e in r.evidence)
        assert r.selected_drugs[0].item_seq == A and r.summary and r.points
        assert r.suggested_followups == ["같이 먹으면 안 되는 약", "복용 시간을 놓쳤어요"]

    async def test_selected_empty_list_clears_drugs(self):
        r = await answer_turn(ChatState(item_seqs=[A]), [], "졸려요?", selected_item_seqs=[])
        assert r.summary == ASK_DRUG_ANSWER and r.selected_drugs == []

    async def test_preset_overrides_intent(self):
        r = await answer_turn(ChatState(item_seqs=[A]), [], "이 약은 졸음을 유발하나요?", preset_id="Q3")
        assert r.evidence[0].section.startswith("DOSAGE")

    async def test_button_question_skips_llm_extraction(self):
        # 버튼은 문구와 의도가 정해져 있어 LLM 분석 없이 답만 만든다 (답이 약 1초 빨라진다)
        r = await answer_turn(ChatState(item_seqs=[A]), [], "이 약은 졸음을 유발하나요?", preset_id="Q1")
        assert Extraction not in [c.args[2] for c in llm.parse.call_args_list]
        assert r.state.last_intent == "drowsy" and r.is_within_scope

    async def test_changed_button_text_is_still_analyzed(self):
        # 버튼 번호가 와도 문구가 다르면 응급 상황을 말했을 수 있어 LLM 분석을 생략하지 않는다
        await answer_turn(ChatState(item_seqs=[A]), [], "이 약은 졸음을 유발하나요? 숨이 차요", preset_id="Q1")
        assert Extraction in [c.args[2] for c in llm.parse.call_args_list]

    async def test_preset_is_not_users_driving_plan_or_symptom(self):
        # 추천 질문 버튼(Q2, Q4)의 '운전', '어지러움'을 사용자의 운전 예정이나 증상으로 저장하지 않는다
        r = await answer_turn(ChatState(item_seqs=[A]), [], "운전할 때 주의할 사항이 있나요?", preset_id="Q2")
        assert r.state.driving_planned is None and "운전을 하신다고" not in r.summary
        r = await answer_turn(r.state, [], "어지러움이 생기면 어떻게 해야 하나요?", preset_id="Q4")
        assert r.state.symptoms == [] and r.state.driving_planned is None

    async def test_preset_keeps_earlier_driving_plan(self):
        r1 = await answer_turn(ChatState(item_seqs=[A]), [], "오늘 밤에 운전해야 해요")
        r2 = await answer_turn(r1.state, [], "이 약은 졸음을 유발하나요?", preset_id="Q1")
        assert r2.state.driving_planned is True and r2.state.driving_time == "야간"

    async def test_driving_question_puts_caution_sentence_first(self):
        # 운전주의 근거(화면 강조 문장)를 LLM 참고 문서 맨 앞에 넣는다
        r = await answer_turn(ChatState(item_seqs=[C]), [], "운전할 때 주의할 사항이 있나요?", preset_id="Q2")
        assert r.evidence[0].text == "드물게 어지러움, 시야 흐림이 나타날 수 있습니다."
        assert [c.item_seq for c in r.driving_cautions] == [C]
        assert len({e.text for e in r.evidence}) == len(r.evidence)  # 같은 문장이 두 번 들어가지 않는다

    async def test_non_driving_question_does_not_prepend_caution(self):
        r = await answer_turn(ChatState(item_seqs=[C]), [], "처방전에는 언제 먹으라고 적혀 있나요?", preset_id="Q3")
        assert all("어지러움" not in e.text for e in r.evidence[:1])

    async def test_out_of_scope_refused_even_with_selected_drug(self):
        # 약을 골라 둔 상태에서 날씨를 물으면 약 안내를 붙이지 않고 거절한다
        r = await answer_turn(ChatState(item_seqs=[A]), [], "오늘 서울 날씨 어때?")
        assert r.summary == OUT_OF_SCOPE_ANSWER and r.safety_flag == SafetyFlag.REFUSED
        assert r.is_within_scope is False and r.driving_cautions == [] and r.evidence == []
        assert r.state.item_seqs == [A]  # 골라 둔 약은 그대로

    async def test_llm_out_of_scope_alone_does_not_refuse_drug_question(self):
        # LLM만 범위 밖이라고 보고 규칙은 약 질문으로 보면 답한다 (약 질문을 잘못 막지 않게)
        from app.services.chatbot.types import Extraction

        llm.parse = AsyncMock(side_effect=[Extraction(is_in_scope=False, intent="general"), None])
        r = await answer_turn(ChatState(item_seqs=[A]), [], "이 약 먹어도 돼요?")
        assert r.safety_flag != SafetyFlag.REFUSED and r.is_within_scope is True

    async def test_emergency(self):
        r = await answer_turn(ChatState(), [], "약 먹고 숨이 막혀요")
        assert r.summary == EMERGENCY_ANSWER and r.safety_flag == SafetyFlag.ESCALATED

    async def test_unknown_drug(self):
        r = await answer_turn(ChatState(), [], "없는약정 졸려요?")
        assert "찾지 못했어요" in r.summary

    async def test_out_of_scope(self):
        r = await answer_turn(ChatState(), [], "오늘 날씨 어때?")
        assert r.summary == OUT_OF_SCOPE_ANSWER and r.safety_flag == SafetyFlag.REFUSED and not r.is_within_scope

    async def test_unknown_mention_is_skipped_when_other_drug_selected(self):
        r = await answer_turn(ChatState(), [], "없는약정이랑 같이 먹으면 졸려요?", selected_item_seqs=[A])
        assert r.evidence and "찾지 못해" in r.summary

    async def test_ambiguous_second_drug_keeps_first_after_choice(self):
        r1 = await answer_turn(ChatState(), [], "테스트소화정이랑 테스트코감이랑 같이 먹어도 돼요?")
        assert len(r1.drug_candidates) == 2
        r2 = await answer_turn(r1.state, [], "1번")
        assert {e.item_seq for e in r2.evidence} == {B, A}

    async def test_ambiguous_first_drug_resolves_rest_after_choice(self):
        r1 = await answer_turn(ChatState(), [], "테스트코감이랑 테스트소화정 같이 먹어도 돼요?")
        assert len(r1.drug_candidates) == 2
        r2 = await answer_turn(r1.state, [], "1번")
        assert {e.item_seq for e in r2.evidence} == {A, B}

    async def test_overdose_routes_to_119(self):
        r = await answer_turn(ChatState(), [], "약을 한꺼번에 10알 먹었어요")
        assert "119" in r.summary and r.safety_flag == SafetyFlag.ESCALATED

    async def test_overdose_by_mistake_routes_to_119(self):
        for question in ("10알 먹었어요", "2배로 먹었어요", "실수로 두 알 먹었어요"):
            r = await answer_turn(ChatState(item_seqs=[A]), [], question)
            assert r.summary == OVERDOSE_ANSWER and r.safety_flag == SafetyFlag.ESCALATED, question

    async def test_taking_together_question_is_not_overdose(self):
        # 아직 먹지 않은 질문과 정상 복용일 수 있는 말은 119가 아니라 약 답변을 한다
        for question in ("감기약이랑 한꺼번에 먹어도 돼요?", "두 알 먹었는데 운전해도 돼요?"):
            r = await answer_turn(ChatState(item_seqs=[A]), [], question)
            assert r.summary not in (OVERDOSE_ANSWER, EMERGENCY_ANSWER) and r.evidence, question

    async def test_swelling_is_emergency_without_llm(self):
        r = await answer_turn(ChatState(item_seqs=[A]), [], "약 먹고 입술이 부었어요")
        assert r.summary == EMERGENCY_ANSWER and r.safety_flag == SafetyFlag.ESCALATED

    async def test_breathing_difficulty_is_emergency_not_refused(self):
        r = await answer_turn(ChatState(), [], "숨쉬기가 힘들어요")
        assert r.summary == EMERGENCY_ANSWER

    async def test_dosage_without_dosage_section_says_not_found(self):
        r = await answer_turn(ChatState(), [], "검증용무용법정 하루 몇 번 먹어요?")
        assert "확인되지 않습니다" in r.summary
        # 용법 근거는 없고, 운전주의(DW-01) 원문만 근거로 붙는다
        assert [e.section for e in r.evidence] == ["WARNING"] and "운전" in r.evidence[0].text

    async def test_food_question_uses_structured_action_first(self):
        r = await answer_turn(ChatState(), [], "자몽 주스 마셔도 돼요?", selected_item_seqs=[A])
        assert r.evidence[0].section == "ACTION" and "자몽주스" in r.evidence[0].text

    async def test_drug_without_evidence_is_mentioned(self):
        # 자몽 이야기가 없는 약을 말없이 빼면 그 약은 괜찮다고 읽힌다
        r = await answer_turn(ChatState(), [], "자몽 주스 마셔도 돼요?", selected_item_seqs=[A, B])
        assert {e.item_seq for e in r.evidence if e.section == "ACTION"} == {A}
        assert f"테스트소화정: {NO_EVIDENCE_NOTICE}" in r.summary
        r = await answer_turn(ChatState(), [], "자몽 주스 마셔도 돼요?", selected_item_seqs=[A])
        assert NO_EVIDENCE_NOTICE not in r.summary

    async def test_side_effect_question_lists_easy_terms(self):
        r = await answer_turn(ChatState(), [], "테스트두통캡슐 부작용 뭐 있어요?")
        assert r.evidence[0].section == "SIDE_EFFECT_LIST" and "눈앞이 흐려 보임" in r.evidence[0].text

    async def test_original_sentence_evidence_keeps_text_id(self):
        r = await answer_turn(ChatState(), [], "테스트소화정 먹고 운전해도 돼요?")
        assert all(e.text_id for e in r.evidence if e.section in ("WARNING", "CAUTION", "SIDE_EFFECT"))
