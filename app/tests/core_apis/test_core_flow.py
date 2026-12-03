import shutil
import tempfile

from httpx import ASGITransport, AsyncClient
from tortoise.contrib.test import TestCase

from app.core import config
from app.main import app
from app.models.medications import MedicationCorrection
from app.tests.helpers import demo_headers, seed_sample, upload_prescription


class TestCoreFlow(TestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        await seed_sample()
        self._media = config.MEDIA_DIR
        config.MEDIA_DIR = tempfile.mkdtemp()

    async def asyncTearDown(self) -> None:
        shutil.rmtree(config.MEDIA_DIR, ignore_errors=True)
        config.MEDIA_DIR = self._media
        await super().asyncTearDown()

    async def test_ocr_to_medications_and_confirm(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers = await demo_headers(client)
            upload = await upload_prescription(client, headers)
            doc_id = upload["documents"][0]["id"]
            doc = (await client.get(f"/api/v1/documents/{doc_id}", headers=headers)).json()
            assert doc["status"] == "DONE"
            assert doc["institution_name"] == "○○내과의원"
            assert doc["issued_date"] == "2026-11-24"
            assert doc["ocr_result"]["parsed_json"]["items"][0]["raw_name"] == "아모디핀정 5mg"

            meds = (await client.get("/api/v1/medications", headers=headers, params={"document_id": doc_id})).json()
            by_name = {m["raw_name"]: m for m in meds}
            assert by_name["아모디핀정 5mg"]["match_status"] == "AUTO_MATCHED"
            assert by_name["아모디핀정 5mg"]["drug"]["item_seq"] == "SAMPLE0001"
            # OCR 오인식 의심(5OOmg) → 자동 연결 대신 확인 필요
            assert by_name["메트포르민정 5OOmg"]["match_status"] == "NEEDS_CONFIRM"
            assert by_name["메트포르민정 5OOmg"]["drug"]["item_seq"] == "SAMPLE0002"
            assert all(not m["is_active"] for m in meds)

            # 사용자 수정 + 확인 → 수정 이력 기록, 활성화, 종료일 계산
            metformin = by_name["메트포르민정 5OOmg"]
            patched = await client.patch(
                f"/api/v1/medications/{metformin['id']}",
                headers=headers,
                json={"raw_name": "메트포르민정 500mg", "confirm": True},
            )
            assert patched.status_code == 200
            assert patched.json()["match_status"] == "CONFIRMED"
            assert patched.json()["is_active"] is True
            assert patched.json()["end_date"] == "2026-12-23"
            assert await MedicationCorrection.filter(medication_id=metformin["id"], field="raw_name").exists()

            others = [m["id"] for m in meds if m["id"] != metformin["id"]]
            confirmed = await client.post(
                "/api/v1/medications/confirm", headers=headers, json={"medication_ids": others}
            )
            assert all(m["is_active"] for m in confirmed.json())
            active = (await client.get("/api/v1/medications", headers=headers, params={"active_only": True})).json()
            assert len(active) == 3

    async def test_drug_search_and_detail(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers = await demo_headers(client)
            search = (await client.get("/api/v1/drugs/search", headers=headers, params={"keyword": "코메키나"})).json()
            assert search["total_count"] == 1
            detail = (await client.get("/api/v1/drugs/SAMPLE0003", headers=headers)).json()
            assert detail["driving"]["caution_code"] == "DW-01"
            assert detail["structured_dosages"][0]["times_min"] == 3
            assert detail["source_metadata"]["source_name"].startswith("개발용 샘플")
            # 운전 문구 없는 약은 '안전'이 아니라 DW-04 확인 필요 (SAF-003)
            tylenol = (await client.get("/api/v1/drugs/SAMPLE0005", headers=headers)).json()
            assert tylenol["driving"]["caution_code"] == "DW-04"
            assert tylenol["driving"]["display_label"] == "확인 필요"
            amlo = (await client.get("/api/v1/drugs/SAMPLE0001", headers=headers)).json()
            assert amlo["driving"]["caution_code"] == "DW-03"
            missing = await client.get("/api/v1/drugs/NOPE", headers=headers)
            assert missing.status_code == 404
            similar = (await client.get("/api/v1/drugs/SAMPLE0004/similar", headers=headers)).json()
            assert "notice" in similar

    async def test_manual_medication_and_chat(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers = await demo_headers(client)
            drug = (await client.get("/api/v1/drugs/SAMPLE0001", headers=headers)).json()
            created = await client.post(
                "/api/v1/medications",
                headers=headers,
                json={
                    "drug_id": drug["drug_id"],
                    "dose_per_time": 1,
                    "dose_unit": "정",
                    "times_per_day": 1,
                    "total_days": 30,
                },
            )
            assert created.status_code == 201
            assert created.json()["input_method"] == "SEARCH"

            presets = (await client.get("/api/v1/chat/presets", headers=headers)).json()
            assert len(presets) == 6
            session = (await client.post("/api/v1/chat/sessions", headers=headers, json={})).json()
            sid = session["chat_session_id"]

            r = (
                await client.post(
                    f"/api/v1/chat/sessions/{sid}/messages", headers=headers, json={"content": "자몽 주스 마셔도 돼요?"}
                )
            ).json()
            assert "자몽" in r["answer"]["content"]
            assert r["answer"]["sources"][0]["item_name"] == "아모디핀정5밀리그램"
            assert r["disclaimer"]

            r2 = (
                await client.post(
                    f"/api/v1/chat/sessions/{sid}/messages",
                    headers=headers,
                    json={"preset_question_id": presets[1]["preset_question_id"]},
                )
            ).json()
            assert r2["question"]["input_type"] == "BUTTON"
            assert "운전" in r2["answer"]["content"] or "어지러" in r2["answer"]["content"]

            refused = (
                await client.post(
                    f"/api/v1/chat/sessions/{sid}/messages", headers=headers, json={"content": "이 약 끊어도 돼요?"}
                )
            ).json()
            assert refused["answer"]["safety_flag"] == "REFUSED"
            urgent = (
                await client.post(
                    f"/api/v1/chat/sessions/{sid}/messages", headers=headers, json={"content": "숨을 못 쉬겠어요"}
                )
            ).json()
            assert urgent["answer"]["safety_flag"] == "ESCALATED"

            voice = (
                await client.post(
                    f"/api/v1/chat/sessions/{sid}/voice-commands", headers=headers, json={"recognized_text": "4번"}
                )
            ).json()
            assert voice["result"] == "MATCHED"
            assert "두 번 분량" in voice["answer"]["content"]
            bad = (
                await client.post(
                    f"/api/v1/chat/sessions/{sid}/voice-commands", headers=headers, json={"recognized_text": "9번"}
                )
            ).json()
            assert bad["result"] == "INVALID_NUMBER"

            fb = await client.post(
                f"/api/v1/chat/messages/{r['answer']['message_id']}/feedback", headers=headers, json={"rating": "UP"}
            )
            assert fb.status_code == 201
            history = (await client.get(f"/api/v1/chat/sessions/{sid}/messages", headers=headers)).json()
            assert len(history["messages"]) == 10
            assert history["title"] == "자몽 주스 마셔도 돼요?"

    async def test_life_profile_requires_consent(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers = await demo_headers(client)
            body = {
                "occupation": "야간 택시 운전기사",
                "work_start_time": "22:00",
                "work_end_time": "04:00",
                "driving_frequency": "DAILY",
                "alcohol_frequency": "NONE",
            }
            no = await client.put("/api/v1/users/me/profile", headers=headers, json={**body, "consent_to_use": False})
            assert no.status_code == 400
            ok = await client.put("/api/v1/users/me/profile", headers=headers, json={**body, "consent_to_use": True})
            assert ok.status_code == 200
            assert ok.json()["driving_frequency"] == "DAILY"
            # 동의 후에는 consent_to_use=false여도 수정 가능
            again = await client.put(
                "/api/v1/users/me/profile",
                headers=headers,
                json={**body, "occupation": "택배", "consent_to_use": False},
            )
            assert again.json()["occupation"] == "택배"
            got = await client.get("/api/v1/users/me/profile", headers=headers)
            assert got.json()["work_start_time"] == "22:00:00"
