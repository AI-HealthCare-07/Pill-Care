from httpx import ASGITransport, AsyncClient
from tortoise.contrib.test import TestCase

from app.main import app
from app.models.chat import VoiceCommandLog
from app.models.medications import MedicationCorrection
from app.tests.helpers import demo_headers, seed_sample, upload_prescription


class TestCoreFlow(TestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        await seed_sample()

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
            # 운전 문구 없는 약은 '안전'이 아니라 DW-04 주의 없음 (SAF-003, 12/17 이름 확정)
            tylenol = (await client.get("/api/v1/drugs/SAMPLE0005", headers=headers)).json()
            assert tylenol["driving"]["caution_code"] == "DW-04"
            assert tylenol["driving"]["display_label"] == "주의 없음"  # 의약품 DB 파트 DRIVING_CODE_INFO
            assert "의사·약사와 상담" in tylenol["driving"]["summary_plain_korean"]
            amlo = (await client.get("/api/v1/drugs/SAMPLE0001", headers=headers)).json()
            assert amlo["driving"]["caution_code"] == "DW-03"
            missing = await client.get("/api/v1/drugs/NOPE", headers=headers)
            assert missing.status_code == 404
            similar = (await client.get("/api/v1/drugs/SAMPLE0004/similar", headers=headers)).json()
            assert "notice" in similar

    async def test_manual_medication_and_voice_command(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers = await demo_headers(client)
            drug = (await client.get("/api/v1/drugs/SAMPLE0003", headers=headers)).json()
            created = await client.post(
                "/api/v1/medications",
                headers=headers,
                json={"drug_id": drug["drug_id"], "dose_per_time": 1, "dose_unit": "캡슐", "times_per_day": 3},
            )
            assert created.status_code == 201
            assert created.json()["input_method"] == "SEARCH"

            # 음성 번호 명령 → 챗봇 파트 추천 질문(PRESETS)으로 연결해 챗봇 서비스가 답변
            voice = await client.post(
                "/api/v1/chatbot/voice-commands",
                headers=headers,
                json={"recognized_text": "2번", "item_seqs": ["SAMPLE0003"]},
            )
            body = voice.json()
            assert body["result"] == "MATCHED" and body["preset_id"] == "Q2"
            assert body["answer"]["chat_session_id"]
            assert body["driving_safety_notice"]
            korean = await client.post(
                "/api/v1/chatbot/voice-commands", headers=headers, json={"recognized_text": "세 번째"}
            )
            assert korean.json()["parsed_number"] == 3
            bad = await client.post("/api/v1/chatbot/voice-commands", headers=headers, json={"recognized_text": "9번"})
            assert bad.json()["result"] == "INVALID_NUMBER"
            unknown = await client.post(
                "/api/v1/chatbot/voice-commands", headers=headers, json={"recognized_text": "음"}
            )
            assert unknown.json()["result"] == "NOT_RECOGNIZED"
        assert await VoiceCommandLog.all().count() == 4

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
            # 등록 전 조회는 404가 아니라 200 + null
            empty = await client.get("/api/v1/users/me/profile", headers=headers)
            assert empty.status_code == 200 and empty.json() is None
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


class TestDrugSearchRanking(TestCase):
    async def test_product_name_before_ingredient_only(self):
        # 시연 점검: '페니라민' 검색 시 클로르페니라민 함유 감기약이 가나다순으로 먼저 나와
        # 정작 페니라민정이 첫 페이지에 없던 문제. 제품명 일치를 성분 일치보다 앞에 둔다
        from app.models.drugs import Drug

        rows = [
            ("T_COLD1", "감기약가과립", "클로르페니라민말레산염"),
            ("T_COLD2", "나감기캡슐", "클로르페니라민말레산염"),
            ("T_PHEN", "페니라민정(클로르페니라민말레산염)", "클로르페니라민말레산염"),
            ("T_PHEN2", "유한페니라민정", "클로르페니라민말레산염"),
        ]
        for seq, name, ing in rows:
            await Drug.create(item_seq=seq, item_name=name, item_name_normalized=name, ingredient_name=ing)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers = await demo_headers(client)
            r = await client.get("/api/v1/drugs/search", headers=headers, params={"keyword": "페니라민", "size": 10})
        body = r.json()
        names = [d["item_name"] for d in (body.get("items") or body.get("results") or body.get("drugs"))]
        assert names[:2] == ["페니라민정(클로르페니라민말레산염)", "유한페니라민정"]  # 시작 일치 → 포함 일치
        assert set(names[2:4]) == {"감기약가과립", "나감기캡슐"}  # 성분만 일치는 뒤로
        assert body.get("total", len(names)) == 4
