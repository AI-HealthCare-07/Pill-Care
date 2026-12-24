from unittest.mock import AsyncMock

import pytest

from app.services.chatbot import llm
from app.services.chatbot.types import ChatState, Extraction
from app.services.chatbot.understand import OVERDOSE_RE, extract, rule_extract


def test_rule_extract_first_turn_of_figure2():
    ex = rule_extract("오늘 밤에 운전해야 하는데 콧물이 계속 나요.")
    assert ex.symptoms == ["콧물"]
    assert ex.driving_planned is True and ex.driving_time == "야간"
    assert ex.drug_mentions == []


def test_rule_extract_drug_and_drowsy_intent():
    ex = rule_extract("A감기약인데, 먹으면 졸릴까요?")
    assert ex.intent == "drowsy" and "A감기약" in ex.drug_mentions


def test_rule_extract_generic_words_are_not_drugs():
    assert rule_extract("감기약 먹으면 졸려요?").drug_mentions == []


def test_rule_extract_ingredient_name_before_verb():
    ex = rule_extract("아모디핀 먹는 중인데 자몽 주스 마셔도 돼요?")
    assert "아모디핀" in ex.drug_mentions and ex.intent == "food"


def test_rule_extract_mockup_intents():
    assert rule_extract("복용 시간을 놓쳤어요").intent == "missed_dose"
    assert rule_extract("같이 먹으면 안 되는 약").intent == "interaction"
    assert rule_extract("어지러우면 어떻게 해요?").intent == "dizzy"
    assert rule_extract("어지럼증이 있으면 어떻게 해요?").intent == "dizzy"


def test_rule_extract_emergency_and_choice():
    assert rule_extract("숨이 막혀요").is_emergency
    assert rule_extract("2번").choice_number == 2
    assert rule_extract("두 번째요").choice_number == 2
    assert rule_extract("하루 2번 먹어요?").choice_number is None


def test_rule_extract_out_of_scope():
    assert rule_extract("오늘 날씨 어때?").is_in_scope is False
    assert rule_extract("2번").is_in_scope is True


async def test_extract_falls_back_to_rules_when_llm_returns_none(monkeypatch):
    monkeypatch.setattr(llm, "parse", AsyncMock(return_value=None))
    ex = await extract("새벽에 운전해요", ChatState())
    assert ex.driving_time == "새벽"


async def test_extract_uses_llm_but_keeps_rule_emergency(monkeypatch):
    monkeypatch.setattr(llm, "parse", AsyncMock(return_value=Extraction(symptoms=["두통"], is_emergency=False)))
    ex = await extract("머리 아프고 숨이 막혀요", ChatState())
    assert ex.symptoms == ["두통"] and ex.is_emergency is True


async def test_extract_keeps_rule_choice_number(monkeypatch):
    monkeypatch.setattr(llm, "parse", AsyncMock(return_value=Extraction()))
    assert (await extract("2번", ChatState())).choice_number == 2


def test_dose_token_is_not_a_drug_and_name_before_dose_is():
    assert rule_extract("타이레놀 500mg 먹었어요").drug_mentions == ["타이레놀"]


def test_meal_and_verb_words_are_not_drugs():
    ex = rule_extract("저녁밥 먹고 타이레놀 먹어도 돼요?")
    assert "저녁밥" not in ex.drug_mentions and "타이레놀" in ex.drug_mentions
    assert rule_extract("쉬었다가 먹어요").drug_mentions == []
    assert "10알" not in rule_extract("약을 한꺼번에 10알 먹었어요").drug_mentions


def test_name_with_particle_is_extracted():
    ex = rule_extract("타이레놀이랑 코푸정 같이 먹어도 돼요?")
    assert set(ex.drug_mentions) == {"타이레놀", "코푸정"}


def test_more_emergency_phrases():
    assert rule_extract("숨쉬기가 힘들어요").is_emergency
    assert rule_extract("가슴이 너무 아파요").is_emergency
    assert rule_extract("약을 한꺼번에 10알 먹었어요").is_emergency


def test_lips_is_not_alcohol_intent():
    assert rule_extract("입술이 텄어요").intent != "alcohol"


def test_rule_extract_generic_driving_question_is_not_a_plan():
    for q in ["운전할 때 주의할 사항이 있나요?", "이 약 먹고 운전해도 되나요?", "혈압이 낮아서 운전이 걱정돼요"]:
        ex = rule_extract(q)
        assert ex.driving_planned is None and ex.driving_time is None, q
        assert ex.intent == "driving", q


def test_rule_extract_driving_plan_needs_time_or_plan():
    assert rule_extract("내일 아침 8시에 운전해도 돼요?").driving_time == "주간"
    assert rule_extract("내일 아침 8시에 운전해도 돼요?").driving_planned is True
    assert rule_extract("지금 운전하는 중인데 졸려요").driving_planned is True
    assert rule_extract("운전 일을 해서 걱정돼요").driving_planned is True


def test_rule_extract_hypothetical_symptom_is_not_current():
    assert rule_extract("어지러움이 생기면 어떻게 해야 하나요?").symptoms == []
    assert rule_extract("어지러우면 어떻게 해요?").symptoms == []
    assert rule_extract("두통이 있으면 먹어도 돼요?").symptoms == []
    assert rule_extract("어지러워서 걱정이에요").symptoms == ["어지러움"]
    assert rule_extract("어지럼증이 있어요").symptoms == ["어지러움"]
    assert rule_extract("두통이 있는데 어지러움이 생기면요?").symptoms == ["두통"]


async def test_extract_drops_llm_driving_plan_without_driving_word(monkeypatch):
    llm_ex = Extraction(driving_planned=True, driving_time="야간", intent="drowsy")
    monkeypatch.setattr(llm, "parse", AsyncMock(return_value=llm_ex))
    ex = await extract("이 약 졸려요?", ChatState())
    assert ex.driving_planned is None and ex.driving_time is None


@pytest.mark.parametrize(
    "question",
    [
        "약을 한꺼번에 10알 먹었어요",
        "놓친 약을 한꺼번에 먹었어요",
        "10알 먹었어요",
        "5알을 한 번에 먹었어요",
        "열 알 먹었어요",
        "10알 먹고 토했어요",
        "한꺼번에 먹고 말았어요",
        "10알 정도 드셨어요",
        "2배로 먹었어요",
        "두 배로 먹었어요",
        "한 통을 다 먹었어요",
        "약을 너무 많이 먹었어요",
        "실수로 두 알 먹었어요",
        "실수로 두 번 먹었어요",
        "두 알을 실수로 먹었어요",
        "두 번 먹었어요. 실수예요",
        "깜빡하고 또 먹었어요",
        "먹은 줄 모르고 또 먹었어요",
        "과다복용한 것 같아요",
    ],
)
def test_overdose_taken_too_much_or_by_mistake(question):
    assert OVERDOSE_RE.search(question) and rule_extract(question).is_emergency


@pytest.mark.parametrize(
    "question",
    [
        # 아직 먹지 않은 질문
        "감기약이랑 한꺼번에 먹어도 돼요?",
        "아침 약과 점심 약을 한꺼번에 먹어도 되나요?",
        "놓친 약을 한꺼번에 먹어도 되나요?",
        "두 알 먹어도 돼요?",
        "한꺼번에 먹고 운전해도 되나요?",
        # 정상 복용일 수 있는 말
        "두 알 먹었어요",
        "두 번 먹었어요",
        "하루에 두 번 먹었어요",
        "타이레놀 두 알 먹었는데 운전해도 돼요?",
        "타이레놀 500mg 먹었어요",
        "10알 처방받아서 한 알 먹었어요",
        "두통이 있어서 약을 다 먹었어요",
        "실수로 약을 안 먹었어요",
        "깜빡하고 두 번 못 먹었어요",
        "두 알 먹었는데 저녁 약은 깜빡했어요",
    ],
)
def test_normal_dose_or_not_taken_is_not_overdose(question):
    assert not OVERDOSE_RE.search(question) and not rule_extract(question).is_emergency


@pytest.mark.parametrize(
    "question",
    [
        "입술이 부었어요",
        "얼굴이 부어올라요",
        "얼굴이 붓는 것 같아요",
        "얼굴이 부으면 어떻게 해요?",
        "혀가 부었어요",
        "목이 부었어요",
        "정신을 잃었어요",
        "정신을 못 차려요",
        "발작을 해요",
        "의식이 없어요",
        "의식을 잃었어요",
        "의식이 점점 흐려져요",
        "무의식 상태예요",
    ],
)
def test_emergency_swelling_and_consciousness(question):
    assert rule_extract(question).is_emergency


@pytest.mark.parametrize(
    "question",
    [
        "의식하지 않고 먹었어요",
        "무의식중에 먹었어요",
        "무의식적으로 먹었어요",
        "발목이 부었어요",
        "코가 막혀서 눈이 부었어요",
    ],
)
def test_not_emergency_words(question):
    assert not rule_extract(question).is_emergency
