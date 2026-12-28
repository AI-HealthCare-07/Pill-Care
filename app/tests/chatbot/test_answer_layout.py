import pytest

from app.apis.v1.voice_routers import parse_number
from app.services.chatbot.generate import rule_answer
from app.services.chatbot.retrieve import mandatory_warnings
from app.services.chatbot.text_utils import plain_text, without_repeats
from app.services.chatbot.types import ChatState, DrugInfo
from app.services.chatbot.validate import has_forbidden


def _bundle(**texts: str) -> dict:
    return {"item_seq": "1", "item_name": "시험정", "texts": {k: {"raw_text": v} for k, v in texts.items()}}


def test_plain_text_removes_markdown_and_table_marks():
    text = "## 제목\n|---|---|\n| 피부 | 발진 |\n- **주의**하세요\n5) 1정"
    assert plain_text(text) == "제목\n피부 · 발진\n주의하세요\n5) 1정"


def test_without_repeats_drops_same_sentence():
    summary, points = without_repeats(
        "운전을 피하세요 [1]. 운전을 피하세요 [2].", ["운전을 피하세요.", "상담하세요.", "상담하세요."]
    )
    assert summary == "운전을 피하세요 [1]." and points == ["상담하세요."]


def test_mandatory_alcohol_warning_puts_prohibition_first():
    got = mandatory_warnings(
        _bundle(
            WARNING="매일 세잔 이상 술을 마시는 사람은 의사와 상의해야 한다.",
            CAUTION="알코올 분해에 대한 설명이다. 복용 중에는 음주하지 마십시오.",
        ),
        "alcohol",
    )
    assert [e.text for e in got] == [
        "복용 중에는 음주하지 마십시오.",
        "매일 세잔 이상 술을 마시는 사람은 의사와 상의해야 한다.",
    ]


def test_mandatory_alcohol_warning_keeps_the_harm_in_next_sentence():
    ask = "매일 세잔 이상 정기적으로 술을 마시는 사람은 의사와 상의해야 한다."
    harm = "이러한 사람이 이 약을 복용하면 간손상이 유발될 수 있다."
    got = mandatory_warnings(_bundle(WARNING=f"{ask} {harm} 이러한 증상은 드물다."), "alcohol")
    assert [e.text for e in got] == [f"{ask} {harm}"]


def test_mandatory_alcohol_warning_reads_other_source():
    # 허가정보와 e약은요에 같은 섹션이 있으면 허가정보만 쓰는데, 음주 금지는 e약은요에만 있기도 하다
    bundle = {
        **_bundle(CAUTION="알코올을 복용한 사람은 의사와 상의할 것."),
        "other_texts": [{"section": "CAUTION", "text_id": 7, "raw_text": "복용 중에 음주하지 마십시오."}],
    }
    got = mandatory_warnings(bundle, "alcohol")
    assert [e.text for e in got] == ["복용 중에 음주하지 마십시오.", "알코올을 복용한 사람은 의사와 상의할 것."]
    assert got[0].text_id == 7
    assert mandatory_warnings(bundle, "interaction") == []


def test_mandatory_interaction_warning_only_for_its_topic():
    bundle = _bundle(INTERACTION="MAO억제제를 복용하고 있는 사람은 이 약을 복용하지 마십시오.")
    assert [e.section for e in mandatory_warnings(bundle, "interaction")] == ["INTERACTION"]
    assert mandatory_warnings(bundle, "dosage") == []


def test_rule_answer_gives_actions_when_originals_are_folded():
    drug = DrugInfo(
        item_seq="1",
        item_name="시험정",
        driving_class="DW-01",
        has_driving_warning=True,
        has_drowsiness=True,
        has_alcohol=False,
    )
    out = rule_answer(ChatState(), [drug], [], "driving", shown=("운전하지 마십시오.",))
    assert "운전하지 마세요" in out.summary and not has_forbidden(out.summary)
    assert len(out.points) == 2 and not any(p.startswith("[") for p in out.points)


def test_without_repeats_keeps_different_numbers():
    assert without_repeats("1회 1.5 mg입니다. 1회 15 mg입니다.", [])[0] == "1회 1.5 mg입니다. 1회 15 mg입니다."


@pytest.mark.parametrize("sentence", ["음주해서는 아니 된다.", "음주를 삼간다.", "술을 마시지 않는다."])
def test_mandatory_alcohol_forbidding_forms(sentence):
    assert mandatory_warnings(_bundle(CAUTION=sentence), "alcohol")


@pytest.mark.parametrize(
    "sentence", ["식사와 함께 복용하면 위장장애를 피할 수 있다.", "병용투여는 약효에 영향을 미치지 않는다."]
)
def test_mandatory_interaction_ignores_non_warnings(sentence):
    assert not mandatory_warnings(_bundle(INTERACTION=sentence), "interaction")


def test_voice_number_only_for_selection():
    assert [parse_number(t) for t in ("2번", "세 번째", "3번 질문 알려줘", "둘")] == [2, 3, 3, 2]
    assert [parse_number(t) for t in ("하루에 3번 먹어야 해", "2시간 뒤에 운전해도 돼", "타이레놀 500 먹어도 돼")] == [
        None
    ] * 3
