import pytest

from app.services.chatbot.types import DrugInfo
from app.services.chatbot.validate import (
    DRIVING_LABELS,
    NO_DRIVING_TEXT_NOTICE,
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
        "DW-01": "운전 회피",
        "DW-02": "졸음 주의",
        "DW-03": "운전 관련 증상 주의",
        "DW-04": "확인 필요",
    }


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
