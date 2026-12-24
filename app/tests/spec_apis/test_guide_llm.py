"""LLM 가이드 생성기: 숫자·운전주의·근거는 템플릿 값 그대로, 문장만 LLM이 쉽게 다시 쓴다."""

from typing import Any
from unittest.mock import AsyncMock, patch

from httpx import ASGITransport, AsyncClient
from tortoise.contrib.test import TestCase

from app.core import config
from app.main import app
from app.models.guides import Guide
from app.models.medications import Medication
from app.models.users import User
from app.services import guide_llm, guides
from app.services.chatbot import llm
from app.services.guide_llm import GuideTextOut, LifeText, LLMGuideGenerator, MedText
from app.services.guides import TemplateGuideGenerator, get_guide_generator
from app.services.med_context import DrugContext, build_contexts
from app.tests.helpers import demo_headers, seed_sample
from app.tests.spec_apis.test_spec_flow import confirmed_meds

PROFILE: dict[str, Any] = {"occupation": "택시 운전기사", "driving_frequency": "DAILY", "alcohol_frequency": None}


def llm_out(contexts: list[DrugContext], **over: Any) -> GuideTextOut:
    """모든 약·생활 가이드에 안전한 문장을 채운 LLM 응답."""
    base = {
        "overview": "처방받은 약 중 졸음을 일으킬 수 있는 약이 있어요. 운전 전 몸 상태를 꼭 확인하세요.",
        "medications": [
            MedText(
                medication_id=c.medication.id,
                easy_explanation=f"{c.name}은 증상을 덜어 주는 약이에요.",
                key_points=["졸리면 운전을 미루세요.", "궁금한 점은 약사에게 물어보세요."],
            )
            for c in contexts
        ],
        "life_guides": [LifeText(title="졸음과 운전", body="택시 운전 전에는 졸음이 없는지 먼저 살펴보세요.")],
    }
    return GuideTextOut(**{**base, **over})


class TestLLMGuideGenerator(TestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        await seed_sample()
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await confirmed_meds(client, await demo_headers(client))
        user = await User.all().order_by("-id").first()
        assert user is not None
        self.contexts = await build_contexts(await Medication.filter(user_id=user.id).order_by("id"))
        self.template = await TemplateGuideGenerator().generate(self.contexts, PROFILE)

    async def _run(self, out: GuideTextOut | None):
        mock = AsyncMock(return_value=out)
        with patch.object(llm, "parse", mock):
            result = await LLMGuideGenerator().generate(self.contexts, PROFILE)
        return result, mock

    async def test_rewrites_text_but_keeps_facts_and_sources(self):
        result, _ = await self._run(llm_out(self.contexts))
        content, tpl = result.content, self.template.content
        assert content["generated_by"] == "llm"
        assert content["overview"].startswith("처방받은 약 중")
        for got, want in zip(content["medication_guides"], tpl["medication_guides"], strict=True):
            assert got["ai_explanation"].endswith("약이에요.")
            assert got["key_points"] == ["졸리면 운전을 미루세요.", "궁금한 점은 약사에게 물어보세요."]
            # SAF-005: 숫자·운전주의·원문은 템플릿 값 그대로
            for key in ("dosage_card", "driving", "cautions", "source", "easy_summary", "item_seq"):
                assert got[key] == want[key]
        bodies = {g["title"]: g["body"] for g in content["life_guides"]}
        assert bodies["졸음과 운전"] == "택시 운전 전에는 졸음이 없는지 먼저 살펴보세요."
        tpl_bodies = {g["title"]: g["body"] for g in tpl["life_guides"]}
        assert bodies["자몽·자몽주스 피하기"] == tpl_bodies["자몽·자몽주스 피하기"]  # LLM이 안 쓴 항목은 그대로
        assert [g["title"] for g in content["life_guides"]] == [g["title"] for g in tpl["life_guides"]]
        for key in ("prescription_summary", "driving_overall", "safety_disclaimer"):
            assert content[key] == tpl[key]
        assert result.sources == self.template.sources

    async def test_unsafe_sentences_are_dropped_one_by_one(self):
        first = self.contexts[0].medication.id
        out = llm_out(
            self.contexts,
            overview="이 약은 운전해도 괜찮아요.",  # 운전 가능 단정
            medications=[
                MedText(
                    medication_id=first,
                    easy_explanation="한 번에 2정씩 드세요.",  # 복용량 숫자는 처방 원문에서만
                    key_points=["졸리면 복용을 중단하세요.", "졸리면 운전을 미루세요."],
                )
            ],
            life_guides=[LifeText(title="졸음과 운전", body="운전 전에는 안전합니다.")],
        )
        result, _ = await self._run(out)
        content = result.content
        assert "overview" not in content
        g = content["medication_guides"][0]
        assert "ai_explanation" not in g and g["key_points"] == ["졸리면 운전을 미루세요."]
        tpl_bodies = {x["title"]: x["body"] for x in self.template.content["life_guides"]}
        assert {x["title"]: x["body"] for x in content["life_guides"]} == tpl_bodies
        assert content["generated_by"] == "llm"

    async def test_permission_sentences_are_dropped(self):
        first = self.contexts[0].medication.id
        out = llm_out(
            self.contexts,
            overview="이 약을 드신 뒤 운전할 수 있습니다.",
            medications=[
                MedText(
                    medication_id=first,
                    easy_explanation="운전에 영향을 주지 않습니다.",
                    key_points=["다른 약과 함께 복용해도 됩니다.", "운전할 수 있는지 의사에게 확인하세요."],
                )
            ],
        )
        result, _ = await self._run(out)
        assert "overview" not in result.content
        g = result.content["medication_guides"][0]
        assert "ai_explanation" not in g and g["key_points"] == ["운전할 수 있는지 의사에게 확인하세요."]

    async def test_unknown_ids_and_titles_are_ignored(self):
        out = llm_out(
            self.contexts,
            medications=[MedText(medication_id=999999, easy_explanation="모르는 약", key_points=[])],
            life_guides=[LifeText(title="LLM이 지어낸 제목", body="근거 없는 조언")],
        )
        result, _ = await self._run(out)
        assert all("ai_explanation" not in g for g in result.content["medication_guides"])
        assert "LLM이 지어낸 제목" not in [g["title"] for g in result.content["life_guides"]]

    async def test_falls_back_to_template_when_llm_fails(self):
        result, _ = await self._run(None)
        assert result.content == {**self.template.content, "generated_by": "rule"}
        assert result.sources == self.template.sources

    async def test_prompt_has_evidence_profile_and_template_tips(self):
        _, mock = await self._run(llm_out(self.contexts))
        system, user = mock.call_args.args[0], mock.call_args.args[1]
        assert "숫자" in system and "운전" in system
        assert f"medication_id={self.contexts[0].medication.id}" in user
        assert "택시 운전기사" in user
        assert "자몽·자몽주스 피하기" in user
        warned = next(c for c in self.contexts if c.warnings)
        assert warned.warnings[0].source_text in user
        assert mock.call_args.args[2] is GuideTextOut


class TestGuideGeneratorChoice(TestCase):
    def test_template_without_key_llm_with_key(self):
        with patch.object(config, "ANTHROPIC_API_KEY", None):
            assert isinstance(get_guide_generator(), TemplateGuideGenerator)
        with patch.object(config, "ANTHROPIC_API_KEY", "test-key"):
            gen = get_guide_generator()
        assert isinstance(gen, LLMGuideGenerator)
        assert gen.model == config.LLM_MODEL and gen.prompt_version == guide_llm.PROMPT_VERSION

    async def test_guide_api_stores_llm_text_and_model(self):
        await seed_sample()
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers = await demo_headers(client)
            await confirmed_meds(client, headers)
            user = await User.all().order_by("-id").first()
            assert user is not None
            ctxs = await build_contexts(await Medication.filter(user_id=user.id).order_by("id"))
            with (
                patch.object(config, "ANTHROPIC_API_KEY", "test-key"),
                patch.object(llm, "parse", AsyncMock(return_value=llm_out(ctxs))),
            ):
                r = await client.post("/api/v1/guides", headers=headers, json={})
            body = (await client.get(f"/api/v1/guides/{r.json()['guide_id']}", headers=headers)).json()
        assert body["status"] == "DONE" and body["content"]["generated_by"] == "llm"
        assert body["model"] == config.LLM_MODEL and body["prompt_version"] == guide_llm.PROMPT_VERSION
        assert body["content"]["medication_guides"][0]["ai_explanation"]
        assert await Guide.filter(id=r.json()["guide_id"]).exists()
        assert guides.get_guide_generator is get_guide_generator

    async def _guide_response(self, out: GuideTextOut | None | str) -> dict[str, Any]:
        """가이드를 만들고 GET /guides/{id} 응답을 돌려준다. out="ok"면 모든 문장이 안전한 LLM 응답."""
        await seed_sample()
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers = await demo_headers(client)
            await confirmed_meds(client, headers)
            user = await User.all().order_by("-id").first()
            assert user is not None
            ctxs = await build_contexts(await Medication.filter(user_id=user.id).order_by("id"))
            ret = llm_out(ctxs) if out == "ok" else out
            with (
                patch.object(config, "ANTHROPIC_API_KEY", "test-key"),
                patch.object(llm, "parse", AsyncMock(return_value=ret)),
            ):
                r = await client.post("/api/v1/guides", headers=headers, json={})
            body: dict[str, Any] = (await client.get(f"/api/v1/guides/{r.json()['guide_id']}", headers=headers)).json()
        return body

    async def test_response_carries_llm_text_with_ai_label(self):
        # LLM이 저장한 이름(overview, ai_explanation)이 화면이 읽는 응답 이름(overall_summary, easy_summary)으로 나간다
        body = await self._guide_response("ok")
        assert body["overall_summary"] == body["content"]["overview"]
        for spec, raw in zip(body["medication_guides"], body["content"]["medication_guides"], strict=True):
            assert spec["medication_id"] == raw["medication_id"]
            assert spec["easy_summary"] == raw["ai_explanation"]
            assert "AI_GENERATED" in spec["source_labels"]
        life = {g["title"]: g for g in body["life_guides"]}
        assert life["졸음과 운전"]["ai_generated"] is True
        assert "ai_generated" not in life["자몽·자몽주스 피하기"]  # LLM이 안 고친 항목은 템플릿 그대로

    async def test_response_without_llm_keeps_db_summary_and_no_ai_label(self):
        # LLM이 실패하면 쉬운 요약은 DB 값 그대로, 전체 요약은 없고, AI 표시도 없다
        body = await self._guide_response(None)
        assert body["overall_summary"] is None
        for spec, raw in zip(body["medication_guides"], body["content"]["medication_guides"], strict=True):
            assert spec["easy_summary"] == raw["easy_summary"]
            assert "AI_GENERATED" not in spec["source_labels"]
        assert not any(g.get("ai_generated") for g in body["life_guides"])
