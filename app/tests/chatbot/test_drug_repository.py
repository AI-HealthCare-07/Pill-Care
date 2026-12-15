from tortoise.contrib.test import TestCase

from app.repositories.drug_repository import drug_summaries, get_drug_bundles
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
