"""임신/수유, 소아, 고령 질문의 근거와 앞 질문 주제 이어받기."""

from typing import Any
from unittest.mock import AsyncMock

import pytest
from tortoise.contrib.test import TestCase

from app.services.chatbot import llm
from app.services.chatbot.pipeline import answer_turn
from app.services.chatbot.retrieve import select_evidence
from app.services.chatbot.types import ChatState, Extraction, Intent
from app.services.chatbot.understand import extract, is_followup, rule_extract
from app.tests.chatbot.seed import A, B, C, seed_drugs

CAUTION = """다음과 같은 사람은 이 약을 복용하지 말 것.
1) 이 약에 과민반응이 있는 사람
2) 만3개월 미만의 영아(젖먹이)
다음과 같은 사람은 이 약을 복용하기 전에 의사, 약사와 상의할 것
1) 고령자(노인)
2) 임부 또는 수유부
상호작용
이 약은 다른 약과 함께 복용할 수 있다.
임부 및 수유부에 대한 투여
1) 임신 초 3개월간은 투여를 피한다.
2) 이 약 소량이 모유에서 발견되었다.
소아에 대한 투여
만2세 미만에게 투여하지 않는다. 다만, 꼭 필요한 경우 의사의 진료를 받는다.
과량투여
이 약은 투석되지 않는다.
보관 및 취급상의 주의사항
1) 어린이의 손이 닿지 않는 곳에 보관한다.
2) 어린이 안전용기에 넣어 보관한다."""
DOSAGE = "성인은 1회 2정 복용한다.\n12세 이상 소아는 1회 1정 복용한다."


def _bundle(caution: str = CAUTION, dosage: str = DOSAGE) -> dict[str, Any]:
    return {
        "item_seq": "1",
        "item_name": "시험정",
        "texts": {"DOSAGE": {"text_id": 1, "raw_text": dosage}, "CAUTION": {"text_id": 2, "raw_text": caution}},
    }


def _texts(intent: Intent, question: str, **kw: str) -> list[str]:
    return [e.text for e in select_evidence(_bundle(**kw), intent, question)]


def test_child_evidence_keeps_list_heading_and_section_body():
    got = _texts("child", "아이가 먹어도 되나요?")
    assert got[0] == "다음과 같은 사람은 이 약을 복용하지 말 것. 2) 만3개월 미만의 영아(젖먹이)"
    assert any(t.startswith("소아에 대한 투여 만2세 미만에게 투여하지 않는다.") for t in got)
    assert not any("보관" in t or "투석" in t for t in got)


def test_child_dose_question_puts_dosage_first():
    assert _texts("child", "아이는 얼마나 먹여요?")[0] == "12세 이상 소아는 1회 1정 복용한다."


def test_elderly_item_says_to_consult():
    assert _texts("elderly", "어르신이 먹어도 되나요?") == [
        "다음과 같은 사람은 이 약을 복용하기 전에 의사, 약사와 상의할 것 1) 고령자(노인)"
    ]


def test_pregnancy_evidence():
    got = _texts("pregnancy", "임신 중인데 먹어도 되나요?")
    assert any("상의할 것 2) 임부 또는 수유부" in t for t in got) and any("임신 초 3개월간" in t for t in got)


def test_storage_only_text_gives_no_evidence():
    # 소아 이야기가 보관 방법뿐이면 관계없는 문장으로 채우지 않는다 (LLM이 '확인되지 않습니다'로 답함)
    storage = "보관 및 취급상의 주의사항\n1) 어린이의 손이 닿지 않는 곳에 보관한다."
    assert _texts("child", "아이가 먹어도 되나요?", caution=storage, dosage="성인은 1회 2정 복용한다.") == []


@pytest.mark.parametrize(
    ("intent", "line"),
    [
        ("child", "65세 미만의 성인은 용량을 10mg까지 늘릴 수 있다."),
        ("child", "모유로 이행되어 영아에서 이상반응이 우려되므로 수유를 중단한다."),
        ("elderly", "이소트레티노인과 함께 투여하지 않는다."),
    ],
)
def test_lookalike_lines_are_not_picked(intent: Intent, line: str):
    assert _texts(intent, "먹어도 되나요?", caution=line, dosage="") == []


def test_one_line_list_is_picked():
    line = "다음환자에게는 신중히 투여할 것 : 임산부"
    assert _texts("pregnancy", "임신 중인데 먹어도 되나요?", caution=line, dosage="") == [line]


def test_evidence_is_original_text():
    whole = "".join((DOSAGE + CAUTION).split())
    head = "".join(CAUTION.split("\n")[0].split())
    for intent, q in (("child", "아이가"), ("elderly", "노인이"), ("pregnancy", "임신 중")):
        for t in _texts(intent, q):  # type: ignore[arg-type]
            assert "".join(t.split()).removeprefix(head) in whole or "상의할 것" in t


@pytest.mark.parametrize(
    ("question", "intent"),
    [
        ("임신 중인데 먹어도 되나요?", "pregnancy"),
        ("모유 수유 중이에요. 먹어도 돼요?", "pregnancy"),
        ("아이가 먹어도 되나요?", "child"),
        ("아이는 얼마나 먹여요?", "child"),
        ("7살인데 먹어도 돼요?", "child"),
        ("70대 어르신이 먹어도 되나요?", "elderly"),
        ("할머니가 드셔도 되나요?", "elderly"),
        ("하루에 몇 번 먹어요?", "dosage"),
        ("아이 태우고 운전해도 돼요?", "driving"),
        ("3개월 동안 먹었어요", "general"),
        ("소아과에서 받은 약이에요", "general"),
        ("이 약은 어디에 쓰는 약이에요?", "general"),
    ],
)
def test_rule_intent(question: str, intent: str):
    assert rule_extract(question).intent == intent


async def test_llm_dosage_intent_does_not_hide_child(monkeypatch):
    monkeypatch.setattr(llm, "parse", AsyncMock(return_value=Extraction(intent="dosage")))
    assert (await extract("아이는 얼마나 먹여요?", ChatState())).intent == "child"


@pytest.mark.parametrize(
    ("question", "drugs", "expected"),
    [
        ("2번", [], True),
        ("그럼 부루펜은요?", ["부루펜"], True),
        ("더 자세히 알려줘", [], True),
        ("왜요?", [], True),
        ("이 약은 어디에 쓰는 약이에요?", [], False),
        ("타이레놀은 어디에 쓰는 약이에요?", ["타이레놀"], False),
        ("보관은 어떻게 해요?", [], False),
    ],
)
def test_is_followup(question: str, drugs: list[str], expected: bool):
    ex = Extraction(drug_mentions=drugs, choice_number=2 if question == "2번" else None)
    assert is_followup(question, ex, had_drugs=True) is expected


class TestTopicAcrossTurns(TestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        await seed_drugs()
        self._orig_parse = llm.parse
        llm.parse = AsyncMock(return_value=None)

    async def asyncTearDown(self):
        llm.parse = self._orig_parse
        await super().asyncTearDown()

    async def test_new_question_does_not_keep_driving_topic(self):
        r1 = await answer_turn(ChatState(item_seqs=[B]), [], "운전할 때 주의할 사항이 있나요?", preset_id="Q2")
        assert r1.evidence == []
        r2 = await answer_turn(r1.state, [], "이 약은 어디에 쓰는 약이에요?")
        assert any("소화불량" in e.text for e in r2.evidence)
        assert "운전 관련 주의 안내가 없어요" not in r2.summary and r2.state.item_seqs == [B]

    async def test_same_question_about_another_drug_keeps_topic(self):
        r1 = await answer_turn(ChatState(item_seqs=[A]), [], "운전할 때 주의할 사항이 있나요?", preset_id="Q2")
        r2 = await answer_turn(r1.state, [], "그럼 테스트두통캡슐은요?")
        assert r2.state.last_intent == "driving" and "어지러움" in r2.evidence[0].text
        assert {e.item_seq for e in r2.evidence if e.section != "CAUTION"} == {C}

    async def test_drug_name_after_being_asked_keeps_topic(self):
        r1 = await answer_turn(ChatState(), [], "먹고 운전해도 되나요?")
        r2 = await answer_turn(r1.state, [], "테스트코감정 먹으려고요")
        assert r2.state.last_intent == "driving" and "운전" in r2.evidence[0].text

    async def test_pregnancy_question_after_driving(self):
        r = await answer_turn(ChatState(item_seqs=[A], last_intent="driving"), [], "임신 중인데 먹어도 되나요?")
        assert "임부" in r.evidence[0].text


@pytest.mark.parametrize(
    "line",
    [
        "만 12세 이상 및 성인: 1회 1~2정, 1일 3~4회 필요시 복용합니다.",
        "만 15세 이상 : 1회 2정",  # 짧아서 제목처럼 보이는 줄
        "성인(18세 이상): 1일 1회 1정",
        "8세부터 1회 1정씩 복용한다.",
    ],
)
def test_child_question_finds_lowest_age_in_dosage(line: str):
    # "몇 세 미만 금지" 없이 먹을 수 있는 나이만 적힌 약도 많다
    assert line in _texts("child", "아이가 먹어도 되나요?", caution="", dosage=line)


def test_lowest_age_is_read_only_from_dosage():
    trial = "이 약의 임상시험은 18세 이상의 환자를 대상으로 하였다."
    assert _texts("child", "아이가 먹어도 되나요?", caution=trial, dosage="65세 이상은 1회 1정 복용한다.") == []


def test_lowest_age_does_not_come_before_child_ban():
    dosage = "만 12세 이상 및 성인: 1회 1정 복용한다."
    got = _texts(
        "child", "아이가 먹어도 되나요?", caution="다음 사람은 복용하지 말 것.\n1) 7세 미만의 소아", dosage=dosage
    )
    assert "7세 미만의 소아" in got[0]
    assert dosage in got


@pytest.mark.parametrize("question", ["아이가 먹어도 되나요?", "아이는 얼마나 먹여요?"])
def test_lowest_age_does_not_push_out_child_cautions(question: str):
    cautions = [f"소아에서 이상반응 {i}이 나타날 수 있다." for i in range(1, 5)]
    ages = ["만 15세 이상 : 1회 2정", "만 8세 이상 : 1회 1정"]
    got = _texts("child", question, caution="\n".join(cautions), dosage="\n".join(ages))
    assert set(cautions) <= set(got)
    assert [t for t in got if t in ages] == ages[:1]


@pytest.mark.parametrize("question", ["아이가 먹어도 되나요?", "아이는 얼마나 먹여요?"])
@pytest.mark.parametrize(
    "adult",
    [
        "성인 (17세 이상) : 처음 1주일 동안 저녁에 25㎎씩 투여를 시작한다.",
        "19세 이상의 성인 : 1회 1.0 g씩 1일 2회 복용할 것.",
        "(1) 18세 이상 환자 : 1일 1회 10mg을 복용한다.",
        "성인(18세 이상):\n1회 2정씩 1일 3회 복용한다.",
    ],
)
def test_adult_only_dose_is_left_out_when_child_text_exists(adult: str, question: str):
    # 어른 용량이 아이 질문의 근거에 섞이면 아이 용량으로 읽힐 수 있다
    child = "소아(6-16세) : 1일 0.5mg/kg으로 시작한다."
    assert _texts("child", question, caution="", dosage=f"{adult}\n{child}") == [child]


@pytest.mark.parametrize("question", ["아이가 먹어도 되나요?", "아이는 얼마나 먹여요?"])
@pytest.mark.parametrize(
    "caution",
    [
        "신장질환 환자, 만 3개월 미만의 젖먹이는 이 약을 복용하지 마십시오.",
        "어린이에게 복용시킬 경우에는 보호자의 지도·감독하에 복용시킬 것.",
    ],
)
def test_adult_only_dose_is_kept_when_no_child_dose_exists(caution: str, question: str):
    # 젖먹이 금지만 남으면 5살은 먹어도 되는 것처럼 읽힌다. "19세 이상"이 아이용이 아니라는 단서다
    adult = "만 19세 이상 성인은 1회 1정씩, 1일 1회 복용합니다."
    assert set(_texts("child", question, caution=caution, dosage=adult)) == {adult, caution}


def test_adult_only_dose_is_left_out_when_lower_age_exists():
    dosage = "만 18세 이상 : 1회 2정\n만 15세 이상 : 1회 1정"
    assert _texts("child", "아이는 얼마나 먹여요?", caution="", dosage=dosage) == ["만 15세 이상 : 1회 1정"]


def test_teenager_dose_is_kept_with_child_text():
    dosage = "16세 이상 1회 1정(10mg)까지 복용할 수 있다."
    got = _texts("child", "아이는 얼마나 먹여요?", caution="소아에 대한 안전성은 확립되지 않았다.", dosage=dosage)
    assert dosage in got


TYLENOL_DOSAGE = """만 12세 이상 소아 및 성인:
1회 1~2정씩 1일 3-4회 (4-6시간 마다) 필요시 복용한다.
1일 최대 4그램 (8정)을 초과하여 복용하지 않는다."""


@pytest.mark.parametrize("question", ["아이가 먹어도 되나요?", "아이는 얼마나 먹여요?"])
@pytest.mark.parametrize("head", ["만 12세 이상 소아 및 성인:", "만 12세 이상 및 성인", "2) 12세 이상의 소아 :"])
def test_age_heading_brings_dose_from_next_lines(head: str, question: str):
    # 나이 제목만 근거로 주면 원문에 있는 용량을 "확인되지 않습니다"라고 답한다
    dosage = TYLENOL_DOSAGE.replace("만 12세 이상 소아 및 성인:", head)
    assert _texts("child", question, caution="", dosage=dosage) == [" ".join(dosage.split("\n"))]


@pytest.mark.parametrize(
    "next_line",
    [
        "성인 : 1회 2정 복용한다.",
        "2. 성인: 1회 2정 복용한다.",
        "고령자는 1회 1정으로 시작한다.",
        "2. 비용종",
        "체중 | 1회 용량 | 1일 횟수",
    ],
)
def test_age_heading_does_not_take_other_groups_dose(next_line: str):
    # 다른 대상의 용량이 아이 용량처럼 이어 붙으면 위험하다
    got = _texts(
        "child", "아이는 얼마나 먹여요?", caution="", dosage=f"12세 미만의 소아\n{next_line}\n1회 2정 복용한다."
    )
    assert got == ["12세 미만의 소아"]


def test_age_heading_keeps_whole_sentences_within_limit():
    long_line = "1회 1정 복용한다. " + "증상에 따라 의사의 지시를 받아 조절한다. " * 12
    got = _texts("child", "아이는 얼마나 먹여요?", caution="", dosage=f"12세 이상의 소아:\n{long_line}")
    assert got[0].startswith("12세 이상의 소아: 1회 1정 복용한다.")
    assert got[0].endswith("조절한다.") and len(got[0]) <= 250


@pytest.mark.parametrize(
    ("head", "next_line"),
    [
        ("2. 소아", "3. 분만시 통증 완화 : 일반적으로 이 약으로서 10 mg을 근육주사한다."),
        ("2) 소아", "3) 분만시 통증 완화 : 이 약으로서 10 mg을 근육주사한다."),
        ("○ 소아", "○ 분만시 통증 완화 : 이 약으로서 10 mg을 근육주사한다."),
        ("소아", "2. 분만시 통증 완화 : 이 약으로서 10 mg을 근육주사한다."),
        ("소아", "수술 후 성인 환자 : 이 약으로서 10 mg을 근육주사한다."),
    ],
)
def test_age_heading_stops_at_next_section(head: str, next_line: str):
    dose = "이 약으로서 0.1 mg/kg을 피하주사한다."
    got = _texts("child", "아이는 얼마나 먹여요?", caution="", dosage=f"{head}\n{dose}\n{next_line}")
    assert got == [f"{head} {dose}"]


def test_age_heading_keeps_its_own_numbered_items():
    dosage = "2. 소아\n1) 요로감염증 : 1일 30mg을 투여한다.\n2) 인두염 : 1일 20mg을 투여한다.\n3. 신부전 : 1일 5mg을 투여한다."
    got = _texts("child", "아이는 얼마나 먹여요?", caution="", dosage=dosage)
    assert got == ["2. 소아 1) 요로감염증 : 1일 30mg을 투여한다. 2) 인두염 : 1일 20mg을 투여한다."]
