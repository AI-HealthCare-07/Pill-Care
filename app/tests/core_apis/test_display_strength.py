"""화면용 함량 display_strength: 복합제 표기, 반복 표기, 수출명 괄호, 단위 표기. 매칭용 strength_of는 그대로."""

import pytest

from app.services.drug_matching import display_strength, strength_of


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("타이레놀정500밀리그람", "500mg"),
        ("아모디핀정5mg", "5mg"),
        ("메트마릴정2/500밀리그램", "2/500mg"),
        ("텔미누보플러스정80/2.5/12.5밀리그램(텔미사르탄,에스암로디핀,클로르탈리돈)", "80/2.5/12.5mg"),
        ("대웅세포탁심나트륨주1그램(수출명:GomtaximeInj.1g,BeartaximeInj.1g,KOTAXIMEINJ.1g)", "1g"),
        ("히알원점안액0.1%(히알루론산나트륨)(1회용), 히알원점안액0.1%(히알루론산나트륨)", "0.1%"),
        ("조인스정200밀리그램(위령선·괄루근·하고초30%에탄올건조엑스(40→1))", "200mg"),
        ("제뉴파마졸레드론산주5밀리그램/100밀리리터(졸레드론산일수화물)", "5mg/100mL"),
        ("에리포틴프리필드주4000IU/mL(재조합인에리스로포이에틴)", "4000IU/mL"),
        ("칼시페롤주300,000IU(콜레칼시페롤)", "300,000IU"),
        ("펜타듀르패취50μg/h(펜타닐)", "50mcg/h"),
        ("휴온스피록시캄근육주사(수출명:CAMADOLinj.,CAMROX20mgInj.)", "20mg"),
        ("코메키나캡슐", None),
    ],
)
def test_display_strength(name: str, expected: str | None) -> None:
    assert display_strength(name) == expected


def test_matching_strength_is_unchanged() -> None:
    # 처방전 매칭은 정규화한 문자열끼리 비교하므로 기존 값을 그대로 둔다
    assert strength_of("메트마릴정2/500밀리그램") == "2500mg"
    assert strength_of("타이레놀정500밀리그람") == "500mg"
