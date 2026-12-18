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


@pytest.mark.parametrize(
    ("sentence", "expected"),
    [
        ("위장장애(속쓰림), 어지럼, 두통이 나타날 수 있다.", DrivingWarningType.DIZZINESS_VISION),
        ("드물게 전신권태감, 현기가 나타날 수 있다.", DrivingWarningType.DIZZINESS_VISION),
        ("드물게 현훈이 나타날 수 있다.", DrivingWarningType.DIZZINESS_VISION),
        ("정신신경계: 때때로 졸림, 두통이 나타날 수 있다.", DrivingWarningType.DROWSINESS),
        ("졸음, 기면 등이 나타날 수 있다.", DrivingWarningType.DROWSINESS),
        ("이 약을 복용하는 동안 운전 또는 중장비 조작을 피해야 한다.", DrivingWarningType.AVOID_DRIVING),
        ("투여 중에는 운전하거나 기계를 조작하면 안 된다.", DrivingWarningType.AVOID_DRIVING),
    ],
)
def test_missed_expressions_are_found(sentence: str, expected: DrivingWarningType) -> None:
    assert classify_sentence(sentence) == expected


@pytest.mark.parametrize(
    "sentence",
    [
        "혈전이 생기면 이 약의 투여를 중지한다.",
        "자기면역성 용혈성 빈혈이 보고되었다.",
        "세파졸린나트륨을 투여한 환자에서 발진이 보고되었다.",
        "기관계별 이상반응 발현기관별로 다음과 같다.",
        "효능발현기간을 고려하여 투여한다.",
    ],
)
def test_words_inside_other_words_are_not_symptoms(sentence: str) -> None:
    assert classify_sentence(sentence) is None
