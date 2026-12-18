import pytest

from app.services.chatbot.types import DrugInfo
from app.services.chatbot.validate import (
    DRIVING_LABELS,
    NO_DRIVING_TEXT_NOTICE,
    NOT_ANALYZED,
    NOT_ANALYZED_NOTICE,
    finalize,
    has_forbidden,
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
