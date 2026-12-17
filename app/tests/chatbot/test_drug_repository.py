from tortoise.contrib.test import TestCase

from app.dtos.chatbot import DrugItem
from app.models.drugs import Drug
from app.repositories.drug_repository import drug_summaries, get_drug_bundles
from app.services.chatbot.retrieve import drug_info
from app.tests.chatbot.seed import A, C, F, seed_drugs


class TestDrugRepository(TestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        await seed_drugs()

    async def test_bundles_keep_order_and_skip_missing(self):
        bundles = await get_drug_bundles([C, "없는코드", A])
        assert [b["item_seq"] for b in bundles] == [C, A]

    async def test_bundle_shape(self):
        (a,) = await get_drug_bundles([A])
        assert a["driving"] == {
            "code_strict": "DW-02",
            "code_broad": "DW-02",
            "type_strict": "졸음·진정 관련 주의",
            "label_strict": "졸음 주의",
            "type_broad": "졸음·진정 관련 주의",
            "label_broad": "졸음 주의",
            "warnings": [],
        }
        assert set(a["texts"]) == {"EFFICACY", "DOSAGE", "CAUTION", "INTERACTION", "SIDE_EFFECT"}
        assert all(isinstance(v["text_id"], int) and v["raw_text"] for v in a["texts"].values())
        assert "text_ids" not in a
        assert a["dosages"][0]["dosage_id"] and a["dosages"][0]["kind"] == "RULE"
        assert a["actions"][0]["target"] == "자몽주스"

    async def test_summaries_use_broad_driving_class(self):
        rows = await drug_summaries([C, F])
        assert rows == [
            {"item_seq": C, "item_name": "테스트두통캡슐", "driving_class": "DW-03"},
            {"item_seq": F, "item_name": "검증용무용법정", "driving_class": "DW-01"},
        ]

    async def test_unanalyzed_drug_is_not_shown_as_no_caution(self):
        # 운전주의 분류 전(dw_code_broad NULL) 약은 DW-04 '주의 없음'(녹색)으로 바꾸지 않는다 (결과 화면 #34와 같게)
        await Drug.filter(item_seq=A).update(dw_code_broad=None)
        (row,) = await drug_summaries([A])
        assert row["driving_class"] == ""
        assert DrugItem(**row).driving_label == "분석 전"
        (bundle,) = await get_drug_bundles([A])
        info = drug_info(bundle)
        assert info.driving_class == "" and info.has_driving_warning is False
