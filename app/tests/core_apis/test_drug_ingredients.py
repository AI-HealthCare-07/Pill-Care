"""약 상세와 검색 결과의 성분 이름: 같은 성분이 여러 줄이어도 한 번만 보여 준다."""

from decimal import Decimal

from tortoise.contrib.test import TestCase

from app.models.drugs import Drug, DrugIngredient
from app.services.drugs import DrugService, drug_brief, ingredient_label, unique_ingredients


def test_unique_ingredients_keeps_first_order() -> None:
    names = ["아세트아미노펜", "슈도에페드린염산염", "아세트아미노펜", " 슈도에페드린염산염 ", ""]

    assert unique_ingredients(names) == ["아세트아미노펜", "슈도에페드린염산염"]


def test_ingredient_label_removes_repeated_names() -> None:
    assert ingredient_label("바클로펜 | 바클로펜") == "바클로펜"
    assert ingredient_label("글리메피리드 | 글리메피리드 | 메트포르민염산염") == "글리메피리드 | 메트포르민염산염"
    assert ingredient_label("졸피뎀타르타르산염") == "졸피뎀타르타르산염"
    assert ingredient_label(None) is None


async def make_drug(item_seq: str, ingredient_name: str, rows: list[tuple[str, str, str]]) -> Drug:
    drug = await Drug.create(
        item_seq=item_seq,
        item_name=f"약{item_seq}",
        item_name_normalized=f"약{item_seq}",
        ingredient_name=ingredient_name,
    )
    for name, amount, unit in rows:
        await DrugIngredient.create(drug=drug, ingredient_name=name, amount=Decimal(amount), unit=unit)
    return drug


class TestDrugDetailIngredients(TestCase):
    async def test_same_rows_repeated_show_one_name_and_strength(self) -> None:
        drug = await make_drug("1", "바클로펜 | 바클로펜", [("바클로펜", "10", "mg"), ("바클로펜", "10", "mg")])

        detail = await DrugService().detail(drug)

        assert detail["main_ingredients"] == ["바클로펜"]
        assert detail["main_ingredient"] == "바클로펜"
        assert detail["strength"] == "10mg"

    async def test_two_layer_tablet_shows_one_name_without_single_strength(self) -> None:
        drug = await make_drug(
            "2",
            "사르포그렐레이트염산염 | 사르포그렐레이트염산염",
            [("사르포그렐레이트염산염", "100", "mg"), ("사르포그렐레이트염산염", "200", "mg")],
        )

        detail = await DrugService().detail(drug)

        assert detail["main_ingredients"] == ["사르포그렐레이트염산염"]
        assert detail["strength"] == drug_brief(drug)["strength"]  # 함량이 둘이라 품목명 기준 함량을 그대로 씀

    async def test_combination_drug_keeps_each_ingredient_once(self) -> None:
        drug = await make_drug(
            "3",
            "아세트아미노펜 | 아세트아미노펜 | 클로르페니라민말레산염 | 클로르페니라민말레산염",
            [
                ("아세트아미노펜", "500", "mg"),
                ("클로르페니라민말레산염", "2", "mg"),
                ("아세트아미노펜", "500", "mg"),
                ("클로르페니라민말레산염", "2", "mg"),
            ],
        )

        detail = await DrugService().detail(drug)

        assert detail["main_ingredients"] == ["아세트아미노펜", "클로르페니라민말레산염"]
        assert detail["main_ingredient"] == "아세트아미노펜 | 클로르페니라민말레산염"

    async def test_no_ingredient_rows_falls_back_to_drug_column(self) -> None:
        drug = await make_drug("4", "세티리진염산염 | 세티리진염산염", [])

        detail = await DrugService().detail(drug)

        assert detail["main_ingredients"] == ["세티리진염산염"]
