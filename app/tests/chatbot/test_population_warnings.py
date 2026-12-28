"""임신·수유, 소아, 고령 질문의 필수 경고: 검색 점수에서 밀려도 금지 문장이 근거 맨 앞에 온다.

문장은 실제 허가사항에서 가져왔다 (콜대원코프시럽, 라모트리진, 메트포르민 복합제 등)."""

from typing import Any

import pytest
from tortoise.contrib.test import TestCase

from app.services.chatbot.pipeline import _final_evidence, answer_turn
from app.services.chatbot.types import ChatState, Intent
from app.tests.chatbot.seed import B, seed_drugs

SYRUP_DOSAGE = """만 11세 이상 - 만 15세 미만 1회 2/3포
만 7세 이상 - 만 11세 미만 1회 1/2포
만 3세 이상 - 만 7세 미만 1회 1/3포
만 2세 이상 - 만 3세 미만 1회 1/4포
만 2세 미만에게 투여하지 않는다."""


def _bundle(seq: str = "1", **texts: str) -> dict[str, Any]:
    raw = {k: {"text_id": i, "raw_text": v} for i, (k, v) in enumerate(texts.items(), 1)}
    return {"item_seq": seq, "item_name": f"시험정{seq}", "texts": raw}


def _found(intent: Intent, question: str, *bundles: dict[str, Any]) -> list[str]:
    return [e.text for e in _final_evidence(list(bundles), [], [b["item_seq"] for b in bundles], intent, question)]


def test_child_ban_is_not_pushed_out_by_dosage_lines():
    got = _found("child", "아이는 얼마나 먹여요?", _bundle(DOSAGE=SYRUP_DOSAGE))
    assert got[0] == "만 2세 미만에게 투여하지 않는다."
    assert any("1/4포" in t for t in got)  # 용량 안내도 남는다


def test_pregnancy_ban_inside_long_topic_comes_first():
    ban = "유익성이 위험성을 상회한다고 판단한 경우를 제외하고는 임부에게 이 약을 사용해서는 안된다."
    study = "\n".join(
        f"{i}) 임신한 랫트에게 {i}00 mg/kg을 투여한 시험에서 태아 체중이 감소하였다." for i in range(1, 16)
    )
    got = _found("pregnancy", "임신 중인데 먹어도 되나요?", _bundle(CAUTION=f"임부에 대한 투여\n{study}\n{ban}"))
    assert got[0] == ban


def test_ban_without_target_word_keeps_its_heading():
    # 제목을 떼면 누구에게 투여하지 말라는 말인지 알 수 없다
    caution = "임부에 대한 투여\n1) 동물실험에서 기형이 보고되었다.\n2) 투여하지 않는다."
    got = _found("pregnancy", "임신 중인데 먹어도 되나요?", _bundle(CAUTION=caution))
    assert got[0] == "임부에 대한 투여 2) 투여하지 않는다."


def test_forbidden_list_item_keeps_its_heading():
    caution = "다음과 같은 사람은 이 약을 복용하지 말 것.\n1) 과민증 환자\n2) 만 3개월 미만의 영아"
    got = _found("child", "아이는 얼마나 먹여요?", _bundle(DOSAGE=SYRUP_DOSAGE, CAUTION=caution))
    assert set(got[:2]) == {
        "만 2세 미만에게 투여하지 않는다.",
        "다음과 같은 사람은 이 약을 복용하지 말 것. 2) 만 3개월 미만의 영아",
    }


def test_consult_warning_survives_dose_question():
    dosage = "\n".join(f"65세 이상 노인은 체중 {i}0 kg이면 1회 {i} mg을 투여한다." for i in range(4, 9))
    caution = "다음과 같은 사람은 복용하기 전에 의사와 상의할 것.\n1) 고령자"
    got = _found("elderly", "노인은 하루에 몇 번 먹어요?", _bundle(DOSAGE=dosage, CAUTION=caution))
    assert got[0] == "다음과 같은 사람은 복용하기 전에 의사와 상의할 것. 1) 고령자"


def test_ban_comes_before_consult():
    caution = "고령자는 의사와 상의한다.\n75세 이상 고령자에게는 투여하지 않는다."
    got = _found("elderly", "어르신이 먹어도 되나요?", _bundle(CAUTION=caution))
    assert got[0] == "75세 이상 고령자에게는 투여하지 않는다."


def test_dose_limit_does_not_come_before_real_ban():
    dosage = "소아는 1일 75 mg/kg을 초과하여 투여하지 않는다.\n만 2세 미만에게 투여하지 않는다."
    assert _found("child", "아이는 얼마나 먹여요?", _bundle(DOSAGE=dosage))[0] == "만 2세 미만에게 투여하지 않는다."


def test_ban_comes_before_stopping_after_pregnancy_is_found():
    caution = "임신이 확인되면 즉시 투여를 중단해야 한다.\n임부에게는 투여하지 않는다.\n임부는 의사와 상의한다."
    got = _found("pregnancy", "임신 중인데 먹어도 되나요?", _bundle(CAUTION=caution))
    assert got[:2] == ["임부에게는 투여하지 않는다.", "임신이 확인되면 즉시 투여를 중단해야 한다."]


def test_amount_limit_does_not_come_before_real_ban():
    caution = "75세 이상 고령자에는 1일 300mg 이상 투여하지 않는다.\n80세 이상 고령자에게는 투여하지 않는다."
    got = _found("elderly", "어르신이 먹어도 되나요?", _bundle(CAUTION=caution))
    assert got[0].startswith("80세 이상")


def test_question_about_nursing_puts_nursing_ban_first():
    caution = "임부에게는 투여하지 않는다.\n수유부는 이 약을 복용하지 말고 수유를 중단한다."
    bundle = _bundle(CAUTION=caution)
    assert _found("pregnancy", "모유 수유 중인데 먹어도 돼요?", bundle)[0].startswith("수유부는")
    assert _found("pregnancy", "임신 중인데 먹어도 되나요?", bundle)[0].startswith("임부에게는")


def test_every_drug_keeps_its_own_ban():
    drugs = [_bundle(str(i), DOSAGE=SYRUP_DOSAGE) for i in range(1, 8)]
    got = _final_evidence(drugs, [], [b["item_seq"] for b in drugs], "child", "아이는 얼마나 먹여요?")
    banned = {e.item_seq for e in got if "투여하지 않는다" in e.text}
    assert banned == {str(i) for i in range(1, 8)}


@pytest.mark.parametrize(
    ("intent", "line"),
    [
        ("elderly", "고령자와 성인 간에 반응의 차이가 없으며 시험에서 이 약을 투여하지 않은 환자도 있었다."),
        ("child", "소아에서 약물 농도에 영향을 미치지 않는다."),
        ("pregnancy", "임신한 랫트에서 수태능에 영향을 미치지 않는다."),
        ("child", "소아 환자에게 투여를 중단하지 말고 의사의 지시를 따른다."),
    ],
)
def test_non_warning_does_not_take_the_first_place(intent: Intent, line: str):
    ban = {
        "elderly": "고령자에게는 투여하지 않는다.",
        "child": "소아에게는 투여하지 않는다.",
        "pregnancy": "임부에게는 투여하지 않는다.",
    }[intent]
    assert _found(intent, "먹어도 되나요?", _bundle(CAUTION=f"{line}\n{ban}"))[0] == ban


@pytest.mark.parametrize(
    ("intent", "line"),
    [
        ("elderly", "일반적으로 고령자에게는 이 약의 최대 용량으로 투여하지 않는다."),
        ("elderly", "고령자에 대한 용량 조절은 권장되지 않습니다."),
        ("elderly", "이 약은 신부전 환자에게는 권장되지 않는다(6. 임부, 수유부, 소아, 고령자에 대한 투여 참조)."),
        ("child", "유리파편 혼입이 최소화될 수 있도록 하되, 특히 어린이, 노약자 사용 시에는 투여하지 말 것."),
        ("child", "수유를 받는 소아에 대한 위해성을 배제할 수 없으므로 모유수유는 권장되지 않는다."),
        ("child", "소아에서 발진이 나타나면 투여를 중단한다."),
    ],
)
def test_sentence_about_something_else_is_not_a_ban(intent: Intent, line: str):
    ban = "고령자에게는 투여하지 않는다." if intent == "elderly" else "소아에게는 투여하지 않는다."
    assert _found(intent, "먹어도 되나요?", _bundle(CAUTION=f"{line}\n{ban}"))[0] == ban


@pytest.mark.parametrize(
    ("intent", "line"),
    [
        ("elderly", "1) 성인(고령자 포함) 및 12세 이상의 청소년 : 1일 1회 투여한다."),
        ("elderly", "65세 이상의 고령자에서 혈중 농도가 비슷하였다."),
        ("elderly", "고령자와 젊은 환자 간에 안전성상의 차이는 관찰되지 않았다."),
        ("child", "소아에서 우울증상의 악화가 보고되었다."),
        ("child", "소아는 임상의가 성장 반응을 확인한다."),
    ],
)
def test_word_containing_consult_letters_is_not_a_warning(intent: Intent, line: str):
    # "이상의", "안전성상의", "증상의", "임상의"의 "상의"는 의사와 상의하라는 말이 아니다
    consult = "고령자에게는 신중히 투여한다." if intent == "elderly" else "소아에게는 신중히 투여한다."
    assert _found(intent, "먹어도 되나요?", _bundle(CAUTION=f"{line}\n{consult}"))[0] == consult


@pytest.mark.parametrize(
    "line",
    [
        "임부는 의사와 상의한다.",
        "임부는 의사와상의하십시오.",  # 원문에 붙여 쓴 것이 많다
        "임부에는 치료상의 유익성이 위험성을 상회한다고 판단되는 경우에만 투여한다.",
    ],
)
def test_real_consult_warning_is_kept(line: str):
    other = "임신한 랫트에서 태아 체중이 감소하였다."
    assert _found("pregnancy", "임신 중인데 먹어도 되나요?", _bundle(CAUTION=f"{other}\n{line}"))[0] == line


def test_list_item_only_mentioning_age_in_its_explanation_is_not_a_ban():
    caution = (
        "이 약은 다음의 환자에게는 투여하지 않는다.\n8) 말초 신경병증: 60세 이상, 당뇨병은 위험을 증가시킬 수 있다."
        "\n9) 고령자"
    )
    got = _found("elderly", "어르신이 먹어도 되나요?", _bundle(CAUTION=caution))
    assert got[0] == "이 약은 다음의 환자에게는 투여하지 않는다. 9) 고령자"


def test_ban_written_inside_consult_list_comes_first():
    caution = (
        "다음과 같은 사람은 복용하기 전에 의사와 상의할 것.\n1) 수유부 및 임부"
        "\n2) 임신하고 있을 가능성이 있는 여성(복용하지 않는 것이 바람직하다.)"
    )
    got = _found("pregnancy", "임신 중인데 먹어도 되나요?", _bundle(CAUTION=caution))
    assert "복용하지 않는 것이" in got[0]


def test_other_population_ban_is_not_used():
    caution = "임부에 대한 투여\n1) 자료가 충분하지 않다.\n2) 18세 이하의 소아에게는 투여하지 않는다."
    got = _found("pregnancy", "임신 중인데 먹어도 되나요?", _bundle(CAUTION=caution))
    assert got[0].startswith("임부에 대한 투여 1) 자료가")


def test_exception_after_ban_is_kept():
    caution = "만 2세 미만에게 투여하지 않는다. 다만, 꼭 필요한 경우 의사의 진료를 받는다. 이 약은 흰색이다."
    got = _found("child", "아이가 먹어도 되나요?", _bundle(CAUTION=caution))
    assert got[0] == "만 2세 미만에게 투여하지 않는다. 다만, 꼭 필요한 경우 의사의 진료를 받는다."


def test_context_around_ban_is_not_lost():
    caution = "소아에 대한 투여\n1) 만 2세 미만에게 투여하지 않는다.\n2) 2세 이상은 체중을 확인한다."
    got = _found("child", "아이가 먹어도 되나요?", _bundle(CAUTION=caution))
    assert "투여하지 않는다" in got[0] and any("체중을 확인한다" in t for t in got)


class TestAnswerShowsBan(TestCase):
    async def test_rule_answer_tells_child_ban(self):
        await seed_drugs()
        r = await answer_turn(ChatState(item_seqs=[B]), [], "아이는 얼마나 먹여요?")
        assert "젖먹이는 복용하지 마십시오" in r.points[0]
