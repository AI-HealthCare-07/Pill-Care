"""진료 질문지 카드 API (frontend_v5/API_QUESTION_CARDS.md), 생활정보 알러지, 로그인 닉네임."""

from httpx import ASGITransport, AsyncClient
from tortoise.contrib.test import TestCase

from app.main import app

ME = {"X-Session-Token": "sess_cardowner1234"}
OTHER = {"X-Session-Token": "sess_cardother1234"}
URL = "/api/v1/question-cards"


class TestQuestionCards(TestCase):
    async def test_crud_and_ownership(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            empty = await c.get(URL, headers=ME)
            assert empty.status_code == 200 and empty.json() == {"items": [], "total": 0}

            body = {
                "medications": ["아모잘탄정", " 아모잘탄정 "],
                "allergies": ["페니실린"],
                "symptoms": ["낮에 졸려요"],
            }
            created = await c.post(URL, headers=ME, json=body)
            assert created.status_code == 201, created.text
            card = created.json()
            assert card["card_id"].startswith("qc_")
            assert card["medications"] == ["아모잘탄정"]  # 공백 정리 후 중복 제거

            updated = await c.put(f"{URL}/{card['card_id']}", headers=ME, json={"symptoms": ["어지러워요"]})
            assert updated.status_code == 200
            assert updated.json()["medications"] == [] and updated.json()["symptoms"] == ["어지러워요"]

            # 남의 카드는 404
            assert (await c.put(f"{URL}/{card['card_id']}", headers=OTHER, json={})).status_code == 404
            assert (await c.delete(f"{URL}/{card['card_id']}", headers=OTHER)).status_code == 404
            assert (await c.get(URL, headers=OTHER)).json()["total"] == 0

            await c.post(URL, headers=ME, json={"symptoms": ["두통"]})
            listed = (await c.get(URL, headers=ME)).json()
            assert listed["total"] == 2 and listed["items"][0]["symptoms"] == ["두통"]  # 최신 수정순

            assert (await c.delete(f"{URL}/{card['card_id']}", headers=ME)).status_code == 204
            assert (await c.get(URL, headers=ME)).json()["total"] == 1
            assert (await c.delete(URL, headers=ME)).status_code == 204
            assert (await c.get(URL, headers=ME)).json()["total"] == 0

            too_long = await c.post(URL, headers=ME, json={"symptoms": ["가" * 61]})
            assert too_long.status_code == 422

    async def test_bad_card_id_is_404(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            for bad in ("qc_²", "qc_" + "9" * 20, "qc_abc", "qc_-1"):
                assert (await c.put(f"{URL}/{bad}", headers=ME, json={})).status_code == 404, bad

    async def test_profile_allergies_and_login_nickname(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            put = await c.put(
                "/api/v1/drivers/profile", headers=ME, json={"allergies": ["페니실린"], "consent_to_use": True}
            )
            assert put.status_code == 200, put.text
            assert (await c.get("/api/v1/drivers/profile", headers=ME)).json()["allergies"] == ["페니실린"]

            consents = [
                {"consent_type": t, "agreed": True}
                for t in ["TERMS", "PRIVACY", "SENSITIVE_HEALTH_INFO", "AI_NOTICE", "AGE_14_PLUS"]
            ]
            signup = {
                "email": "nick@example.com",
                "password": "Password123!",
                "nickname": "닉네임",
                "consents": consents,
            }
            assert (await c.post("/api/v1/accounts/signup", json=signup)).status_code == 201
            login = await c.post(
                "/api/v1/accounts/login", json={"email": "nick@example.com", "password": "Password123!"}
            )
            assert login.json()["nickname"] == "닉네임"

    async def test_lifestyle_saved_with_card(self):
        """질문지를 저장할 때 그때의 생활 습관도 함께 저장한다 (지난 질문지를 열어도 그대로 보이게)."""
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            life = ["직업·운전 형태: 야간 택시 운전기사", "운전: 매일, 하루 평균 8시간", "음주: 월 1~2회"]
            created = await c.post(URL, headers=ME, json={"symptoms": ["낮에 졸려요"], "lifestyle": life})
            assert created.status_code == 201, created.text
            card = created.json()
            assert card["lifestyle"] == life
            assert (await c.get(URL, headers=ME)).json()["items"][0]["lifestyle"] == life

            # 예전 화면처럼 lifestyle 없이 보내면 빈 목록
            old_style = await c.post(URL, headers=ME, json={"symptoms": ["두통"]})
            assert old_style.json()["lifestyle"] == []

            updated = await c.put(f"{URL}/{card['card_id']}", headers=ME, json={"lifestyle": ["음주: 마시지 않아요"]})
            assert updated.json()["lifestyle"] == ["음주: 마시지 않아요"]

            too_many = await c.post(URL, headers=ME, json={"lifestyle": [f"줄 {i}" for i in range(11)]})
            assert too_many.status_code == 422
            too_long = await c.post(URL, headers=ME, json={"lifestyle": ["가" * 121]})
            assert too_long.status_code == 422
