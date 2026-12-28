"""생활 안내 규칙: '혈압 관리와 나트륨' 안내가 혈압약에만 나오는지 (효능 문구는 식약처 허가사항 형식)."""

import pytest

from app.models.drugs import Drug
from app.models.medications import Medication
from app.services.drug_text import SECTION_EFFICACY, treats_hypertension
from app.services.guides import life_rules
from app.services.med_context import DrugContext

SODIUM_TIP = "혈압 관리와 나트륨"

BP_DRUGS = [
    "고혈압, 협심증",
    "1. 본태성 고혈압\n2. 심혈관 질환의 위험성 감소",
    "고혈압, 관상동맥의 고정폐쇄(안정협심증) 또는 관상혈관계의 혈관경련수축(이형협심증)에 의한 심근성허혈증",
    "암로디핀 또는 텔미사르탄 단독요법으로 혈압이 적절하게 조절되지 않는 본태성 고혈압",
    "경증 내지 중등도 본태고혈압, 부종(울혈심부전, 간경변, 신장질환)",
    "양성전립선비대에 의한 배뇨장애, 고혈압(경증-중등도)",
    "이 약은 두 약물(발사르탄과 로수바스타틴)을 동시에 투여하여야 하는 환자에만 사용한다. ◆ 발사르탄 1. 본태고혈압",
]
OTHER_DRUGS = [
    None,
    "",
    "감기의 제증상(콧물, 기침, 발열)의 완화",
    "관상동맥 심장 질환의 다중위험요소(55세 이상, 흡연, 고혈압, 낮은 HDL-콜레스테롤치)가 있는 환자의 심근경색증 위험성 감소",
    "고위험군환자(허혈성 심장질환의 가족력, 고혈압, 당뇨)에서 심혈관계 위험성 감소",
    "WHO 기능분류 단계 Ⅱ, Ⅲ에 해당하는 폐동맥고혈압(WHO Group 1) 환자의 운동능력 개선",
    "다음에 해당하는 고위험군 환자\n- 당뇨병 환자\n- 고혈압 환자",
    "- 노인 동맥경화성 두통\n- 고혈압의 보조요법",
    "출혈 등으로 인한 저혈압",
]


@pytest.mark.parametrize("efficacy", BP_DRUGS)
def test_finds_blood_pressure_drugs(efficacy: str) -> None:
    assert treats_hypertension(efficacy)


@pytest.mark.parametrize("efficacy", OTHER_DRUGS)
def test_skips_drugs_that_only_mention_hypertension(efficacy: str | None) -> None:
    assert not treats_hypertension(efficacy)


def _titles(efficacy: str) -> list[str]:
    drug = Drug(item_seq="1", item_name="시험약", item_name_normalized="시험약")  # class_name은 실제 DB처럼 비어 있다
    ctx = DrugContext(medication=Medication(raw_name="시험약"), drug=drug, sections={SECTION_EFFICACY: efficacy})
    return [title for title, _, _ in life_rules([ctx], None)]


def test_sodium_tip_only_for_blood_pressure_drugs() -> None:
    assert SODIUM_TIP in _titles("고혈압, 협심증")
    assert SODIUM_TIP not in _titles("감기의 제증상(콧물, 기침, 발열)의 완화")
