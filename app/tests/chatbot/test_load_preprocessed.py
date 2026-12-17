"""scripts/load_preprocessed.py 변환 규칙과 원문 출처 우선순위."""

from tortoise.contrib.test import TestCase

from app.models.drugs import DrivingCheckStatus, DrivingCode, Drug, DrugText, TextSection, TextSource
from app.services.driving_warning import classify_drug
from app.services.drug_text import load_sections
from scripts.load_preprocessed import split_list, split_precautions, to_decimal, to_int

PRECAUTIONS = """1. 경고
1) 매일 3잔 이상 술을 마시는 사람은 의사와 상의할 것.
2. 다음 환자에는 투여하지 말 것.
1) 과민반응 환자
3. 이상반응
1) 졸음이 나타날 수 있다.
4. 상호작용
1) 와파린과 병용 시 주의
5. 임부에 대한 투여
임부에는 투여하지 않는다."""


def test_precautions_are_split_by_numbered_titles() -> None:
    sections = dict(split_precautions(PRECAUTIONS))

    assert sections[TextSection.WARNING] == "1) 매일 3잔 이상 술을 마시는 사람은 의사와 상의할 것."
    assert sections[TextSection.SIDE_EFFECT] == "1) 졸음이 나타날 수 있다."
    assert sections[TextSection.INTERACTION] == "1) 와파린과 병용 시 주의"
    # 주의사항 블록은 제목을 남기고 이어 붙인다
    assert (
        sections[TextSection.CAUTION]
        == "다음 환자에는 투여하지 말 것.\n1) 과민반응 환자\n임부에 대한 투여\n임부에는 투여하지 않는다."
    )


def test_precautions_without_titles_go_to_caution() -> None:
    assert split_precautions("  졸음이 올 수 있으니 주의  ") == [(TextSection.CAUTION, "졸음이 올 수 있으니 주의")]


def test_driving_code_from_flags_when_text_has_no_driving_sentence() -> None:
    """원문에 운전 문장이 없으면 플래그로 (12/17 회의: 운전주의 Y만으로는 DW-01이 아님)."""

    def code(d, s, z):
        return classify_drug({}, {"drive_caution": d, "drowsiness": s, "dizziness": z})

    assert code(True, True, True) == (DrivingCode.DW_02, DrivingCheckStatus.WARNING_FOUND)
    assert code(True, False, False) == (DrivingCode.DW_03, DrivingCheckStatus.WARNING_FOUND)
    assert code(False, True, True) == (DrivingCode.DW_02, DrivingCheckStatus.WARNING_FOUND)
    assert code(None, None, True) == (DrivingCode.DW_03, DrivingCheckStatus.WARNING_FOUND)
    assert code(False, False, False) == (DrivingCode.DW_04, DrivingCheckStatus.NO_WARNING_TEXT)
    # Y 없이 빈 값이 섞이면 '문구 없음'이라고 단정하지 않는다
    assert code(False, None, False) == (None, DrivingCheckStatus.NOT_ANALYZED)


def test_value_parsing() -> None:
    assert split_list("두통 | 구역,구토 |  | 두통") == ["두통", "구역,구토"]
    assert to_int("24시간") == 24
    assert to_int("12~24") is None
    assert to_decimal("0.5") is not None
    assert to_decimal("1~2") is None


class TestSourcePriority(TestCase):
    async def test_permit_text_is_used_before_e_yak(self) -> None:
        drug = await Drug.create(item_seq="900000001", item_name="테스트정", item_name_normalized="테스트정")
        # e약은요가 먼저 들어가 있어도 허가정보 원문을 쓴다
        await DrugText.create(
            drug=drug, section=TextSection.EFFICACY, source=TextSource.E_YAK_EUN_YO, raw_text="쉬운 설명"
        )
        await DrugText.create(
            drug=drug, section=TextSection.EFFICACY, source=TextSource.MFDS_DETAIL, raw_text="허가 원문"
        )
        await DrugText.create(
            drug=drug, section=TextSection.DOSAGE, source=TextSource.E_YAK_EUN_YO, raw_text="쉬운 용법"
        )

        sections = await load_sections(drug.id)

        assert sections[TextSection.EFFICACY] == "허가 원문"
        assert sections[TextSection.DOSAGE] == "쉬운 용법"  # 허가정보 원문이 없는 섹션은 e약은요
