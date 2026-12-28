from unittest.mock import AsyncMock

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.main import app
from app.models.chat import ChatSession, MessageSource
from app.models.drugs import DrugSafetyFlag
from app.models.guides import SourceType
from app.services.chatbot import llm
from app.services.chatbot.types import AnswerOut
from app.tests.chatbot.seed import A, B, C, make_guide, make_user, seed_drugs

URL = "/api/v1/chatbot"


class TestChatbotApis(TestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        await seed_drugs()
        self._orig_parse = llm.parse
        llm.parse = AsyncMock(return_value=None)
        self.user, self.h = await make_user()
        self.client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test", headers=self.h)

    async def asyncTearDown(self):
        await self.client.aclose()
        llm.parse = self._orig_parse
        await super().asyncTearDown()

    async def test_presets(self):
        r = await self.client.get(f"{URL}/presets")
        assert r.status_code == status.HTTP_200_OK
        assert [p["preset_id"] for p in r.json()["presets"]] == ["Q1", "Q2", "Q3", "Q4"]
        assert "정차" in r.json()["driving_safety_notice"]
        assert "intent" not in r.json()["presets"][0]

    async def test_login_required_for_messages(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as anon:
            r = await anon.post(f"{URL}/messages", json={"question": "콧물이 나요"})
            assert r.status_code in (401, 403)
            assert (await anon.get(f"{URL}/presets")).status_code == 200  # 추천 질문은 로그인 없이

    async def test_new_session_keeps_state(self):
        r1 = await self.client.post(f"{URL}/messages", json={"question": "오늘 밤에 운전해야 하는데 콧물이 계속 나요."})
        body = r1.json()
        assert r1.status_code == 200 and isinstance(body["chat_session_id"], int) and "session_token" not in body
        assert body["extracted"]["driving_time"] == "야간" and body["extracted"]["symptoms"] == ["콧물"]
        assert body["summary"] == "복용 중이거나 복용하려는 의약품 이름을 알려주세요."
        r2 = await self.client.post(
            f"{URL}/messages",
            json={"chat_session_id": body["chat_session_id"], "question": "테스트코감정인데 졸릴까요?"},
        )
        b2 = r2.json()
        assert r2.status_code == 200 and "야간 운전" in b2["answer"] and b2["citations"]
        assert b2["citations"][0]["source_name"] == "식약처 의약품개요정보(e약은요)"
        assert b2["safety_flag"] == "ESCALATED" and b2["medical_consult_recommended"] is True

    async def test_drug_search_and_selected_drug_message(self):
        items = (await self.client.get(f"{URL}/drugs", params={"q": "테스트코감"})).json()["items"]
        assert items[0]["item_seq"] == A
        assert items[0]["driving_class"] == "DW-02" and items[0]["driving_label"] == "졸음 주의"
        r = await self.client.post(f"{URL}/messages", json={"question": "자몽 주스 마셔도 돼요?", "item_seqs": [A]})
        body = r.json()
        assert body["summary"] and body["points"] and body["selected_drugs"][0]["item_seq"] == A
        assert any("자몽" in c["excerpt"] for c in body["citations"])
        assert body["suggested_followups"] == ["같이 먹으면 안 되는 약", "복용 시간을 놓쳤어요"]

    async def test_driving_caution_follows_every_answer(self):
        # 운전과 상관없는 질문이어도 운전주의 약이면 결론 뒤에 원문 운전주의 문장을 붙인다
        body = (
            await self.client.post(f"{URL}/messages", json={"question": "자몽 주스 마셔도 돼요?", "item_seqs": [A, B]})
        ).json()
        assert body["answer"].startswith(body["summary"])
        last = body["answer"].split("\n")[-1]
        assert last.startswith("[운전주의] 테스트코감정") and "자동차 운전 등 위험한 기계조작" in last
        assert "테스트소화정" not in last
        assert body["driving_cautions"] == [
            {
                "item_seq": A,
                "item_name": "테스트코감정(클로르페니라민말레산염)",
                "driving_class": "DW-02",
                "driving_label": "졸음 주의",
                "sentences": ["이 약은 졸음을 유발할 수 있으므로 자동차 운전 등 위험한 기계조작을 하지 마십시오."],
            }
        ]
        assert any("자동차 운전" in c["excerpt"] for c in body["citations"])

    async def test_driving_question_gets_caution_card(self):
        # 새봄 님 화면(frontend_v5/js/pages/chat.js cautionCard)이 강조 카드로 보여 주는 형식
        body = (
            await self.client.post(f"{URL}/messages", json={"question": "운전해도 돼요?", "item_seqs": [A, B]})
        ).json()
        card = body["caution_card"]
        assert card["title"] == "운전 전에 확인하세요: 테스트코감정(졸음 주의)"
        assert card["guide"] == body["answer"]
        assert card["original"] == [
            {
                "item_name": "테스트코감정(클로르페니라민말레산염)",
                "text": "이 약은 졸음을 유발할 수 있으므로 자동차 운전 등 위험한 기계조작을 하지 마십시오.",
            }
        ]
        assert card["source_label"] == "식약처 의약품개요정보(e약은요)" and card["original_caption"]

    async def test_other_questions_have_no_card(self):
        body = (
            await self.client.post(f"{URL}/messages", json={"question": "자몽 주스 마셔도 돼요?", "item_seqs": [A]})
        ).json()
        assert body["caution_card"] is None and "[운전주의]" in body["answer"]

    async def test_no_driving_caution_for_unconfirmed_drug(self):
        body = (
            await self.client.post(f"{URL}/messages", json={"question": "하루 몇 번 먹어요?", "item_seqs": [B]})
        ).json()
        assert body["driving_cautions"] == [] and "[운전주의]" not in body["answer"]

    async def test_caution_follows_driving_class_not_flags(self):
        # 전처리 플래그가 Y여도 운전주의 분류가 주의 없음(DW-04)이면 부각하지 않는다 (결과 화면과 같은 등급)
        await DrugSafetyFlag.create(item_seq=B, drowsiness=True, source_name="test")
        body = (
            await self.client.post(f"{URL}/messages", json={"question": "하루 몇 번 먹어요?", "item_seqs": [B]})
        ).json()
        assert body["driving_cautions"] == []
        assert "[운전주의]" not in body["answer"]

    async def test_drug_candidates_numbered(self):
        body = (await self.client.post(f"{URL}/messages", json={"question": "테스트코감 먹으면 졸려요?"})).json()
        assert [c["number"] for c in body["drug_candidates"]] == [1, 2]

    async def test_other_user_cannot_use_session(self):
        body = (await self.client.post(f"{URL}/messages", json={"question": "콧물이 나요"})).json()
        sid = body["chat_session_id"]
        _, other = await make_user("other@example.com")
        r = await self.client.get(f"{URL}/sessions/{sid}/messages", headers=other)
        assert r.status_code == 404 and r.json() == {"error_detail": "해당 챗봇 대화 세션을 찾을 수 없습니다."}
        r2 = await self.client.post(f"{URL}/messages", headers=other, json={"chat_session_id": sid, "question": "q"})
        assert r2.status_code == 404

    async def test_history_and_feedback(self):
        b1 = (await self.client.post(f"{URL}/messages", json={"question": "콧물이 나요", "item_seqs": [A]})).json()
        sid = b1["chat_session_id"]
        await self.client.post(f"{URL}/messages", json={"chat_session_id": sid, "question": "졸려요?"})
        hist = (await self.client.get(f"{URL}/sessions/{sid}/messages")).json()
        assert [m["role"] for m in hist["messages"]] == ["USER", "ASSISTANT", "USER", "ASSISTANT"]
        assert hist["title"] == "콧물이 나요" and hist["guide_id"] is None
        cite = hist["messages"][1]["citations"][0]
        assert cite["item_name"].startswith("테스트코감정") and cite["source_name"] and cite["excerpt"]
        f1 = await self.client.post(f"{URL}/messages/{b1['message_id']}/feedback", json={"rating": "UP"})
        assert f1.status_code == 201 and f1.json()["rating"] == "UP"
        f2 = await self.client.post(f"{URL}/messages/{b1['message_id']}/feedback", json={"rating": "DOWN"})
        assert f2.status_code == 409
        _, other = await make_user("other2@example.com")
        f3 = await self.client.post(f"{URL}/messages/{b1['message_id']}/feedback", headers=other, json={"rating": "UP"})
        assert f3.status_code == 404

    async def test_empty_question_rejected(self):
        r = await self.client.post(f"{URL}/messages", json={"question": ""})
        assert r.status_code in (400, 422)

    async def test_sources_record_dosage_id(self):
        r = await self.client.post(f"{URL}/messages", json={"question": "하루에 몇 번 먹어요?", "item_seqs": [A]})
        srcs = await MessageSource.filter(message_id=r.json()["message_id"]).order_by("id").prefetch_related("drug")
        assert srcs and all(s.drug.item_seq == A and s.excerpt for s in srcs)
        assert srcs[0].source_type == SourceType.DOSAGE and srcs[0].dosage_id  # type: ignore[attr-defined]
        assert any(s.source_type == SourceType.DRUG_TEXT and "운전" in s.excerpt for s in srcs)  # 운전주의 근거도 저장

    async def test_sources_record_text_id_and_excerpt(self):
        r = await self.client.post(f"{URL}/messages", json={"question": "먹으면 졸릴까요?", "item_seqs": [A]})
        srcs = await MessageSource.filter(message_id=r.json()["message_id"], source_type=SourceType.DRUG_TEXT)
        assert srcs and srcs[0].text_id and "졸음" in srcs[0].excerpt  # type: ignore[attr-defined]


class TestChatbotGuideLink(TestCase):
    """가이드 화면에서 연 상담: guide_id만 보내도 그 가이드의 약 기준으로 답한다."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        await seed_drugs()
        self._orig_parse = llm.parse
        llm.parse = AsyncMock(return_value=None)
        self.user, h = await make_user()
        self.client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test", headers=h)

    async def asyncTearDown(self):
        await self.client.aclose()
        llm.parse = self._orig_parse
        await super().asyncTearDown()

    async def _ask(self, **body):
        return await self.client.post(f"{URL}/messages", json={"question": "이 약은 졸음을 유발하나요?", **body})

    async def test_guide_drugs_are_used_without_item_seqs(self):
        guide = await make_guide(self.user, [A])
        r = await self._ask(guide_id=guide.id, preset_id="Q1", input_mode="BUTTON")
        body = r.json()
        assert r.status_code == 200
        assert [d["item_seq"] for d in body["selected_drugs"]] == [A]
        assert body["citations"] and "졸음" in body["citations"][0]["excerpt"]
        session = await ChatSession.get(id=body["chat_session_id"])
        assert session.guide_id == guide.id  # type: ignore[attr-defined]
        assert "guide_id" not in (session.state or {})

    async def test_guide_id_as_string_from_route(self):
        guide = await make_guide(self.user, [A])
        r = await self._ask(guide_id=str(guide.id))
        assert r.status_code == 200 and r.json()["selected_drugs"][0]["item_seq"] == A

    async def test_later_turns_keep_guide_drugs_and_history_shows_guide(self):
        guide = await make_guide(self.user, [A, C])
        sid = (await self._ask(guide_id=guide.id)).json()["chat_session_id"]
        b2 = (
            await self.client.post(f"{URL}/messages", json={"chat_session_id": sid, "question": "운전해도 돼요?"})
        ).json()
        assert {d["item_seq"] for d in b2["selected_drugs"]} == {A, C}
        hist = (await self.client.get(f"{URL}/sessions/{sid}/messages")).json()
        assert hist["guide_id"] == guide.id

    async def test_item_seqs_from_screen_win_over_guide(self):
        guide = await make_guide(self.user, [A])
        body = (await self._ask(guide_id=guide.id, item_seqs=[C])).json()
        assert [d["item_seq"] for d in body["selected_drugs"]] == [C]

    async def test_empty_item_seqs_clears_guide_drugs(self):
        # 화면에서 상담할 약을 모두 빼면 빈 목록이 온다: 처방의 약이나 전에 고른 약이 다시 나타나지 않아야 한다
        guide = await make_guide(self.user, [A])
        first = (await self._ask(guide_id=guide.id, item_seqs=[])).json()
        assert first["selected_drugs"] == [] and first["citations"] == []

        sid = (await self._ask(guide_id=guide.id)).json()["chat_session_id"]
        for url, question in ((f"{URL}/messages", "question"), (f"{URL}/voice-commands", "recognized_text")):
            body = {
                "chat_session_id": sid,
                "guide_id": guide.id,
                "item_seqs": [],
                question: "이 약은 졸음을 유발하나요?",
            }
            r = (await self.client.post(url, json=body)).json()
            assert r.get("answer") and (r["answer"] if isinstance(r["answer"], dict) else r)["selected_drugs"] == []

    async def test_other_users_guide_is_404(self):
        other, _ = await make_user("guide-owner@example.com")
        guide = await make_guide(other, [A])
        r = await self._ask(guide_id=guide.id)
        assert r.status_code == 404 and r.json() == {"error_detail": "해당 가이드를 찾을 수 없습니다."}
        assert not await ChatSession.filter(user_id=self.user.id).exists()

    async def test_ai_generated_only_for_llm_answers(self):
        # 규칙 기반 답(LLM 없음)은 ai_generated=False → 화면이 "AI 설명" 이름표를 붙이지 않는다
        rule = (await self.client.post(f"{URL}/messages", json={"question": "졸려요?", "item_seqs": [A]})).json()
        assert rule["ai_generated"] is False

        async def answer_only(system, prompt, schema, **kwargs):
            if schema is AnswerOut:
                return AnswerOut(summary="졸음이 올 수 있어요.", points=["졸리면 운전을 미루세요."])
            return None

        llm.parse = AsyncMock(side_effect=answer_only)
        body = (
            await self.client.post(
                f"{URL}/messages", json={"chat_session_id": rule["chat_session_id"], "question": "졸려요?"}
            )
        ).json()
        assert body["ai_generated"] is True and body["summary"] == "졸음이 올 수 있어요."
        hist = (await self.client.get(f"{URL}/sessions/{rule['chat_session_id']}/messages")).json()
        assert [(m["role"], m["ai_generated"]) for m in hist["messages"]] == [
            ("USER", False),
            ("ASSISTANT", False),
            ("USER", False),
            ("ASSISTANT", True),
        ]
