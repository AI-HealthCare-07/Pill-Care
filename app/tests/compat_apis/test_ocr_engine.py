"""OCR 파트(조예진) Raw V2.2 약 이름 엔진 연결 테스트.

- 원본 회귀 자료(v22_actual_cases.json: 실제 OCR 4건, 제품 7개)로 엔진이 그대로 동작하는지
- 실제 CLOVA 응답(포장 앞면 3장)이 팀 DB(drugs) 기반 엔진으로 제품을 찾는지, 회사명이 후보가 되지 않는지
- 업로드 흐름: 엔진 후보가 복약 항목·매칭 상태로 이어지는지 (함량 일치 → 자동 연결, 함량 불일치 → 선택 막힘)
"""

import json
from pathlib import Path
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from tortoise.contrib.test import TestCase

from app.main import app
from app.models.drugs import Drug
from app.services import ocr_yejin
from app.services.drug_text import normalize_name
from app.services.ocr_client import output_from_payload
from app.services.ocr_engine.name_v22 import DrugNameEngine
from app.tests.helpers import PNG_BYTES

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
PRODUCTS = {
    "196900130": ("코푸시럽", True),
    "T0002": ("나자케어나잘스프레이액(모메타손푸로에이트일수화물)", True),
    "T0003": ("피나윈정1밀리그램(피나스테리드)", True),
    "T0004": ("피나윈정5밀리그램(피나스테리드)", True),
}


def clova(name: str) -> dict:
    return json.loads((FIXTURES / "clova" / f"{name}.json").read_text(encoding="utf-8"))


async def seed_products() -> None:
    for seq, (name, rx) in PRODUCTS.items():
        await Drug.create(
            item_seq=seq,
            item_name=name,
            item_name_normalized=normalize_name(name),
            entp_name="유한양행",
            is_prescription=rx,
        )


class TestEngineOriginalRegression(TestCase):
    def test_original_actual_cases(self):
        data = json.loads((FIXTURES / "ocr_engine" / "v22_actual_cases.json").read_text(encoding="utf8"))
        engine = DrugNameEngine(data["rows"])
        expected = {"00007": "196900130", "00022": "200500257", "00025": "200500258", "00062": "201704746"}
        for file, pages in data["cases"].items():
            hits = engine.candidates(pages)
            assert hits and not hits[0]["selection_blocked"]
            assert hits[0]["item_seq"] == expected[file.split("_")[1]]


class TestEngineWithTeamDb(TestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        await seed_products()

    async def test_real_package_photos(self):
        expected = {"cofu": "196900130", "nazacare": "T0002", "finawin": "T0003"}
        for name, seq in expected.items():
            hits, pages = await ocr_yejin.name_candidates(clova(name))
            usable = [h for h in hits if not h["selection_blocked"]]
            assert usable[0]["item_seq"] == seq, (name, usable)
        hits, pages = await ocr_yejin.name_candidates(clova("finawin"))
        blocked = {h["item_seq"]: h["selection_blocked"] for h in hits}
        assert blocked == {"T0003": False, "T0004": True}  # 사진은 1mg → 5mg 제품은 선택 막힘
        assert ocr_yejin.ocr_name(hits[0], pages) == "피나윈 정 1mg"

    async def test_engine_rebuilds_when_drugs_change(self):
        first = await ocr_yejin.get_engine()
        assert await ocr_yejin.get_engine() is first
        await Drug.create(item_seq="T0009", item_name="새약정", item_name_normalized="새약정")
        assert await ocr_yejin.get_engine() is not first


class FakeClova:
    engine = "CLOVA"

    def __init__(self, name: str):
        self.name = name

    async def recognize(self, content: bytes, mime_type: str):
        return output_from_payload(self.engine, clova(self.name))


class TestUploadWithEngine(TestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        await seed_products()

    async def upload(self, name: str, doc_type: str = "DRUG_PACKAGE") -> dict:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            with patch("app.apis.v1.compat_routers.get_ocr_client", return_value=FakeClova(name)):
                res = await client.post(
                    "/api/v1/ocr/prescriptions",
                    headers={"X-Session-Token": "sess_ocrengine1234"},
                    data={"document_type": doc_type},
                    files=[("images", ("box.jpg", PNG_BYTES, "image/png"))],
                )
        assert res.status_code == 200, res.text
        return res.json()

    async def test_package_front_photos(self):
        cofu = (await self.upload("cofu"))["extracted_items"]
        assert [i["candidates"][0]["item_seq"] for i in cofu] == ["196900130"]
        assert "유한양행" not in cofu[0]["drug_name"]
        # 엔진 후보와 기존 이름 규칙이 같은 약을 정확히 찾음 → 자동 연결
        assert cofu[0]["match_status"] == "AUTO_MATCHED"

        fina = (await self.upload("finawin"))["extracted_items"]
        assert len(fina) == 1 and fina[0]["drug_name"] == "피나윈 정 1mg"  # v9.7 큰 글씨 추정(남성형 등)은 버림
        assert fina[0]["match_status"] == "AUTO_MATCHED"  # 함량까지 일치
        assert [c["item_seq"] for c in fina[0]["candidates"]] == ["T0003"]  # 함량 다른 5mg은 후보에서 제외

        naza = (await self.upload("nazacare"))["extracted_items"]
        assert naza[0]["candidates"][0]["item_seq"] == "T0002"
        assert naza[0]["match_status"] == "NEEDS_CONFIRM"  # 괄호 성분명까지 일치하진 않음 → 사용자 확인
