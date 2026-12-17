"""프론트 호환 가이드 API: 첫 응답은 템플릿, LLM 문장은 백그라운드에서 채움 (LLM 생성기 자체는 spec_apis/test_guide_llm.py)."""

from unittest.mock import AsyncMock, patch

from httpx import ASGITransport, AsyncClient
from tortoise.contrib.test import TestCase

from app.main import app
from app.services.guide_llm import GuideTextOut
from app.tests.helpers import seed_sample

GUEST = {"X-Session-Token": "sess_llmguide1234"}
SEQS = ["SAMPLE0001", "SAMPLE0003"]


def llm_out() -> GuideTextOut:
    return GuideTextOut(overview="처방받은 약 중 졸음 주의 안내가 있는 약이 있어요.", medications=[], life_guides=[])


async def make_guide(client: AsyncClient) -> dict:
    await client.put(
        "/api/v1/drivers/profile",
        headers=GUEST,
        json={
            "occupation": "야간 택시 기사",
            "discomfort_symptoms": ["감기약 먹고 졸음"],
            "supplements": ["오메가3"],
            "consent_to_use": True,
        },
    )
    res = await client.post(
        "/api/v1/guides/generate", headers=GUEST, json={"confirmed_medications": [{"item_seq": s} for s in SEQS]}
    )
    assert res.status_code == 200, res.text
    # 응답은 템플릿 가이드(바로 반환), LLM 문장은 응답 뒤 백그라운드에서 채움 → 다시 조회
    return (await client.get(f"/api/v1/guides/{res.json()['guide_id']}", headers=GUEST)).json()


class TestGuideLlm(TestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        await seed_sample()

    async def test_profile_extra_fields_saved(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await make_guide(client)
            profile = (await client.get("/api/v1/drivers/profile", headers=GUEST)).json()
        assert profile["discomfort_symptoms"] == ["감기약 먹고 졸음"]
        assert profile["supplements"] == ["오메가3"]

    async def test_first_response_is_template_then_enhanced(self):
        with (
            patch("app.services.chatbot.llm.is_available", return_value=True),
            patch("app.services.chatbot.llm.parse", AsyncMock(return_value=llm_out())),
        ):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                res = await client.post(
                    "/api/v1/guides/generate",
                    headers=GUEST,
                    json={"confirmed_medications": [{"item_seq": s} for s in SEQS]},
                )
                first = res.json()
                later = (await client.get(f"/api/v1/guides/{first['guide_id']}", headers=GUEST)).json()
        assert first["generation"] == {"engine": "template", "ai_pending": True}
        assert first["medication_guides"][0]["driving_caution_code"]  # 템플릿만으로도 화면 완성
        assert later["generation"]["engine"] == "llm"
