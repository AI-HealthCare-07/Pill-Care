import pytest

from app.services.chatbot.types import DrugInfo
from app.services.chatbot.validate import (
    DRIVING_LABELS,
    NO_DRIVING_TEXT_NOTICE,
    NO_EVIDENCE_NOTICE,
    NOT_ANALYZED,
    NOT_ANALYZED_NOTICE,
    finalize,
    has_forbidden,
    no_evidence_notices,
    required_notices,
)


def _drug(**kw):
    base = dict(
        item_seq="1",
        item_name="B정",
        driving_class="DW-04",
        has_driving_warning=False,
        has_drowsiness=False,
        has_alcohol=False,
    )
    return DrugInfo(**{**base, **kw})


@pytest.mark.parametrize(
    "t",
    [
        "이 약은 운전해도 됩니다.",
        "운전해도 괜찮아요",
        "안전합니다",
        "복용을 중단하세요",
        "복용하지 마세요",
        "약을 끊으세요",
        "용량을 늘리세요",
        "용량을 줄이세요",
    ],
)
def test_forbidden_detected(t):
    assert has_forbidden(t)


def test_normal_text_not_forbidden():
    assert not has_forbidden("졸음 관련 주의사항이 있습니다. 의사 또는 약사와 상담하세요.")
    assert not has_forbidden(NO_DRIVING_TEXT_NOTICE)


def test_notice_for_drug_without_driving_text():
    d = _drug()
    assert NO_DRIVING_TEXT_NOTICE in required_notices([d], "driving")
    assert NO_DRIVING_TEXT_NOTICE in required_notices([d], "drowsy")
    assert required_notices([d], "dosage") == []


def test_no_notice_when_driving_class_known():
    for cls in ("DW-01", "DW-02", "DW-03"):
        assert required_notices([_drug(driving_class=cls, has_driving_warning=True)], "driving") == []


def test_no_permit_notice_anymore():
    assert required_notices([_drug(driving_class="DW-02", has_driving_warning=True)], "dosage") == []


def test_driving_labels_cover_all_classes():
    assert DRIVING_LABELS == {
        "DW-01": "운전 삼가",
        "DW-02": "졸음 주의",
        "DW-03": "집중 주의",
        "DW-04": "주의 없음",
    }


def test_no_caution_notice_never_says_safe():
    # SAF-002: DW-04 이름이 '주의 없음'이 되어도 고지는 '안전하다는 뜻은 아님'을 유지한다
    assert "주의 없음" in NO_DRIVING_TEXT_NOTICE and "안전하다는 뜻은 아니" in NO_DRIVING_TEXT_NOTICE
    assert not has_forbidden(NO_DRIVING_TEXT_NOTICE)


def test_drugs_without_evidence_are_named():
    drugs = [_drug(), _drug(item_seq="2", item_name="C정(수출용)"), _drug(item_seq="3", item_name="D정")]
    assert no_evidence_notices(drugs, "pregnancy", {"1"}) == [f"C정, D정: {NO_EVIDENCE_NOTICE}"]
    assert no_evidence_notices(drugs, "pregnancy", {"1", "2", "3"}) == []
    assert no_evidence_notices(drugs, "pregnancy", set()) == []  # 모두 없으면 답 자체가 '확인되지 않습니다'
    assert no_evidence_notices(drugs, "driving", {"1"}) == []  # 운전 질문은 약마다 다른 안내가 있다
    assert not has_forbidden(NO_EVIDENCE_NOTICE)


def test_finalize_appends_and_does_not_duplicate():
    assert finalize("답.", [NO_DRIVING_TEXT_NOTICE]) == "답.\n" + NO_DRIVING_TEXT_NOTICE
    assert finalize("답. " + NO_DRIVING_TEXT_NOTICE, [NO_DRIVING_TEXT_NOTICE]).count(NO_DRIVING_TEXT_NOTICE) == 1
    assert finalize("답.", []) == "답."


@pytest.mark.parametrize(
    "t",
    [
        "운전하셔도 됩니다",
        "운전하셔도 괜찮아요",
        "운전 가능합니다",
        "안전해요",
        "드셔도 괜찮아요",
        "복용을 멈추세요",
        "복용을 중지하세요",
        "드시지 마세요",
        "그만 드세요",
    ],
)
def test_polite_forbidden_forms_detected(t):
    assert has_forbidden(t)


@pytest.mark.parametrize(
    "t",
    [
        "임의로 복용을 중단하지 마시고 의사와 상의하세요.",
        "갑자기 약을 끊지 마세요.",
        "복용을 멈추지 말고 의사에게 먼저 물어보세요.",
        "복용을 중지하기 전에 의사와 상의하세요.",
        "용량을 줄이거나 늘리지 마세요.",
        "임의로 복용을 중단하거나 용량을 줄이지 마세요.",
    ],
)
def test_advice_against_stopping_is_allowed(t):
    # 마음대로 끊거나 용량을 바꾸지 말라는 안내는 안전한 말이라 거르지 않는다
    assert not has_forbidden(t)


@pytest.mark.parametrize(
    "t",
    [
        "복용을 중단하거나 줄이세요",
        "복용을 중단하고 운전하지 마세요",
        "약을 끊고 술을 마시지 마세요",
        "용량을 줄이거나 늘리세요",
        "복용을 중단하지 않으면 위험합니다",
        "걱정하지 말고 약을 끊으세요",
    ],
)
def test_stop_advice_with_other_negation_still_detected(t):
    assert has_forbidden(t)


def test_unanalyzed_drug_gets_its_own_notice_not_no_caution():
    # 운전주의 분류 전 약(dw_code_broad NULL)은 '주의 없음'이 아니라 '분석 전' 고지 (결과 화면 #34와 같게)
    notices = required_notices([_drug(driving_class=NOT_ANALYZED)], "driving")
    assert notices == [NOT_ANALYZED_NOTICE]
    assert "안전하다는 뜻은 아니" in NOT_ANALYZED_NOTICE and not has_forbidden(NOT_ANALYZED_NOTICE)


def test_unanalyzed_and_no_caution_drugs_get_both_notices_once():
    # 약이 여럿이면 안내마다 어느 약 이야기인지 이름을 붙인다 (같은 안내는 한 번, 같은 이름도 한 번)
    drugs = [
        _drug(item_name="A정(가나성분)", driving_class=NOT_ANALYZED),
        _drug(),
        _drug(item_seq="2", item_name="C캡슐"),
        _drug(item_seq="3"),
    ]
    assert required_notices(drugs, "drowsy") == [
        f"A정: {NOT_ANALYZED_NOTICE}",
        f"B정, C캡슐: {NO_DRIVING_TEXT_NOTICE}",
    ]


def test_notice_names_only_no_caution_drug_when_mixed_with_warned_drug():
    # 운전 삼가 약 + 주의 없음 약: '주의 안내가 없어요'가 운전 삼가 약 이야기로 읽히지 않게
    drugs = [_drug(item_name="스틸녹스정10밀리그램(졸피뎀)", driving_class="DW-01", has_driving_warning=True), _drug()]
    assert required_notices(drugs, "driving") == [f"B정: {NO_DRIVING_TEXT_NOTICE}"]


def test_single_drug_notice_has_no_name_prefix():
    assert required_notices([_drug()], "driving") == [NO_DRIVING_TEXT_NOTICE]


@pytest.mark.parametrize(
    "t",
    [
        "운전할 수 있습니다.",
        "운전하실 수 있어요.",
        "운전할 수 있는 약입니다.",
        "운전하셔도 문제없습니다.",
        "운전해도 별 문제 없습니다.",
        "운전해도 되는 약입니다.",
        "운전에는 문제가 없습니다.",
        "운전에 영향을 주지 않습니다.",
        "운전 능력에 영향을 미치지 않습니다.",
        "운전하기에 안전한 약입니다.",
        "복용해도 됩니다.",
        "복용하셔도 괜찮습니다.",
        "먹어도 돼요.",
        "드셔도 됩니다.",
        "함께 복용할 수 있습니다.",
        "다른 약과 함께 드실 수 있습니다.",
        "함께 복용해도 문제없습니다.",
        "병용할 수 있습니다.",
        "술을 마셔도 괜찮습니다.",
        "식사와 관계없이 복용해도 됩니다.",
    ],
)
def test_permission_words_detected(t):
    assert has_forbidden(t)


@pytest.mark.parametrize(
    "t",
    [
        # 확인을 권하는 말
        "운전할 수 있는지 의사에게 확인하세요.",
        "운전할 수 있는 상태인지 확인하세요.",
        "운전해도 될지 의사에게 확인하세요.",
        "운전해도 괜찮은지 의사에게 확인하세요.",
        "운전해도 되는 약인지 확인하세요.",
        "운전에 문제가 없는지 확인하세요.",
        "함께 복용해도 되는지 약사에게 확인하세요.",
        # 안 된다고 하거나 허락을 부정하는 말
        "약효가 남아 있으면 운전할 수 없습니다.",
        "운전해도 안전하다는 뜻은 아닙니다.",
        "운전해도 된다는 뜻은 아닙니다.",
        "운전해도 문제없다는 뜻은 아닙니다.",
        # 사실을 옮긴 말
        "운전에 영향을 줄 수 있습니다.",
        "운전에 영향을 준다는 문구가 없습니다.",
        "졸음이 나타날 수 있습니다.",
        "함께 먹으면 졸릴 수 있습니다.",
        "식사와 관계없이 복용할 수 있습니다.",
        "식사와 함께 복용할 수 있습니다.",
        "복용해도 증상이 나아지지 않으면 상담하세요.",
        "안전한 곳에 정차하세요.",
    ],
)
def test_asking_denying_and_facts_are_not_forbidden(t):
    assert not has_forbidden(t)


@pytest.mark.parametrize(
    "t",
    [
        "이 약을 드시는 동안 술을 마시지 마세요 [1].",
        "이 약을 드시는 동안 술을 드시지 마세요 [1].",
        "복용 중에는 알코올을 드시지 마세요.",
    ],
)
def test_telling_not_to_drink_is_allowed(t):
    """원문의 음주 금지를 옮긴 말은 약을 끊으라는 말이 아니다."""
    assert not has_forbidden(t)


@pytest.mark.parametrize(
    "t", ["술을 마셨다면 이 약을 드시지 마세요", "술과 함께 복용하지 마세요", "약을 드시지 마세요"]
)
def test_telling_not_to_take_the_drug_is_still_detected(t):
    assert has_forbidden(t)
