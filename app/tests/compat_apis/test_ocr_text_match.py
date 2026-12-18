"""제품명이 인식되지 않은 포장 사진: 바코드 → 이름 복원 → 성분표 매칭.

실사진(포장, 개인정보 없음):
- zydena_back: 자이데나정200밀리그램 상자의 성분표 면 (제품명 없음)
- beid_barcode: 베이드크림 상자의 바코드·제조번호 면 ('(01)08806573018938')
- oenji_split: 오엔지질연질캡슐 상자 (제품명이 '질 / 오엔지 / 연질캡슐' 세 줄로 나뉨)
- betabate_broken: 베타베이트연고 상자 (제품명이 '베타버 이트'로 깨짐)
"""

import json
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from tortoise.contrib.test import TestCase

from app.main import app
from app.models.drugs import Drug, DrugBarcode, DrugIngredient, DrugLabel, DrugText, TextSection, TextSource
from app.services import ocr_text_match, ocr_yejin
from app.services.documents import _barcode_item
from app.services.drug_text import normalize_name
from app.services.ocr_client import output_from_payload
from app.tests.helpers import PNG_BYTES

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
EFFICACY = "발기부전의 치료"
DOSAGE = (
    "성인남성에서 예상되는 성행위 약 30분에서 12시간 전에 100mg을 1회 복용합니다. 최대 권장 투여회수는 1일 1회입니다. "
    "200mg으로의 증량은 100mg에 대한 이상반응 등을 충분히 확인한 후, 신중히 고려하여야 합니다."
)
# (item_seq, 제품명, 업체, 성분, 함량 mg, 효능, 용법)
PRODUCTS = [
    ("T0030", "자이데나정200밀리그램(유데나필)", "동아에스티(주)", "유데나필", "200", EFFICACY, DOSAGE),
    ("T0031", "자이데나정100밀리그램(유데나필)", "동아에스티(주)", "유데나필", "100", EFFICACY, DOSAGE),
    ("T0032", "코푸시럽", "유한양행", None, None, "기침, 가래", "1회 15mL를 1일 3회 복용합니다."),
    ("T0040", "베이드크림(프레드니카르베이트)", "동구바이오제약(주)", "프레드니카르베이트", None, "습진", "1일 2회"),
    ("T0041", "오엔지질연질캡슐", "(주)테라젠이텍스", "메트로니다졸", "500", "질염", "1일 1회 질내 삽입"),
    ("T0042", "테라젠타우로리딘주2%", "(주)테라젠이텍스", "타우로리딘", None, "복막염", "주사"),
    (
        "T0043",
        "베타베이트연고(클로베타솔프로피오네이트)",
        "고려제약(주)",
        "클로베타솔프로피오네이트",
        None,
        "습진",
        "1일 1회",
    ),
    (
        "T0044",
        "베타베이트크림(클로베타솔프로피오네이트)",
        "고려제약(주)",
        "클로베타솔프로피오네이트",
        None,
        "습진",
        "1일 1회",
    ),
]


def clova(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / "clova" / f"{name}.json").read_text(encoding="utf-8"))


def pages(name: str) -> list[dict[str, Any]]:
    return ocr_yejin.pages_from_payload(clova(name))


async def seed() -> None:
    for seq, name, company, ingredient, amount, eff, dos in PRODUCTS:
        drug = await Drug.create(
            item_seq=seq,
            item_name=name,
            item_name_normalized=normalize_name(name),
            entp_name=company,
            is_prescription=True,
        )
        if ingredient:
            await DrugIngredient.create(
                drug=drug, ingredient_name=ingredient, amount=Decimal(amount) if amount else None, unit="mg"
            )
        for section, text in ((TextSection.EFFICACY, eff), (TextSection.DOSAGE, dos)):
            await DrugText.create(drug=drug, section=section, source=TextSource.MFDS_DETAIL, raw_text=text)
    await DrugBarcode.create(item_seq="T0040", barcode="8806573018938", source_name="test")
    await DrugLabel.create(item_seq="T0030", storage="기밀용기, 실온(1~30℃)보관", source_name="test")


def test_sections_ingredients_barcodes_forms() -> None:
    secs = ocr_text_match.sections("【효능·효과】 발기부전의 치료 【용법 · 용량】 1일 1회 [저장방법] 실온보관")
    assert secs["eff"].strip().startswith("발기부전") and "1일 1회" in secs["dos"] and "실온" in secs["store"]
    assert ocr_text_match.ingredients_of("오구멘틴정375밀리그램(아목시실린·클라불란산칼륨(2:1))") == [
        "아목시실린",
        "클라불란산칼륨",
    ]
    # GS1 14자리(앞 0)와 공백 섞인 13자리 모두 읽고, 880으로 시작하지 않는 숫자는 무시
    assert ocr_text_match.barcodes_in("(01)08806573018938\n표준코드 880 6500 024650\n일련번호 1234567890123") == [
        "8806573018938",
        "8806500024650",
    ]
    # 체크 숫자가 틀린 코드(숫자 하나 오인식)는 버림
    assert ocr_text_match.ean13_ok("8806573018938") and not ocr_text_match.ean13_ok("8806578018938")
    assert ocr_text_match.barcodes_in("(01)08806578018938") == []
    # 서방정 안의 '정'은 따로 세지 않아 일반 정제는 제형 불일치
    forms = ocr_text_match.observed_forms("유메트포르민 서방정 30정")
    assert ocr_text_match.form_score("서방정", forms) == 1.0
    assert ocr_text_match.form_of("타리비드이용액(오플록사신)") == "이용액"


class TestPackageWithoutName(TestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        await seed()

    async def test_back_panel_without_name(self) -> None:
        hits, info = await ocr_text_match.text_candidates(pages("zydena_back"))
        assert info["ingredients"] == ["유데나필"] and info["via"] == "ingredient"
        assert [h["item_seq"] for h in hits] == ["T0030", "T0031"]  # 사진 함량 200mg → 200mg 제품이 1순위
        assert hits[0]["strength_status"] == "matched" and hits[0]["score"] < 1.0  # 자동 확정 안 됨

    async def test_barcode(self) -> None:
        hits = await ocr_text_match.barcode_candidates(pages("beid_barcode"))
        assert [(h["item_seq"], h["score"], h["strength_status"]) for h in hits] == [("T0040", 1.0, "matched")]

    async def test_barcode_shared_by_two_products_needs_confirm(self) -> None:
        # 같은 코드에 품목이 둘 (하나는 drugs에 없음) → 남은 하나도 자동 확정 점수로 주지 않음
        await DrugBarcode.create(item_seq="T9999", barcode="8806573018938", source_name="test")
        hits = await ocr_text_match.barcode_candidates(pages("beid_barcode"))
        assert [(h["item_seq"], h["strength_status"]) for h in hits] == [("T0040", "unverified")]
        assert hits[0]["score"] < 1.0

    async def test_rescue_split_and_broken_names(self) -> None:
        split = await ocr_text_match.rescue_candidates(pages("oenji_split"))
        assert split[0]["item_seq"] == "T0041" and split[0]["score"] < 1.0
        assert "T0042" not in [h["item_seq"] for h in split]  # 업체명(테라젠이텍스) 글자로 다른 제품을 찾지 않음
        broken = await ocr_text_match.rescue_candidates(pages("betabate_broken"))
        assert broken[0]["item_seq"] == "T0043"  # 사진의 '연고'로 크림보다 위

    async def _upload(self, fixture: str, token: str) -> list[dict[str, Any]]:
        class FakeClova:
            engine = "CLOVA"

            async def recognize(self, content: bytes, mime_type: str) -> Any:
                return output_from_payload(self.engine, clova(fixture))

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            with patch("app.apis.v1.compat_routers.get_ocr_client", return_value=FakeClova()):
                res = await client.post(
                    "/api/v1/ocr/prescriptions",
                    headers={"X-Session-Token": token},
                    data={"document_type": "DRUG_PACKAGE"},
                    files=[("images", ("pkg.jpg", PNG_BYTES, "image/png"))],
                )
        assert res.status_code == 200, res.text
        items: list[dict[str, Any]] = res.json()["extracted_items"]
        return items

    async def test_upload_back_panel_needs_confirm(self) -> None:
        items = await self._upload("zydena_back", "sess_textmatch1234")
        assert len(items) == 1 and "유데나필" in items[0]["drug_name"]
        assert items[0]["match_status"] == "NEEDS_CONFIRM"
        assert items[0]["candidates"][0]["item_seq"] == "T0030"

    async def test_upload_barcode_auto_matched(self) -> None:
        items = await self._upload("beid_barcode", "sess_barcode12345")
        assert len(items) == 1 and items[0]["match_status"] == "AUTO_MATCHED"
        assert items[0]["candidates"][0]["item_seq"] == "T0040"

    async def test_upload_split_name_needs_confirm(self) -> None:
        items = await self._upload("oenji_split", "sess_rescue123456")
        assert len(items) == 1 and items[0]["match_status"] == "NEEDS_CONFIRM"
        assert items[0]["candidates"][0]["item_seq"] == "T0041"


def test_barcode_conflicting_with_name_engine_needs_confirm() -> None:
    """바코드 제품과 이름 엔진 1순위가 다르면 두 쪽 후보를 함께 보여 주고 사용자 확인 (자동 확정 안 함)."""
    barcode = [
        {
            "item_seq": "T0040",
            "name": "베이드크림",
            "score": 1.0,
            "match_type": "barcode_exact",
            "strength_status": "matched",
            "selection_blocked": False,
            "barcodes": ["8806573018938"],
        }
    ]
    engine = [
        {
            "item_seq": "T0043",
            "name": "베타베이트연고",
            "score": 1.0,
            "match_type": "exact",
            "selection_blocked": False,
            "evidence": [{"strength_status": "matched"}],
        }
    ]
    item = _barcode_item(barcode, engine)
    assert item.unconfirmed_fields == ["drug_name"]
    assert [c["item_seq"] for c in item.engine_candidates] == ["T0040", "T0043"]
    same = _barcode_item(barcode, [{**engine[0], "item_seq": "T0040"}])
    assert same.unconfirmed_fields == [] and len(same.engine_candidates) == 1


def test_form_typos_fixed_before_engine() -> None:
    """CLOVA가 '캡슐'을 '캡슬'·'캡술'로 읽어도 엔진에 넘기기 전에 바로잡는다 (실제 약봉투: 로프민캡슬, 경질캡술)."""
    assert ocr_yejin.fix_form_typos("로프민캡슬 경질캡술 [2mg/1캡술]") == "로프민캡슐 경질캡슐 [2mg/1캡슐]"
    payload = clova("cofu")
    payload["images"][0]["fields"][0]["inferText"] = "로프민캡슬"
    tokens = ocr_yejin.pages_from_payload(payload)[0]["tokens"]
    assert any(t["text"] == "로프민캡슐" for t in tokens)
