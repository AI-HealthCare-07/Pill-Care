"""허가정보 적재(scripts/load_mfds.py): 없는 품목만 추가, 원문 섹션, 운전 주의 탐지까지."""

from httpx import ASGITransport, AsyncClient
from tortoise.contrib.test import TestCase

from app.main import app
from app.models.drugs import Drug, DrugText
from scripts.load_mfds import from_csv, load


class TestLoadMfds(TestCase):
    async def test_csv_adds_only_new_products(self):
        import tempfile
        from pathlib import Path

        await Drug.create(item_seq="EXIST1", item_name="기존약정", item_name_normalized="기존약정")
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "mfds.csv"
            path.write_text(
                "item_seq,item_name,drug_type,cancel_name,efficacy,dosage,precautions\n"
                "EXIST1,기존약정,일반의약품,정상,덮어쓰면안됨,,\n"
                'M0001,테스트전문정 10밀리그램,전문의약품,정상,기침,1일 3회,"이 약을 복용한 후 졸음이 올 수 있으므로 운전을 하지 마십시오."\n',
                encoding="utf-8",
            )
            await load(from_csv(path), dry_run=False)
        new = await Drug.get(item_seq="M0001")
        assert new.is_prescription is True and new.item_name_normalized == "테스트전문정10밀리그램"
        assert {t.section for t in await DrugText.filter(drug=new)} == {"EFFICACY", "DOSAGE", "CAUTION"}
        assert not await DrugText.filter(drug__item_seq="EXIST1").exists()  # 기존 품목은 그대로

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            detail = (await c.get("/api/v1/drugs/M0001", headers={"X-Session-Token": "sess_mfdsload1234"})).json()
        assert detail["driving"]["caution_code"] != "DW-04"  # 허가정보 주의사항에서 운전 문구 탐지
