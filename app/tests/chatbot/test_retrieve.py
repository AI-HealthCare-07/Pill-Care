from tortoise.contrib.test import TestCase

from app.repositories.drug_repository import get_drug_bundles
from app.services.chatbot.retrieve import select_evidence, text_sentences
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

    async def test_no_driving_text_returns_nothing_instead_of_filler(self):
        # 운전, 졸음, 어지러움 문장이 없는 약은 관계없는 문장으로 채우지 않고 비워 둔다 (LLM이 '확인되지 않습니다'로 답함)
        assert select_evidence(self.b[B], "driving", "운전해도 돼요?") == []

    async def test_missing_dosage_returns_nothing(self):
        assert select_evidence(self.b[F], "dosage", "하루 몇 번 먹어요?") == []

    async def test_k_limit(self):
        assert len(select_evidence(self.b[A], "general", "이 약 뭐예요", k=2)) <= 2

    async def test_action_prefers_clean_action_type(self):
        ev = select_evidence(self.b[B], "interaction", "다른 약이랑 같이 먹어도 돼요?")
        assert ev[0].section == "ACTION" and ev[0].text == "다른 약: 의사·약사 상의"

    async def test_driving_question_uses_dizziness_sentence(self):
        # 원문에 '운전' 단어 없이 부작용 '어지러움'으로 운전주의(DW-03)가 된 약도 그 문장을 운전 근거로 찾는다
        ev = select_evidence(self.b[C], "driving", "운전할 때 주의할 사항이 있나요?")
        assert [e.text for e in ev] == ["드물게 어지러움, 시야 흐림이 나타날 수 있습니다."]

    async def test_tagged_intent_does_not_fill_with_unrelated_sentences(self):
        # 음주 문장이 없는 약: '마셔도 돼요' 같은 글자 겹침으로 관계없는 주의사항을 채우지 않는다
        assert select_evidence(self.b[C], "alcohol", "술 마셔도 되나요?") == []
        assert select_evidence(self.b[C], "missed_dose", "복용 시간을 놓쳤어요") == []


DRINKER = "매일 세잔 이상 정기적으로 술을 마시는 사람은 의사 또는 약사와 상의해야 한다."
LIVER = "이러한 사람이 이 약을 복용하면 간손상이 유발될 수 있다."


def test_focus_keeps_sentence_that_follows_tagged_one():
    from app.services.chatbot.retrieve import focus

    text = f"어린이의 손이 닿지 않는 곳에 보관한다. {DRINKER} {LIVER} 이러한 증상은 드물다. 서늘한 곳에 둔다."
    assert focus(text, ["alcohol"]) == f"{DRINKER} {LIVER}"  # 바로 다음 문장만, 원문 글자 그대로


def test_focus_drops_follow_sentence_after_untagged_one():
    from app.services.chatbot.retrieve import focus

    text = f"과민증 환자는 복용하지 않는다. 이러한 환자는 상의한다. {DRINKER}"
    assert focus(text, ["alcohol"]) == DRINKER


def test_focus_drops_study_note_after_tagged_one():
    from app.services.chatbot.retrieve import focus

    effect = "이 약은 운전 능력에 영향을 미칠 수 있다."
    note = "이러한 잠재적인 영향을 평가하기 위한 특이적인 연구가 실시되지 않았다."
    assert focus(f"{effect} {note}", ["driving"]) == effect
    more = "이러한 영향은 다른 약과 병용시 증가된다."
    assert focus(f"{effect} {more}", ["driving"]) == f"{effect} {more}"


def test_evidence_keeps_follow_sentence_across_chunks():
    from app.services.chatbot.retrieve import text_sentences

    pad = "과민증 환자는 복용하지 않는다. " * 11  # 앞 조각을 채워 두 문장이 다른 조각으로 갈라지게 한다
    raw = f"{pad}{DRINKER} {LIVER} 보관에 주의한다."
    bundle = {"item_seq": "1", "item_name": "가상정", "texts": {"WARNING": {"text_id": 1, "raw_text": raw}}}
    assert [e.text for e in text_sentences(bundle, "alcohol", "술 마셔도 되나요?")] == [f"{DRINKER} {LIVER}"]


def test_collapse_same_range_only_when_both_ends_match():
    from app.services.chatbot.retrieve import collapse_same_range

    assert collapse_same_range("20 ~ 20 mg") == "20 mg"
    assert collapse_same_range("2.5 ~ 2.5 mg, 1일 1회") == "2.5 mg, 1일 1회"
    assert collapse_same_range("10 ~ 100 mg") == "10 ~ 100 mg"
    assert collapse_same_range("12 ~ 2 mg") == "12 ~ 2 mg"
    assert collapse_same_range(None) is None


def test_dosage_line_collapses_same_range():
    from app.services.chatbot.retrieve import _dosage_line

    row = {
        "target_text": "성인",
        "dose_raw": "40 ~ 40 mg",
        "times_min": 1,
        "times_max": 1,
        "daily_max_raw": "80 ~ 80 mg",
    }
    assert _dosage_line(row) == "성인: 40 mg, 1일 1회, 80 mg"


def test_evidence_puts_space_between_glued_sentences():
    bundle = {
        "item_seq": "1",
        "item_name": "가상정",
        "texts": {"SIDE_EFFECT": {"text_id": 1, "raw_text": "저혈압이 나타날 수 있다.드물게 실신이 있다."}},
    }
    texts = [e.text for e in text_sentences(bundle, "side_effect", "부작용이 뭐예요?")]
    assert texts == ["저혈압이 나타날 수 있다. 드물게 실신이 있다."]
