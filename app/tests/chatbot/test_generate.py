from unittest.mock import AsyncMock

from app.services.chatbot import llm
from app.services.chatbot.generate import (
    build_user_prompt,
    generate,
    rule_answer,
    to_answer_text,
    with_stop_original,
)
from app.services.chatbot.types import AnswerOut, ChatState, DrugInfo, Evidence

ST = ChatState(symptoms=["콧물"], driving_planned=True, driving_time="야간")
DRUG_A = DrugInfo(
    item_seq="1",
    item_name="A감기약",
    driving_class="DW-02",
    has_driving_warning=True,
    has_drowsiness=True,
    has_alcohol=False,
)
DRUG_B = DrugInfo(
    item_seq="2",
    item_name="B소화정",
    driving_class="DW-04",
    has_driving_warning=False,
    has_drowsiness=False,
    has_alcohol=False,
)
EV_A_DROWSY = Evidence(
    item_seq="1",
    item_name="A감기약",
    text_id=10,
    section="CAUTION",
    text="졸음을 유발할 수 있으므로 운전을 하지 않는다.",
    score=4,
)
EV_A_FOOD = Evidence(
    item_seq="1",
    item_name="A감기약",
    text_id=11,
    section="CAUTION",
    text="자몽주스와 함께 복용 시 혈중농도가 증가한다.",
    score=2,
)


def test_rule_answer_mentions_prior_night_driving():
    a = rule_answer(ST, [DRUG_A], [EV_A_DROWSY], "drowsy")
    assert a.summary.startswith("⚠ A감기약") and "야간 운전" in a.summary
    assert a.points[0].startswith("[1]") and len(a.points) <= 3


def test_rule_answer_for_non_driving_intent():
    a = rule_answer(ChatState(), [DRUG_A], [EV_A_FOOD], "food")
    assert a.summary == "A감기약의 공식 문서에서 찾은 내용이에요."
    assert "자몽" in a.points[0] and a.points[-1] == "정확한 판단은 의사·약사와 상담하세요."


def test_rule_answer_driving_intent_without_warning_is_not_alarm():
    a = rule_answer(ChatState(), [DRUG_B], [], "driving")
    assert not a.summary.startswith("⚠")


async def test_generate_uses_llm_output(monkeypatch):
    monkeypatch.setattr(
        llm,
        "parse",
        AsyncMock(
            return_value=AnswerOut(
                summary="자몽 주스는 피하는 편이 좋아요 [1].", points=["복용 중에는 자몽을 피하세요."]
            )
        ),
    )
    monkeypatch.setattr(llm, "last_model", "claude-opus-5-5")
    g = await generate(ST, [DRUG_A], [EV_A_FOOD], "자몽 주스 마셔도 돼요?", [])
    assert g.summary.startswith("자몽 주스") and g.points == ["복용 중에는 자몽을 피하세요."]
    assert g.engine == "claude-opus-5-5"


async def test_generate_passes_history_and_prompt(monkeypatch):
    mock = AsyncMock(return_value=None)
    monkeypatch.setattr(llm, "parse", mock)
    history = [{"role": "user", "content": "콧물이 나요"}, {"role": "assistant", "content": "약 이름을 알려주세요."}]
    await generate(ST, [DRUG_A], [EV_A_DROWSY], "졸려요?", history)
    msgs = mock.call_args.kwargs["messages"]
    assert msgs[:2] == history and "[질문]" in msgs[-1]["content"]
    assert mock.call_args.kwargs["max_tokens"] == 2000


async def test_generate_drops_only_forbidden_points(monkeypatch, caplog):
    # 행동 안내 한 줄이 금지 표현에 걸려도 LLM 답 전체를 버리지 않고 그 줄만 뺀다
    points = ["운전해도 됩니다.", "술과 함께 복용하지 마세요 [1].", "졸리면 운전을 미루세요."]
    monkeypatch.setattr(llm, "parse", AsyncMock(return_value=AnswerOut(summary="주의가 있어요 [1].", points=points)))
    monkeypatch.setattr(llm, "last_model", "claude-opus-5-5")
    g = await generate(ST, [DRUG_A], [EV_A_DROWSY], "운전 돼요?", [])
    assert g.engine == "claude-opus-5-5"
    assert g.summary == "주의가 있어요 [1]." and g.points == ["졸리면 운전을 미루세요."]
    assert "운전해도 됩니다" in caplog.text and "복용하지 마세요" in caplog.text


async def test_generate_falls_back_when_summary_is_forbidden(monkeypatch, caplog):
    out = AnswerOut(summary="증상이 나타나면 즉시 복용을 중지하라는 문구가 있습니다 [1].", points=["쉬세요."])
    monkeypatch.setattr(llm, "parse", AsyncMock(return_value=out))
    g = await generate(ST, [DRUG_A], [EV_A_DROWSY], "운전 돼요?", [])
    assert g.engine == "rule" and "복용을 중지" not in g.summary
    assert "규칙 기반으로 바꿈" in caplog.text and "복용을 중지" in caplog.text


async def test_generate_blocks_permission_words(monkeypatch):
    # 결론에서 대신 허락하면 규칙 답변으로 바꾸고, 행동 안내에서는 그 줄만 뺀다
    out = AnswerOut(summary="이 약을 드신 뒤 운전할 수 있습니다 [1].", points=["쉬세요."])
    monkeypatch.setattr(llm, "parse", AsyncMock(return_value=out))
    g = await generate(ST, [DRUG_A], [EV_A_DROWSY], "운전 돼요?", [])
    assert g.engine == "rule" and "운전할 수 있습니다" not in g.summary

    points = ["함께 복용해도 됩니다.", "운전할 수 있는지 의사에게 확인하세요."]
    monkeypatch.setattr(llm, "parse", AsyncMock(return_value=AnswerOut(summary="주의가 있어요 [1].", points=points)))
    g = await generate(ST, [DRUG_A], [EV_A_DROWSY], "운전 돼요?", [])
    assert g.summary == "주의가 있어요 [1]." and g.points == ["운전할 수 있는지 의사에게 확인하세요."]


def test_system_prompt_names_forbidden_wording():
    from app.services.chatbot.generate import CHAT_SYSTEM

    assert "복용하지 마세요" in CHAT_SYSTEM and "의사, 약사와 상의하세요" in CHAT_SYSTEM
    assert "'운전할 수 있습니다'" in CHAT_SYSTEM and "'복용해도 됩니다'" in CHAT_SYSTEM
    assert "'참고 문서'" in CHAT_SYSTEM  # 근거가 비었을 때 내부 용어를 사용자에게 말하지 않게


async def test_generate_falls_back_on_none(monkeypatch):
    monkeypatch.setattr(llm, "parse", AsyncMock(return_value=None))
    assert (await generate(ST, [DRUG_A], [EV_A_DROWSY], "q", [])).engine == "rule"


def test_to_answer_text():
    assert to_answer_text("요약", ["가", "나"]) == "요약\n· 가\n· 나"
    assert to_answer_text("요약", []) == "요약"


def test_build_user_prompt_contains_blocks():
    p = build_user_prompt(ST, [DRUG_A], [EV_A_DROWSY], "졸려요?")
    assert p.index("[사용자 상황]") < p.index("[약 정보]") < p.index("[참고 문서]") < p.index("[질문]")
    assert "[1] A감기약" in p and "야간" in p


def test_clip_never_cuts_inside_a_number():
    import re

    from app.services.chatbot.generate import clip

    text = "가" * 102 + " 주 3회, 1회 체중 kg당 50단위를 투여한다. 이후 유지한다."
    assert text.index("50단위") < 120 < text.index("50단위") + 4  # 120자가 숫자 한가운데
    out = clip(text, 120)
    assert out.endswith("…") and not re.search(r"\d…$", out) and "kg당 5…" not in out
    assert len(out) <= 121


def test_clip_keeps_short_text():
    from app.services.chatbot.generate import clip

    assert clip("짧은 문장이다.", 120) == "짧은 문장이다."


def test_rule_answer_without_evidence_says_not_found():
    a = rule_answer(ChatState(), [DRUG_B], [], "dosage")
    assert "확인되지 않습니다" in a.summary


def test_prompt_includes_driving_class_label():
    p = build_user_prompt(ST, [DRUG_A], [], "졸려요?")
    assert "DW-02" in p and "졸음·진정 관련 주의" in p and "허가 상태" not in p


def test_rule_answer_names_driving_class():
    a = rule_answer(ChatState(), [DRUG_A], [EV_A_DROWSY], "driving")
    assert "졸음 주의" in a.summary


def test_prompt_uses_korean_section_labels():
    rule = Evidence(
        item_seq="1", item_name="A감기약", section="DOSAGE_RULE", text="성인: 1회 1정", score=10, dosage_id=7
    )
    p = build_user_prompt(ST, [DRUG_A], [EV_A_DROWSY, rule], "몇 번 먹어요?")
    assert "[1] A감기약 / 주의사항:" in p and "[2] A감기약 / 용법 규칙: 성인: 1회 1정" in p
    assert "CAUTION" not in p and "DOSAGE_RULE" not in p


def test_rule_answer_no_caution_drug_with_drowsy_word_is_not_contradictory():
    # DW-04(주의 없음)인데 원문에 졸음 단어만 있는 약: '(주의 없음): 주의사항이 있습니다' 같은 모순 문장을 만들지 않는다
    drowsy_word_only = DRUG_B.model_copy(update={"has_drowsiness": True})
    a = rule_answer(ChatState(), [drowsy_word_only], [], "drowsy")
    assert "주의 없음" not in a.summary and not a.summary.startswith("⚠")
    assert "B소화정: 운전 주의 문구는 없지만 공식 문서에 졸음 관련 내용이 있습니다." in a.summary


def test_rule_answer_mixes_warned_and_drowsy_word_only_drugs():
    drowsy_word_only = DRUG_B.model_copy(update={"has_drowsiness": True})
    a = rule_answer(ChatState(), [DRUG_A, drowsy_word_only], [], "driving")
    assert a.summary.startswith("⚠ A감기약(졸음 주의): 운전 관련 주의사항이 있습니다.")
    assert "B소화정(" not in a.summary


def test_prompt_marks_unanalyzed_drug():
    unanalyzed = DRUG_B.model_copy(update={"driving_class": ""})
    p = build_user_prompt(ChatState(), [unanalyzed], [], "운전해도 돼요?")
    assert "운전주의 분류 없음 (분석 전)" in p and "주의 없음" not in p


EV_STOP = Evidence(
    item_seq="1",
    item_name="A감기약",
    text_id=12,
    section="CAUTION",
    text="다음과 같은 경우 이 약의 복용을 즉각 중지하고 의사, 치과의사, 약사와 상의할 것. 상담 시 가능한 한 이 첨부문서를 소지할 것.",
    score=3,
)


def test_stop_original_goes_right_under_consult_point():
    points = ["졸리면 운전을 미루세요 [1].", "이상 증상이 나타나면 의사, 약사와 상의하세요 [2].", "물과 함께 드세요."]
    out = with_stop_original("주의가 있어요 [1].", points, [EV_A_DROWSY, EV_STOP])
    assert out[:2] == points[:2] and out[3] == points[2]
    assert (
        out[2] == "주의사항 원문 [2]: 다음과 같은 경우 이 약의 복용을 즉각 중지하고 의사, 치과의사, 약사와 상의할 것."
    )


def test_stop_original_after_summary_goes_first():
    out = with_stop_original("증상이 나타나면 의사, 약사와 상의하세요 [1].", ["쉬세요."], [EV_STOP])
    assert out[0].startswith("주의사항 원문 [1]: ") and out[1] == "쉬세요."


def test_stop_original_only_once_and_only_when_cited():
    two = ["의사, 약사와 상의하세요 [1].", "약사와 상의하세요 [1]."]
    assert len(with_stop_original("요약", two, [EV_STOP])) == 3
    # 상의 문장이 복용 중지 원문이 없는 문서를 인용했거나, 번호가 없거나, 상의 문장이 아니면 붙이지 않는다
    assert with_stop_original("요약", ["의사, 약사와 상의하세요 [1]."], [EV_A_DROWSY, EV_STOP]) == [
        "의사, 약사와 상의하세요 [1]."
    ]
    assert with_stop_original("요약", ["의사, 약사와 상의하세요."], [EV_STOP]) == ["의사, 약사와 상의하세요."]
    assert with_stop_original("요약", ["운전을 미루세요 [1]."], [EV_STOP]) == ["운전을 미루세요 [1]."]
    assert with_stop_original("요약", ["의사와 상의하세요 [9]."], [EV_STOP]) == ["의사와 상의하세요 [9]."]


async def test_generate_adds_stop_original_to_llm_answer(monkeypatch):
    out = AnswerOut(summary="주의가 있어요 [1].", points=["이런 증상이 나타나면 의사, 약사와 상의하세요 [1]."])
    monkeypatch.setattr(llm, "parse", AsyncMock(return_value=out))
    monkeypatch.setattr(llm, "last_model", "claude-opus-5-5")
    g = await generate(ST, [DRUG_A], [EV_STOP], "q", [])
    assert g.engine == "claude-opus-5-5" and len(g.points) == 2 and "즉각 중지" in g.points[1]


def test_stop_original_takes_only_the_stop_sentence():
    ev = EV_STOP.model_copy(
        update={
            "text": "1) 정해진 용법을 지킬 것. 2) 발진이 나타나면 복용을 즉시 중지하고 의사와 상의할 것. 3) 보관에 주의할 것."
        }
    )
    out = with_stop_original("요약", ["의사, 약사와 상의하세요 [1]."], [ev])
    assert out[1] == "주의사항 원문 [1]: 2) 발진이 나타나면 복용을 즉시 중지하고 의사와 상의할 것."


def test_stop_original_long_sentence_keeps_stop_words():
    long_list = ", ".join(["위부불쾌감", "설사", "변비", "발진", "발적", "구역", "구토", "묽은 변"] * 4)
    ev = EV_STOP.model_copy(
        update={"text": f"{long_list} 등의 증상이 나타나는 경우 이 약의 복용을 즉각 중지하고 의사, 약사와 상의할 것."}
    )
    line = with_stop_original("요약", ["의사, 약사와 상의하세요 [1]."], [ev])[1]
    assert line.startswith("주의사항 원문 [1]: …") and "복용을 즉각 중지" in line
    assert len(line) <= len("주의사항 원문 [1]: ") + 121


def test_prompt_keeps_alcohol_ban_clear():
    """원문이 술을 함께 하지 말라고 하면 '확인하세요'로 약하게 바꾸지 않게 한다. 상의·주의만 말하는 약은 그대로 둔다."""
    from app.services.chatbot.generate import CHAT_SYSTEM

    assert "이 약을 드시는 동안 술을 마시지 마세요 [n]" in CHAT_SYSTEM
    assert "상의나 주의만 말하거나" in CHAT_SYSTEM
