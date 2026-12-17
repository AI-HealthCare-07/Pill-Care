"""운전 주의 분류 기준 (12/17 회의, app/services/driving_warning.classify_drug).

- DW-01은 '운전을 피하라·하지 마라'가 명시된 약만
- 운전 주의 문장에 졸음이 있으면 DW-02 (어지러움과 같이 있어도), 그 밖의 운전 주의는 DW-03 (넓은 의미)
- '영향이 없다·연구되지 않았다' 문장만 있으면 DW-04
문장은 실제 허가정보 원문에서 가져왔다.
"""

import pytest

from app.models.drugs import DrivingCheckStatus, DrivingCode, DrivingWarningType
from app.services.driving_warning import classify_drug, classify_sentence

C = "CAUTION"
NO_FLAGS = None


def flags(drive: bool | None, drowsy: bool | None, dizzy: bool | None) -> dict[str, bool | None]:
    return {"drive_caution": drive, "drowsiness": drowsy, "dizziness": dizzy}


def code_of(text: str, f: dict[str, bool | None] | None = NO_FLAGS) -> DrivingCode | None:
    return classify_drug({C: text}, f)[0]


@pytest.mark.parametrize(
    "sentence",
    [
        "4) 복용하는 동안 졸음이 오는 경우가 있으므로 자동차 운전 또는 기계류의 운전 조작을 피할 것.",
        "자동차 운전 또는 기계류의 운전 조작은 피하십시오.",
        "투여 중에는 운전하거나 기계를 조작하면 안 된다.",
        "이 약을 복용하는 동안 운전을 하지 않도록 한다.",
        # 지영 님이 찾은 것 (12/17): '피한다·피합니다'
        "졸음이 올 수 있으므로 자동차 운전 또는 기계류의 운전 조작을 피한다.",
        "복용하는 동안 자동차 운전 또는 기계류의 운전 조작을 피합니다.",
        "해당하는 경우 운전이나 기계 조작을 하지 않아야 한다.",
        "이 약을 사용하는 환자는 운전을 하거나 기계사용을 자제하여야 한다.",
        "1) 이 약은 졸음을 유발할 수 있으므로 이 약 복용 중에는 운전 또는 기계조작을 삼갈 것.",
        "환자들은 이 약이 어떻게 영향을 미치는지 알 때까지 위험한 기계 조작과 같은 활동을 수행하여서는 안된다.",
        # '연구되지 않았으나'가 있어도 회피 문구가 있으면 회피
        "이 약이 운전 및 기계 조작에 미치는 영향에 대해 연구되지 않았으나 이상반응으로 어지러움을 경험할 수 있는 "
        "환자는 운전 또는 기계사용을 피해야 한다.",
    ],
)
def test_avoid_wording_is_dw01(sentence: str) -> None:
    assert code_of(sentence, flags(True, True, True)) == DrivingCode.DW_01
    assert classify_sentence(sentence) == DrivingWarningType.AVOID_DRIVING


@pytest.mark.parametrize(
    "sentence",
    [
        "복용 후 졸음이 나타날 수 있으므로 운전 및 기계조작 시 주의하십시오.",
        "드물게 반수상태가 초래되므로 운전이나 기계 조작 시 주의하며, 특히 알코올과 병용 시 작용이 증대 될 수 있다.",
        # 졸음과 어지러움이 같이 있으면 졸음 (회의 결정 1)
        "졸음, 어지러움이 나타날 수 있으므로 운전 시 주의한다.",
    ],
)
def test_drowsy_caution_is_dw02(sentence: str) -> None:
    assert code_of(sentence, flags(True, None, None)) == DrivingCode.DW_02


@pytest.mark.parametrize(
    "sentence",
    [
        # 글리포르민정: 예전에는 '운전 회피 경고'로 나오던 문장
        "19) 특정 직업의 환자 : 드물게 심한 유산산증, 중증의 지연성 저혈당을 일으킬 수 있으므로 고소작업, "
        "자동차 운전 등에 종사하고 있는 환자에 투여할 경우에는 주의한다.",
        "1) 이 약 점안 후, 일시적으로 눈이 흐릿할 수 있으므로, 기계류의 조작이나 자동차 등의 운전에는 주의한다.",
        "개인의 반응에 따라 이 약은 운전 능력, 위험한 상황에서의 기계 조작 및 작업 능력을 손상시켜 반응 능력에 "
        "영향을 미칠 수 있다.",
    ],
)
def test_other_driving_caution_is_dw03(sentence: str) -> None:
    assert code_of(sentence, flags(True, False, True)) == DrivingCode.DW_03


def test_caution_without_symptom_follows_flags() -> None:
    """증상 단어 없이 주의만 있으면 졸음 Y → DW-02, 아니면 DW-03 (회의 결정 2: 넓은 의미의 운전 주의)."""
    sentence = "운전이나 위험한 기계를 조작하는 경우 주의를 요한다."
    assert code_of(sentence, flags(True, True, False)) == DrivingCode.DW_02
    assert code_of(sentence, flags(True, False, True)) == DrivingCode.DW_03
    assert code_of(sentence, flags(True, False, False)) == DrivingCode.DW_03
    assert code_of(sentence, NO_FLAGS) == DrivingCode.DW_03


@pytest.mark.parametrize(
    "sentence",
    [
        "이 약이 운전 및 기계 조작 능력에 미치는 영향은 없거나 미미할 것으로 추정된다.",
        "18) 운전 및 기계 조작 능력에 미치는 영향은 연구되지 않았다.",
        "이 약이 운전이나 기계작동능력에 영향에 대한 시험이 수행되지 않았으나 약력학적 특성에 근거할 때 "
        "영향을 미치는 것으로는 보이지 않는다.",
    ],
)
def test_no_effect_sentence_is_dw04(sentence: str) -> None:
    """회의 결정 3: 운전 관련 주의 문구가 없으므로 DW-04. 운전주의 플래그가 Y여도 보지 않는다."""
    assert classify_drug({C: sentence}, flags(True, False, None)) == (
        DrivingCode.DW_04,
        DrivingCheckStatus.NO_WARNING_TEXT,
    )
    assert classify_sentence(sentence) is None


def test_no_effect_sentence_with_drowsy_flag_is_dw02() -> None:
    """운전 문구가 없다는 뜻이지 졸음이 없다는 뜻은 아니다: 졸음 Y면 DW-02."""
    sentence = "이 약이 운전 및 기계 조작 능력에 미치는 영향은 없거나 미미할 것으로 추정된다."
    assert code_of(sentence, flags(True, True, False)) == DrivingCode.DW_02


def test_heading_alone_is_ignored() -> None:
    sections = {C: "운전 및 기계 조작에 대한 영향\n이 약이 운전 능력에 미치는 영향은 없거나 미미하다."}
    assert classify_drug(sections, flags(True, False, False))[0] == DrivingCode.DW_04


def test_avoid_sentence_wins_over_others_in_same_drug() -> None:
    sections = {
        "WARNING": "어지러움이 나타날 수 있으므로 운전 시 주의한다.",
        C: "졸음이 올 수 있으므로 운전을 피할 것.",
    }
    assert classify_drug(sections, NO_FLAGS)[0] == DrivingCode.DW_01


def test_drug_with_only_side_effect_list_uses_flags() -> None:
    """운전 문장 없이 부작용 목록만 있는 약 (LLM이 운전주의 Y를 붙인 경우 포함)."""
    side = {"SIDE_EFFECT": "신경계 : 자주 두통, 때때로 어지럼, 지각이상, 졸음"}
    assert classify_drug(side, flags(True, True, True))[0] == DrivingCode.DW_02
    assert classify_drug(side, flags(True, False, True))[0] == DrivingCode.DW_03
    assert classify_drug(side, flags(False, True, False))[0] == DrivingCode.DW_02


@pytest.mark.parametrize(
    "sentence",
    [
        "1) 운전 또는 기계조작 능력에 대한 영향에 대해 연구된 바 없다.",
        "이 약의 운전 및 기계조작에 대한 영향은 평가된 바 없다.",
        "7) 운전이나 기계조작 능력에 이 약이 미치는 효과는 연구된 바 없으나 이 약의 약리작용으로부터 "
        "이러한 능력의 손상이 예측되지는 않는다.",
        "4) 이 약물은 운전 또는 기계조작을 하는데 영향을 주지 않는다.",
        "다파글리플로진은 운전 및 기계 사용 능력에 영향을 미치지 않거나 거의 미치지 않는다.",
        "3) 시판후 자료에서 운전 및 기계조작에 대한 영향의 증거는 없었다.",
        "2) 운전 및 기계사용 능력에 대한 영향",
        "운전 및 기계 사용 시 영향에 대해 수행된 시험은 없다.",
        "5) 이 백신이 운전이나 기계 사용에 미치는 영향에 대한 연구는 수행되지 않았다.",
        "6) 운전이나 기계조작능력과 관련된 이상반응은 확인된 바 없다.",
        "11) 운전 또는 기계조작능력에 이 약이 미치는 영향과 관련된 자료는 없다.",
        "1) 운전 및 기계사용의 영향에 대한 적절한 연구가 시행된 바 없다.",
        "9) 이 약이 운전이나 기계조작에 영향을 미치는지의 여부는 알려져 있지 않다.",
        "4 기계조작이나 운전 능력에 대한 이 약의 영향은 예견할 수 없다.",
        "6) 이 약은 운전 및 기계 사용능력에 어떠한 영향도 미치지 않는다.",
        "2) 운전 또는 기계 조작 능력에 미치는 영향에 대한 연구는 수행하지 않았다.",
        "13) 소마트로핀이 운전 및 기계 조작능에 대해 영향을 미친다는 보고는 없습니다.",
        "1) 운전 및 기계조작과는 무관하다.",
        "7) 운전 및 기계 조작시에 대한 효과",
        "하지만, 가용한 자료로부터 이 약의 사용이 운전이나 기계 조작능에 영향을 미친다는 연구 근거는 없다.",
        "운전 능력 및 기계 조작에 대한 영향에 대해서는 검토되지 않았다.",
        "이 약이 운전능력이나 기계조작시에 영향을 준다는 것에 대해서는 밝혀진 바 없다.",
        "1) 운전이나 기계 조작과는 상관없다.",
        "운전이나 기계조작 능력에 대한 이 약의 영향에 대한 연구는 행해진 적이 없다.",
    ],
)
def test_more_no_effect_and_heading_forms_are_dw04(sentence: str) -> None:
    assert code_of(sentence, flags(False, False, False)) == DrivingCode.DW_04


def test_vision_wait_sentence_is_dw03() -> None:
    """회피 문구가 아니어도 시야 문장은 넓은 의미의 운전 주의 (DW-03)."""
    sentence = "만약 점안 시, 일시적으로 시야가 흐려지면, 시야가 맑아질 때까지 기다린 후, 운전과 기계사용을 해야 한다."
    assert code_of(sentence, flags(False, False, False)) == DrivingCode.DW_03


@pytest.mark.parametrize(
    "sentence",
    [
        "이 약 투여 중에는 자동차 운전 등 위험이 수반되는 기계조작을 하지 않도록 주의한다.",
        "이 약은 졸음을 유발할 수 있으므로 자동차운전 등 위험을 수반하는 기계조작을 하지 않도록 주의한다.",
        "환자는 이 기간에 운전이나 중장비를 다루는 등의 활동은 삼가도록 주의한다.",
        "운전을 피하도록 주의한다.",
    ],
)
def test_do_not_drive_with_caution_is_dw01(sentence: str) -> None:
    """'하지 않도록·삼가도록·피하도록 주의한다'는 하지 말라는 행동을 명시했으므로 회피 (12/17 확인).

    '주의하십시오'처럼 하지 말라는 말 없이 조심하라고만 한 문장은 DW-02·03 (위 테스트)."""
    assert code_of(sentence, flags(True, True, True)) == DrivingCode.DW_01


def test_no_effect_then_caution_is_caution() -> None:
    """'연구되지 않았으나, … 주의해야 한다'는 뒤쪽 주의 문장으로 본다 (졸음이 있으면 DW-02)."""
    sentence = (
        "이 약이 운전 및 기계조작에 미치는 영향에 대한 연구는 실시되지 않았으나, 혈압강하제를 복용할 때 때때로 졸음, "
        "어지러움이 나타날 수 있으므로 이 약을 투여중인 환자는 자동차 운전 또는 위험이 수반되는 기계의 조작시 주의해야 한다."
    )
    assert code_of(sentence, flags(True, False, True)) == DrivingCode.DW_02
    tail_dizzy = "운전 능력에 대한 영향은 연구된 바 없으나 어지러움이 나타날 수 있으므로 운전 시 주의한다."
    assert code_of(tail_dizzy, flags(False, False, False)) == DrivingCode.DW_03


@pytest.mark.parametrize(
    "sentence",
    [
        # 지영 님이 찾은 것 (12/17): '하지 않는다'
        "이러한 증상이 나타나는 경우 가급적이면 기계조작이나 운전을 하지 않는다.",
        "1) 이 약을 복용 후 차량 또는 기계 장치의 운전 조작을 하지 않습니다.",
        "증상이 사라질 때까지 운전을 하거나 기계를 사용하지 않을 것을 권장한다.",
        "시력이 정상으로 회복될 때까지는 운전이나 위험한 기계 조작이 권장되지 않는다는 것을 환자에게 알려야 한다.",
        "시각적 증상이 발생하면 운전이나 기계 조작과 같은 활동을 일시적으로 중지하도록 한다.",
        "잠드는 증상이 나타나면, 운전이나 잠재적 위험성이 있는 활동을 멈추고 의사와 상의해야 한다.",
    ],
)
def test_more_avoid_wording_is_dw01(sentence: str) -> None:
    assert code_of(sentence, flags(False, False, False)) == DrivingCode.DW_01


@pytest.mark.parametrize(
    "sentence",
    [
        # 피하거나 하지 말라는 대상이 운전이 아님
        "환자들은 인슐린과 병용할 때 운전 또는 기계를 조작시 저혈당을 피하기 위해 주의하여야 한다.",
        "운전이나 기계조작 시에는 용량을 초과하지 않는다.",
        "운전이나 기계조작 시에는 용량을 초과하여 복용하지 마십시오.",
    ],
)
def test_avoid_word_for_other_target_is_not_dw01(sentence: str) -> None:
    assert code_of(sentence, flags(False, False, False)) != DrivingCode.DW_01


@pytest.mark.parametrize(
    "sentence",
    [
        # '운전이나'의 '나'를 '…으나'로 오인하지 않기
        "자동차 운전이나 기계조작 등에 미치는 영향은 관찰되지 않았으나, 인플루엔자에 의한 이러한 능력 손상 가능성을 유의해야 한다.",
        # '영향이 없다는 것이 확인될 때까지 주의'는 주의
        "환자는 이 약이 운전 및 기계 조작에 부정적인 영향을 끼치지 않는다는 것이 확인될 때까지, "
        "자동차를 포함한 위험한 기계를 다룰 때 주의해야 한다.",
    ],
)
def test_no_effect_wording_that_is_still_caution(sentence: str) -> None:
    assert code_of(sentence, flags(False, False, False)) == DrivingCode.DW_03


def test_more_no_effect_wording_is_dw04() -> None:
    """'효과는 관찰되지 않았다', '장애를 일으키지 않았다'는 영향 없음."""
    for sentence in (
        "- 운전이나 기계 사용능력에 대한 효과는 관찰되지 않았다.",
        "1) 정신운동성 테스트 결과 이 약은 환자의 운전 또는 기계조작 능력에 장애를 일으키지 않았으며 "
        "진정작용도 유발하지 않았다.",
    ):
        assert code_of(sentence, flags(False, False, False)) == DrivingCode.DW_04


def test_blurred_vision_and_sedative_drug_are_not_drowsiness() -> None:
    """'시야몽롱'은 시야 증상, '진정제'는 약 이름이라 졸음이 아님."""
    blurred = "복용 후 시야몽롱, 눈부심 등이 나타날 수 있으므로 운전 및 기계조작 시 주의하십시오."
    assert code_of(blurred, flags(False, False, False)) == DrivingCode.DW_03
    sedative = "다른 진정제와 병용할 경우 운전 및 기계조작 능력에 영향을 줄 수 있으므로 주의한다."
    assert code_of(sedative, flags(False, False, False)) == DrivingCode.DW_03
