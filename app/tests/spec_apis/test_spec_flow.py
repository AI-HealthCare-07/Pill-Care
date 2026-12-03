import shutil
import tempfile

from httpx import ASGITransport, AsyncClient
from tortoise.contrib.test import TestCase

from app.core import config
from app.main import app
from app.models.guides import GuideSource
from app.models.users import User, UserRole
from app.tests.helpers import demo_headers, seed_sample, signup_and_login, upload_prescription


async def confirmed_meds(client: AsyncClient, headers: dict[str, str]) -> list[dict]:
    upload = await upload_prescription(client, headers)
    doc_id = upload["documents"][0]["id"]
    meds = (await client.get("/api/v1/medications", headers=headers, params={"document_id": doc_id})).json()
    await client.post("/api/v1/medications/confirm", headers=headers, json={"medication_ids": [m["id"] for m in meds]})
    return meds


class TestSpecFlow(TestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        await seed_sample()
        self._media = config.MEDIA_DIR
        config.MEDIA_DIR = tempfile.mkdtemp()

    async def asyncTearDown(self) -> None:
        shutil.rmtree(config.MEDIA_DIR, ignore_errors=True)
        config.MEDIA_DIR = self._media
        await super().asyncTearDown()

    async def test_driving_analysis(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers = await demo_headers(client)
            r = await client.post(
                "/api/v1/analysis/driving-cautions", headers=headers, json={"item_seqs": ["SAMPLE0003", "SAMPLE0005"]}
            )
            body = r.json()
            assert body["overall_caution_code"] == "DW-01"
            codes = {a["item_seq"]: a["caution_code"] for a in body["drug_analyses"]}
            assert codes == {"SAMPLE0003": "DW-01", "SAMPLE0005": "DW-04"}
            assert body["drug_analyses"][0]["matched_spans"][0]["matched_sentence"]
            assert "확정하지 않습니다" in body["safety_notice"]
            missing = await client.post("/api/v1/analysis/driving-cautions", headers=headers, json={"item_seqs": ["X"]})
            assert missing.status_code == 404

            # 확인 전 복약 항목으로는 분석 불가 (SAF-004)
            upload = await upload_prescription(client, headers)
            meds = (
                await client.get(
                    "/api/v1/medications", headers=headers, params={"document_id": upload["documents"][0]["id"]}
                )
            ).json()
            blocked = await client.post(
                "/api/v1/analysis/driving-cautions", headers=headers, json={"medication_ids": [meds[0]["id"]]}
            )
            assert blocked.status_code == 409

    async def test_guide_generate_cache_regenerate_feedback(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers = await demo_headers(client)
            none = await client.post("/api/v1/guides", headers=headers, json={})
            assert none.status_code == 400  # 확인된 약 없음

            await confirmed_meds(client, headers)
            await client.put(
                "/api/v1/users/me/profile",
                headers=headers,
                json={"occupation": "택시 운전기사", "driving_frequency": "DAILY", "consent_to_use": True},
            )
            first = await client.post("/api/v1/guides", headers=headers, json={})
            assert first.status_code == 202
            gid = first.json()["guide_id"]
            guide = (await client.get(f"/api/v1/guides/{gid}", headers=headers)).json()
            assert guide["status"] == "DONE"
            content = guide["content"]
            assert content["driving_overall"]["caution_code"] == "DW-01"
            assert content["prescription_summary"]["total_drug_count"] == 3
            card = content["medication_guides"][0]["dosage_card"]
            assert card["dose_per_intake"] == "1정" and card["daily_frequency"] == "하루 2번"
            titles = [t["title"] for t in content["life_guides"]]
            assert "자몽·자몽주스 피하기" in titles and "졸음과 운전" in titles
            assert any("운전 일정" in t["body"] for t in content["life_guides"])
            assert await GuideSource.filter(guide_id=gid).count() > 3

            cached = await client.post("/api/v1/guides", headers=headers, json={})
            assert cached.status_code == 200 and cached.json()["guide_id"] == gid and cached.json()["cached"] is True
            regen = await client.post("/api/v1/guides", headers=headers, json={"regenerate": True})
            assert regen.status_code == 202
            regen_guide = (await client.get(f"/api/v1/guides/{regen.json()['guide_id']}", headers=headers)).json()
            assert regen_guide["regenerated_from_id"] == gid

            history = (await client.get("/api/v1/guides", headers=headers)).json()
            assert len(history) == 2
            fb = await client.post(
                f"/api/v1/guides/{gid}/feedback",
                headers=headers,
                json={"rating": "DOWN", "reason": "HARD_TO_UNDERSTAND"},
            )
            assert fb.status_code == 201

    async def test_consultation_and_export(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers = await demo_headers(client)
            await confirmed_meds(client, headers)
            r = await client.post(
                "/api/v1/consultations",
                headers=headers,
                json={"discomfort_text": "감기약 복용 후 졸음", "other_medications_text": "비타민C"},
            )
            assert r.status_code == 201
            qid = r.json()["questionnaire_id"]
            assert any("졸음" in q for q in r.json()["questions"])
            html = await client.get(f"/api/v1/consultations/{qid}/export", headers=headers)
            assert html.status_code == 200 and "text/html" in html.headers["content-type"]
            assert "의료진 상담 질문지" in html.text

    async def test_tts(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers = await demo_headers(client)
            r = await client.post(
                "/api/v1/tts/synthesize", headers=headers, json={"text": "[아모디핀] 하루 2번 드세요. 자몽은 피하세요."}
            )
            assert r.json()["segments"] == ["하루 2번 드세요.", "자몽은 피하세요."]

    async def test_admin(self):
        csv_text = (
            "itemSeq,itemName,entpName,efcyQesitm,useMethodQesitm,atpnWarnQesitm,atpnQesitm,intrcQesitm,seQesitm,"
            "depositMethodQesitm,updateDe,itemImage\n"
            "TEST001,테스트정,테스트제약,두통에 사용합니다.,성인 1회 1정 1일 3회 복용합니다.,,"
            "졸음이 올 수 있으니 운전을 하지 마십시오.,,졸음,실온 보관,20261001,\n"
            ",이름만,,,,,,,,,,\n"
        )
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            login = await signup_and_login(client, "admin@example.com")
            headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
            forbidden = await client.get("/api/v1/admin/health", headers=headers)
            assert forbidden.status_code == 403
            await User.filter(email="admin@example.com").update(role=UserRole.ADMIN)
            health = await client.get("/api/v1/admin/health", headers=headers)
            assert health.status_code == 200 and "stages_p95_ms" in health.json()
            sync = await client.post(
                "/api/v1/admin/drugs/sync", headers=headers, files={"file": ("e.csv", csv_text.encode(), "text/csv")}
            )
            assert sync.json()["status"] == "PARTIAL"
            assert sync.json()["rows_upserted"] == 1 and sync.json()["rows_failed"] == 1
            detail = (await client.get("/api/v1/drugs/TEST001", headers=headers)).json()
            assert detail["driving"]["caution_code"] == "DW-01"
            assert detail["source_metadata"]["source_updated_at"] == "2026-10-01"
