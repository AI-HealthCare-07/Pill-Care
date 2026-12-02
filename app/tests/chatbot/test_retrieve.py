from tortoise.contrib.test import TestCase

from app.repositories.drug_repository import get_drug_bundles
from app.services.chatbot.retrieve import select_evidence
from app.tests.chatbot.seed import A, B, C, F, seed_drugs


class TestSelectEvidence(TestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        await seed_drugs()
        self.b = {x["item_seq"]: x for x in await get_drug_bundles([A, B, C, F])}

    async def test_drowsy_intent_returns_drowsiness_sentence_first(self):
        ev = select_evidence(self.b[A], "drowsy", "먹으면 졸릴까요?")
        assert "졸음" in ev[0].text and ev[0].section in ("CAUTION", "SIDE_EFFECT")
        assert ev[0].item_name.startswith("테스트코감정") and ev[0].item_seq == A and ev[0].text_id

    async def test_dosage_intent_uses_structured_rules(self):
        ev = select_evidence(self.b[A], "dosage", "하루 몇 번 먹어요?")
        assert ev[0].section == "DOSAGE_RULE" and ev[0].dosage_id
        assert "성인" in ev[0].text and "1회 1정" in ev[0].text and "1일 3회" in ev[0].text and "식후" in ev[0].text

    async def test_food_intent_finds_grapefruit_action(self):
        ev = select_evidence(self.b[A], "food", "자몽 주스 마셔도 돼요?")
        assert ev[0].section == "ACTION" and ev[0].text == "자몽주스: 함께 복용 금지"
        assert any(e.section == "INTERACTION" and "자몽" in e.text for e in ev)

    async def test_missed_dose_finds_guide(self):
        ev = select_evidence(self.b[A], "missed_dose", "복용 시간을 놓쳤어요")
        assert "잊은" in ev[0].text

    async def test_side_effect_lists_easy_terms(self):
        ev = select_evidence(self.b[C], "side_effect", "부작용 있어요?")
        assert ev[0].section == "SIDE_EFFECT_LIST"
        assert ev[0].text == "알려진 부작용: 어지러움, 시야 흐림(눈앞이 흐려 보임)"

    async def test_warning_section_used_for_driving(self):
        ev = select_evidence(self.b[F], "driving", "운전해도 돼요?")
        assert ev[0].section == "WARNING" and "운전" in ev[0].text

    async def test_no_driving_text_falls_back_without_error(self):
        ev = select_evidence(self.b[B], "driving", "운전해도 돼요?")
        assert len(ev) >= 1 and all("운전" not in e.text for e in ev)

    async def test_missing_dosage_returns_nothing(self):
        assert select_evidence(self.b[F], "dosage", "하루 몇 번 먹어요?") == []

    async def test_k_limit(self):
        assert len(select_evidence(self.b[A], "general", "이 약 뭐예요", k=2)) <= 2

    async def test_action_prefers_clean_action_type(self):
        ev = select_evidence(self.b[B], "interaction", "다른 약이랑 같이 먹어도 돼요?")
        assert ev[0].section == "ACTION" and ev[0].text == "다른 약: 의사·약사 상의"
