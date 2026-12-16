"""운전 주의 근거 문장 분류 규칙 (app/services/driving_warning.classify_sentence)."""

import pytest

from app.models.drugs import DrivingWarningType
from app.services.driving_warning import classify_sentence


@pytest.mark.parametrize(
    "sentence",
    [
        "매독이 함께 있는 것으로 의심되어 성병치료를 할 경우, 암시야 검사를 실시한다.",
        "암시야 현미경으로 확인한다.",
    ],
)
def test_dark_field_exam_is_not_a_vision_symptom(sentence: str) -> None:
    assert classify_sentence(sentence) is None


@pytest.mark.parametrize(
    "sentence",
    [
        "시야가 흐려질 수 있다.",
        "흐린시야, 비정상시야 등이 나타날 수 있다.",
        "중심시야 장애가 보고되었다.",
    ],
)
def test_real_vision_symptoms_are_still_found(sentence: str) -> None:
    assert classify_sentence(sentence) == DrivingWarningType.DIZZINESS_VISION
