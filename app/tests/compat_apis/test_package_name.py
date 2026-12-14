"""포장 사진 제품명 찾기: 회사명 제외, 조각 합치기(코푸+시럽), 두 줄 이름, DB 이름 우선.
필드 좌표는 실제 포장 사진(코푸시럽·나자케어·피나윈 상자 앞면) 배치를 본떠 만든 CLOVA 형식 응답."""

import json
from pathlib import Path

from tortoise.contrib.test import TestCase

from app.models.drugs import Drug
from app.services.package_name import resolve_package_names


def payload(fields: list[tuple[str, int, int, int, int]]) -> dict:
    out = []
    for text, x, y, w, h in fields:
        box = [{"x": x, "y": y}, {"x": x + w, "y": y}, {"x": x + w, "y": y + h}, {"x": x, "y": y + h}]
        out.append({"inferText": text, "inferConfidence": 0.97, "boundingPoly": {"vertices": box}})
    return {"images": [{"inferResult": "SUCCESS", "fields": out}]}


COFU = payload(
    [
        ("20mL×12포", 90, 170, 380, 50),
        ("진해·거담제", 265, 650, 420, 70),
        ("코푸", 210, 770, 370, 170),
        ("시럽", 705, 850, 170, 70),
        ("Sugar", 605, 1015, 130, 55),
        ("Free", 745, 1015, 120, 55),
        ("간편한", 610, 1130, 110, 50),
        ("스틱포장", 735, 1130, 160, 50),
        ("20mL", 580, 1290, 330, 110),
        ("기침", 685, 1740, 90, 45),
        ("가래", 685, 2150, 90, 45),
        ("전문의약품", 600, 2200, 270, 60),
        ("유한양행", 590, 2360, 300, 90),
    ]
)
NAZA = payload(
    [
        ("전문의약품", 200, 130, 260, 60),
        ("알레르기", 240, 560, 180, 60),
        ("비염", 450, 560, 100, 60),
        ("치료제", 580, 560, 150, 60),
        ("나자케어", 230, 690, 640, 150),
        ("®", 880, 690, 25, 25),
        ("나잘스프레이액", 230, 860, 660, 80),
        ("(모메타손푸로에이트일수화물)", 360, 990, 530, 50),
        ("Nazacare", 540, 1090, 330, 65),
        ("18g", 840, 1180, 200, 110),
        ("(140회)", 860, 1320, 170, 70),
        ("유한양행", 670, 1830, 260, 80),
    ]
)
FINA = payload(
    [
        ("KGMP", 180, 130, 170, 55),
        ("적격업체", 200, 190, 130, 40),
        ("전문의약품", 2080, 160, 290, 60),
        ("30Tabs.", 2120, 270, 250, 65),
        ("남성형", 200, 440, 190, 70),
        ("탈모전문", 420, 440, 270, 70),
        ("치료제", 720, 440, 190, 70),
        ("피나윈", 175, 580, 700, 220),
        ("정", 905, 640, 60, 70),
        ("1mg", 990, 640, 170, 80),
        ("(피나스테리드)", 175, 850, 480, 70),
        ("【제조의뢰자】", 160, 1080, 230, 45),
        ("코스맥스파마㈜", 400, 1080, 260, 45),
        ("【제조자】", 160, 1150, 160, 45),
        ("영일제약㈜", 330, 1150, 190, 45),
        ("【판매자】", 160, 1220, 160, 45),
        ("㈜라온파마", 330, 1220, 190, 45),
    ]
)
BACK = payload(
    [
        ("원료약품 및 그 분량", 40, 40, 400, 40),
        ("1포 20mL 중", 40, 100, 260, 40),
        ("유효성분 : 디히드로코데인타르타르산염", 40, 160, 700, 40),
        ("제품명 : 코푸시럽", 40, 400, 360, 40),
        ("효능·효과 : 기침, 가래", 40, 460, 420, 40),
        ("유한양행", 40, 900, 200, 60),
    ]
)


FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "clova"


class TestRealClovaPackages(TestCase):
    """실제 CLOVA 응답(포장 앞면 사진 3장, 개인정보 없음)으로 확인."""

    async def test_real_photos(self):
        expected = {"cofu": "코푸시럽", "nazacare": "나자케어나잘스프레이액", "finawin": "피나윈정1mg"}
        for name, product in expected.items():
            names = await resolve_package_names(json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8")))
            assert names[0].text == product, (name, names)
            assert all("유한양행" not in n.text and not n.text.endswith(("파마", "제약", "R")) for n in names)


class TestPackageName(TestCase):
    async def test_front_without_db_match_picks_product_not_company(self):
        cofu = await resolve_package_names(COFU)
        assert cofu[0].text == "코푸시럽"  # 글자 2개 이름 + 아이콘 안 '시럽' 합침, 회사명 제외
        assert all("유한양행" not in c.text for c in cofu)
        naza = await resolve_package_names(NAZA)
        assert naza[0].text == "나자케어나잘스프레이액"  # 두 줄 이름
        fina = await resolve_package_names(FINA)
        assert fina[0].text == "피나윈정1mg"  # 이름 + 제형 + 함량
        assert all(not c.text.endswith(("파마", "제약")) for c in fina)

    async def test_db_name_and_company_list(self):
        await Drug.create(item_seq="T0001", item_name="코푸시럽", item_name_normalized="코푸시럽", entp_name="유한양행")
        await Drug.create(
            item_seq="T0002",
            item_name="나자케어나잘스프레이액",
            item_name_normalized="나자케어나잘스프레이액",
            entp_name="유한양행",
        )
        cofu = await resolve_package_names(COFU)
        assert cofu[0].text == "코푸시럽" and cofu[0].db_score == 1.0
        naza = await resolve_package_names(NAZA)
        assert naza[0].text == "나자케어나잘스프레이액"

    async def test_back_label_line_preferred(self):
        back = await resolve_package_names(BACK)
        assert back[0].text == "코푸시럽" and back[0].labeled


class FakePackageClova:
    engine = "CLOVA"

    async def recognize(self, content: bytes, mime_type: str):
        from app.services.ocr_client import output_from_payload

        return output_from_payload(self.engine, COFU)


class TestPackageUpload(TestCase):
    async def test_package_photo_upload_uses_product_name(self):
        from unittest.mock import patch

        from httpx import ASGITransport, AsyncClient

        from app.main import app
        from app.tests.helpers import PNG_BYTES

        await Drug.create(item_seq="T0001", item_name="코푸시럽", item_name_normalized="코푸시럽", entp_name="유한양행")
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            with patch("app.apis.v1.compat_routers.get_ocr_client", return_value=FakePackageClova()):
                res = await client.post(
                    "/api/v1/ocr/prescriptions",
                    headers={"X-Session-Token": "sess_package12345"},
                    data={"document_type": "DRUG_PACKAGE"},
                    files=[("images", ("box.jpg", PNG_BYTES, "image/png"))],
                )
        assert res.status_code == 200, res.text
        items = res.json()["extracted_items"]
        assert [i["drug_name"] for i in items] == ["코푸시럽"]
        assert items[0]["match_status"] == "AUTO_MATCHED"
        assert items[0]["candidates"][0]["item_seq"] == "T0001"
