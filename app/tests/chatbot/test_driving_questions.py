"""운전주의 질문지 5문항: 사용자가 실제로 물을 법한 질문으로 한 턴 전체(answer_turn)를 확인한다.

| 문항 | 시드 약 | 운전주의 분류 |
|------|---------|---------------|
| Q1 감기약 먹고 운전 | 테스트코감정(A) | DW-02 졸음 주의 |
| Q2 처방약 중 운전 금지 약 | A + 테스트소화정(B) + 검증용무용법정(F) | DW-02 / DW-04 / DW-01 |
| Q3 먹고 장거리 운전 | 테스트소화정(B) | DW-04 주의 없음 |
| Q4 어지러움과 출퇴근 운전 | 테스트두통캡슐(C) | DW-03(넓은 분류) |
| Q5 두 약 함께 먹고 다음 날 운전 | A + C | DW-02 + DW-03 |
"""

from unittest.mock import AsyncMock

from tortoise.contrib.test import TestCase

from app.services.chatbot import llm
from app.services.chatbot.pipeline import answer_turn
from app.services.chatbot.types import ChatState
from app.services.chatbot.validate import NO_DRIVING_TEXT_NOTICE, has_forbidden
from app.tests.chatbot.seed import A, B, C, F, seed_drugs

DROWSY_SENTENCE = "이 약은 졸음을 유발할 수 있으므로 자동차 운전 등 위험한 기계조작을 하지 마십시오."
AVOID_SENTENCE = "이 약을 복용한 후에는 자동차 운전을 하지 마십시오."
DIZZY_SENTENCE = "드물게 어지러움, 시야 흐림이 나타날 수 있습니다."


class TestDrivingQuestions(TestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        await seed_drugs()
        self._orig_parse = llm.parse
        llm.parse = AsyncMock(return_value=None)  # 규칙 경로로 고정

    async def asyncTearDown(self):
        llm.parse = self._orig_parse
        await super().asyncTearDown()

    async def test_q1_cold_medicine_then_drive(self):
        """Q1. 이 감기약 먹고 운전해도 돼요? → 졸음 주의 원문을 맨 앞에."""
        r = await answer_turn(ChatState(), [], "테스트코감정 먹고 운전해도 돼요?")
        assert r.state.item_seqs == [A]
        assert [(c.item_seq, c.driving_class, c.driving_label) for c in r.driving_cautions] == [
            (A, "DW-02", "졸음 주의")
        ]
        assert r.answer.split("\n", 1)[0] == f"[운전주의] 테스트코감정(클로르페니라민말레산염): {DROWSY_SENTENCE}"
        assert r.caution_card is not None  # 운전 질문이므로 강조 카드
        assert not has_forbidden(r.summary)  # "운전해도 됩니다" 같은 단정 금지

    async def test_q2_which_prescribed_drug_forbids_driving(self):
        """Q2. 처방받은 약 중에 운전하면 안 되는 약 있어요? → 운전 회피(DW-01) 약을 WARNING 근거로 짚는다."""
        r = await answer_turn(
            ChatState(), [], "오늘 처방받은 약 중에 운전하면 안 되는 약 있어요?", selected_item_seqs=[A, B, F]
        )
        by_seq = {c.item_seq: c for c in r.driving_cautions}
        assert set(by_seq) == {A, F}  # 운전주의 미확인(DW-04) 소화정은 빠진다
        assert by_seq[F].driving_label == "운전 삼가" and by_seq[F].sentences == [AVOID_SENTENCE]
        assert by_seq[F].evidence[0].section == "WARNING"
        assert f"[운전주의] 검증용무용법정: {AVOID_SENTENCE}" in r.answer.split("\n")[:2]
        assert r.caution_card is not None

    async def test_q3_no_driving_info_is_not_called_safe(self):
        """Q3. 먹고 30분 뒤 장거리 운전 괜찮을까요? → '주의 없음' ≠ 안전 고지."""
        r = await answer_turn(ChatState(), [], "테스트소화정 먹고 30분 뒤에 장거리 운전 예정인데 괜찮을까요?")
        assert r.state.item_seqs == [B]
        assert r.driving_cautions == []
        assert NO_DRIVING_TEXT_NOTICE in r.summary
        assert not has_forbidden(r.summary)
        assert not r.answer.startswith("[운전주의]")

    async def test_q4_dizziness_side_effect_for_commute(self):
        """Q4. 먹으면 어지럽다던데 출퇴근 운전 괜찮나요? → 부작용 문장(DW-03)을 근거로."""
        r = await answer_turn(ChatState(), [], "테스트두통캡슐 먹으면 어지럽다던데 출퇴근 운전 괜찮나요?")
        assert r.state.item_seqs == [C]
        (c,) = r.driving_cautions
        assert c.driving_class == "DW-03" and c.sentences == [DIZZY_SENTENCE]
        assert c.evidence[0].section == "SIDE_EFFECT"
        assert r.answer.split("\n", 1)[0] == f"[운전주의] 테스트두통캡슐: {DIZZY_SENTENCE}"
        assert NO_DRIVING_TEXT_NOTICE not in r.summary  # 운전 관련 문구가 있는 약
        assert not has_forbidden(r.summary)

    async def test_q5_two_drugs_then_drive_next_morning(self):
        """Q5. 두 약을 같이 먹었는데 내일 아침 운전해도 돼요? → 두 약 모두 운전주의, 고지 중복 없음."""
        r = await answer_turn(
            ChatState(), [], "테스트코감정이랑 테스트두통캡슐 같이 먹었는데 내일 아침에 운전해도 돼요?"
        )
        assert set(r.state.item_seqs) == {A, C}
        assert {c.item_seq for c in r.driving_cautions} == {A, C}
        head = r.answer.split("\n")[:2]
        assert all(line.startswith("[운전주의]") for line in head)
        assert r.summary.count(NO_DRIVING_TEXT_NOTICE) <= 1  # '주의 없음' 고지가 두 번 붙지 않는다
        assert not has_forbidden(r.summary)
        assert r.caution_card is not None
