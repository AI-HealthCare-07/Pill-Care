"""AI 상담 '운전 관련 질문' 버튼: 5문항, 1번(감기약)은 졸음 유발 항히스타민제가 든 약을 골랐을 때만 보인다."""

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.main import app
from app.models.drugs import Drug, DrugIngredient
from app.services.chatbot.driving_questions import DRIVING_QUESTIONS, is_non_oral, sedating_antihistamine
from app.tests.chatbot.seed import A, B, seed_drugs

URL = "/api/v1/chatbot/driving-questions"
COLD_Q = "이 감기약 먹고 운전해도 돼요?"


class TestDrivingQuestionButtons(TestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        await seed_drugs()
        self.client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")

    async def asyncTearDown(self):
        await self.client.aclose()
        await super().asyncTearDown()

    async def _get(self, *seqs: str) -> list[dict]:
        r = await self.client.get(URL, params=[("item_seqs", s) for s in seqs])
        assert r.status_code == status.HTTP_200_OK, r.text
        return r.json()["questions"]

    async def test_five_questions_defined_in_order(self):
        assert [q["question_text"] for q in DRIVING_QUESTIONS] == [
            COLD_Q,
            "오늘 처방받은 약 중에 운전하면 안 되는 약 있어요?",
            "이 약 먹고 30분 뒤에 장거리 운전 예정인데 괜찮을까요?",
            "혈압약 먹으면 어지럽다던데 출퇴근 운전 괜찮나요?",
            "코감기약이랑 수면유도제를 같이 먹었는데 내일 아침에 운전해도 돼요?",
        ]

    async def test_without_drugs_cold_question_is_hidden(self):
        qs = await self._get()
        assert [q["question_id"] for q in qs] == ["DQ2", "DQ3", "DQ4", "DQ5"]
        assert all(q["reason"] is None and q["matched_drug"] is None for q in qs)

    async def test_antihistamine_in_name_shows_cold_question_first(self):
        qs = await self._get(A)  # 테스트코감정(클로르페니라민말레산염)
        assert qs[0]["question_id"] == "DQ1" and qs[0]["question_text"] == COLD_Q
        assert qs[0]["reason"] == "[운전삼가] 성분이 있어 보여드려요"
        assert qs[0]["matched_ingredient"] == "클로르페니라민" and "테스트코감정" in qs[0]["matched_drug"]
        assert len(qs) == 5

    async def test_drug_without_antihistamine_hides_cold_question(self):
        qs = await self._get(B)  # 테스트소화정
        assert "DQ1" not in [q["question_id"] for q in qs]

    async def test_ingredient_table_match(self):
        drug = await Drug.get(item_seq=B)
        await DrugIngredient.create(drug=drug, ingredient_name="디펜히드라민염산염")
        qs = await self._get(B)
        assert qs[0]["question_id"] == "DQ1" and qs[0]["matched_ingredient"] == "디펜히드라민"

    async def test_eye_drop_with_antihistamine_is_not_a_cold_medicine(self):
        eye = await Drug.create(
            item_seq="900000099",
            item_name="테스트점안액(클로르페니라민말레산염)",
            item_name_normalized="테스트점안액",
            dosage_form="점안액",
        )
        await DrugIngredient.create(drug=eye, ingredient_name="클로르페니라민말레산염")
        qs = await self._get("900000099")
        assert "DQ1" not in [q["question_id"] for q in qs]
        # 먹는 감기약과 함께 고르면 그 약 기준으로 1번을 보여 준다
        qs = await self._get("900000099", A)
        assert qs[0]["question_id"] == "DQ1" and "테스트코감정" in qs[0]["matched_drug"]

    async def test_unknown_item_seq_is_ignored(self):
        qs = await self._get("999999999")
        assert [q["question_id"] for q in qs] == ["DQ2", "DQ3", "DQ4", "DQ5"]

    async def test_too_many_item_seqs_rejected(self):
        r = await self.client.get(URL, params=[("item_seqs", str(i)) for i in range(21)])
        assert r.status_code == 422


def test_sedating_antihistamine_names():
    assert sedating_antihistamine("클로르페니라민말레산염") == "클로르페니라민"
    assert sedating_antihistamine("dl-메틸에페드린염산염 | 트리프롤리딘염산염수화물") == "트리프롤리딘"
    assert sedating_antihistamine("독시라민숙신산염") == "독시라민"  # DB 표기 '독시라민'과 '독실아민' 모두
    assert sedating_antihistamine("독실아민숙신산염") == "독실아민"
    assert sedating_antihistamine("말레인산클로로페니라민") == "클로로페니라민"
    assert sedating_antihistamine("페니라민말레산염") == "페니라민"
    assert sedating_antihistamine("브롬페니라민말레산염") == "브롬페니라민"
    assert sedating_antihistamine("세티리진염산염") is None  # 2세대(졸음 적음)는 묻지 않는다
    assert sedating_antihistamine("아세트아미노펜") is None
    assert sedating_antihistamine(None) is None


def test_non_oral_forms():
    assert is_non_oral("점안액", "알러펜점안액(케토티펜푸마르산염)")
    assert is_non_oral(None, "프리치크림(디펜히드라민)")
    assert is_non_oral("액제", "나리스타에스점비액")
    assert not is_non_oral("액제", "판콜에이내복액")
    assert not is_non_oral("연질캡슐", "쿨드림연질캡슐(디펜히드라민염산염)")
