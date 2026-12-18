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
        assert len(naza) == 1  # v9.7 '나자케어'·'나잘스프레이액' 두 항목이 같은 인쇄 글자 → 하나로 합침
        assert naza[0]["candidates"][0]["item_seq"] == "T0002"
        assert naza[0]["match_status"] == "NEEDS_CONFIRM"  # 괄호 성분명까지 일치하진 않음 → 사용자 확인


def _hit(seq: str, ids: list[int], score: float = 1.0) -> dict:
    ev = {"page": 0, "field_ids": ids, "name_field_ids": ids, "strength_status": "matched", "observed_strengths": []}
    return {
        "item_seq": seq,
        "name": seq,
        "score": score,
        "match_type": "x",
        "selection_blocked": False,
        "evidence": [ev],
    }


class TestLinkRules(TestCase):
    PAGES = [
        {
            "tokens": [
                {"id": 0, "text": "피나윈"},
                {"id": 1, "text": "정"},
                {"id": 2, "text": "(피나스테리드)"},
                {"id": 3, "text": "코푸"},
                {"id": 4, "text": "시럽"},
            ]
        }
    ]

    async def test_parenthetical_ingredient_not_added(self):
        from app.services.prescription_parser import ParsedItem

        items = [ParsedItem(raw_text="피나윈", raw_name="피나윈", field_ids=["p0_f0"])]
        out = ocr_yejin.link_items(items, [_hit("A", [0, 1]), _hit("B", [2], 1.2)], self.PAGES)
        assert [i.engine_candidates[0]["item_seq"] for i in out] == ["A"]

    async def test_package_keeps_one_product(self):
        out = ocr_yejin.link_items([], [_hit("A", [0, 1]), _hit("C", [3, 4], 0.9)], self.PAGES, package=True)
        assert [i.engine_candidates[0]["item_seq"] for i in out] == ["A"]
        # 처방전은 서로 다른 약 모두 추가
        out = ocr_yejin.link_items([], [_hit("A", [0, 1]), _hit("C", [3, 4], 0.9)], self.PAGES)
        assert len(out) == 2

    async def test_same_drug_on_two_lines_kept_for_prescription(self):
        from app.services.prescription_parser import ParsedItem

        items = [
            ParsedItem(raw_text="코푸", raw_name="코푸", field_ids=["p0_f3"]),
            ParsedItem(raw_text="코푸", raw_name="코푸", field_ids=["p0_f9"]),
        ]
        pages = [{"tokens": [*self.PAGES[0]["tokens"], {"id": 9, "text": "코푸"}]}]
        out = ocr_yejin.link_items(items, [_hit("C", [3, 4]), _hit("C", [9])], pages)
        assert len(out) == 2


def test_index_name_strips_all_trailing_parentheses():
    assert ocr_yejin.index_name("히알루미니점안액0.1%(히알루론산나트륨)(1회용)") == "히알루미니점안액0.1%"
    assert ocr_yejin.index_name("오구멘틴정375밀리그램(아목시실린·클라불란산칼륨(2:1))") == "오구멘틴정375밀리그램"
    assert ocr_yejin.index_name("타프콤점안액, 타프콤점안액(1회용)") == "타프콤점안액"
    assert ocr_yejin.index_name("코푸시럽") == "코푸시럽"
    assert ocr_yejin.index_name("(주)테스트정") == "(주)테스트정"  # 이름 전체가 괄호로 시작하면 그대로


class TestEngineNameIndex(TestCase):
    """포장 뒷면·옆면 실사진(CLOVA)으로 확인한 문제: 괄호 여러 개인 제품명 미인식, 취하 제품 제외."""

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        for seq, name, cancel in [
            ("T0010", "히알루미니점안액0.1%(히알루론산나트륨)(1회용)", None),
            ("T0011", "히알루미니점안액0.18%(히알루론산나트륨)(1회용)", None),
            ("T0012", "스티바에이크림0.05%(트레티노인)", "취하"),
        ]:
            await Drug.create(
                item_seq=seq,
                item_name=name,
                item_name_normalized=normalize_name(name),
                is_prescription=True,
                cancel_status=cancel,
            )

    async def test_multi_parenthesis_name_found(self):
        hits, _ = await ocr_yejin.name_candidates(clova("hyalumini"))
        usable = [h for h in hits if not h["selection_blocked"]]
        assert usable and usable[0]["item_seq"] == "T0010"
        assert usable[0]["name"] == "히알루미니점안액0.1%(히알루론산나트륨)(1회용)"  # 표시는 원래 이름

    async def test_cancelled_product_kept_with_status(self):
        hits, _ = await ocr_yejin.name_candidates(clova("stiva"))
        assert hits and hits[0]["item_seq"] == "T0012"
        assert ocr_yejin.brief(hits[0])["permit_status"] == "취하"


def test_latin_abbreviation_in_index_name():
    assert ocr_yejin._latin("락티케어에취씨로션1%") == "락티케어HC로션1%"
    assert ocr_yejin._latin("다이아벡스엑스알서방정500밀리그램") == "다이아벡스XR서방정500밀리그램"
    assert ocr_yejin._latin("씨알리스정") == "씨알리스정"  # 제형·숫자 앞이 아니면 그대로


class TestEngineFormsAndUnits(TestCase):
    """포장 실사진: 제형 목록에 없는 제형(로션·필름), 영문 약어(HC), % 함량 제품의 포장 용량(g) 오인."""

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        for seq, name in [
            ("T0020", "더마톱연고0.25%(프레드니카르베이트)"),
            ("T0021", "더마톱크림0.25%(프레드니카르베이트)"),
            ("T0022", "락티케어에취씨로션1%(히드로코르티손)"),
            ("T0023", "포르테라구강용해필름 50밀리그램(실데나필)"),
        ]:
            await Drug.create(item_seq=seq, item_name=name, item_name_normalized=normalize_name(name))

    async def test_percent_product_not_blocked_by_package_weight(self):
        hits, _ = await ocr_yejin.name_candidates(clova("dermatop"))  # '더마톱 R 연고 0.25% ... 10그램'
        assert hits[0]["item_seq"] == "T0020" and not hits[0]["selection_blocked"]
        assert hits[0]["evidence"][0]["strength_status"] == "unverified"

    async def test_latin_abbreviation_and_extra_forms(self):
        hits, _ = await ocr_yejin.name_candidates(clova("lacticare"))  # '락티케어 HC 로션 1%'
        assert hits and hits[0]["item_seq"] == "T0022"
        hits, _ = await ocr_yejin.name_candidates(clova("fortera"))  # '포르테라 R 50mg (실데나필) 구강용해필름'
        assert hits and hits[0]["item_seq"] == "T0023"


def test_ingredient_fuzzy_hit_dropped():
    words = ocr_yejin.ingredient_words(["피나스티드정(피나스테리드)", "코푸시럽"])
    assert "피나스테리드" in words and "콜레스테롤" in words  # 성분명 + 설명문 단어
    pages = [{"tokens": [{"id": 0, "text": "피나스테리드"}, {"id": 1, "text": "피나윈"}]}]
    fuzzy = {**_hit("X", [0], 0.53), "match_type": "name_fuzzy_unconfirmed"}
    exact = {**_hit("Y", [1]), "match_type": "name_alias_unconfirmed"}
    assert ocr_yejin._ingredient_fuzzy(fuzzy, pages, words)  # 성분표의 성분명 → 비슷한 제품명 퍼지 후보는 버림
    assert not ocr_yejin._ingredient_fuzzy(exact, pages, words)


def test_drop_noise_items_for_package_without_candidates():
    from app.services.prescription_parser import ParsedItem

    names = [
        "변경되었습니다",
        "상호작용항에",
        "Only",
        "동아에스티",
        "서울특별시",
        "살리실산(EP) -",
        "(티볼론)",
        "연질캡슐",
    ]
    names += ["Monurol", "오엔지", "LactiCare-HC"]
    items = [ParsedItem(raw_text=n, raw_name=n) for n in names]
    kept = [i.raw_name for i in ocr_yejin.drop_noise_items(items)]
    assert kept == ["Monurol", "오엔지", "LactiCare-HC"]  # 이름일 수 있는 것만 남겨 사용자 확인


def test_complex_strength_product_gets_brand_alias():
    row = {"item_seq": "T0040", "item_name": "로수젯정10/5밀리그램", "is_prescription": True, "cancel_status": None}
    product = ocr_yejin._product(row)
    assert product["brand_name"] == "로수젯" and product["base_name"] == "로수젯정"
    assert product["complex_tail"] == "105mg"  # '10/5mg'를 정규화한 값
    assert product["name"] == "로수젯정10/5밀리그램"
