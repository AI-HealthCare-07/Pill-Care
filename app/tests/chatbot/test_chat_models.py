from tortoise.contrib.test import TestCase

from app.models.chat import ChatMessage, ChatRole, ChatSession, MessageFeedback, MessageSource, SafetyFlag
from app.models.drugs import Drug, DrugText
from app.models.guides import FeedbackReason, RatingType, SourceType
from app.tests.chatbot.seed import A, make_user, seed_drugs


class TestChatModels(TestCase):
    async def test_session_message_source_feedback_roundtrip(self):
        await seed_drugs()
        user, _ = await make_user()
        drug = await Drug.get(item_seq=A)
        text = await DrugText.filter(drug=drug).first()
        s = await ChatSession.create(user=user, state={"symptoms": ["콧물"]})
        m = await ChatMessage.create(
            session=s, role=ChatRole.ASSISTANT, content="답", safety_flag=SafetyFlag.ESCALATED, extracted={"a": 1}
        )
        await MessageSource.create(message=m, source_type=SourceType.DRUG_TEXT, drug=drug, text=text, excerpt="졸음")
        await MessageFeedback.create(message=m, user=user, rating=RatingType.DOWN, reason=FeedbackReason.WRONG_INFO)

        fetched = await ChatSession.get(id=s.id)
        assert fetched.state == {"symptoms": ["콧물"]}
        src = (await m.source_links.all())[0]
        assert src.excerpt == "졸음" and src.text_id == text.id and src.drug_id == drug.id  # type: ignore[attr-defined]
        assert (await MessageFeedback.get(message_id=m.id)).reason == FeedbackReason.WRONG_INFO

    async def test_source_keeps_excerpt_when_text_row_is_deleted(self):
        """원문 행이 지워져도(재적재 등) 그때 답변에 쓴 문장은 남는다."""
        await seed_drugs()
        user, _ = await make_user()
        text = await DrugText.first()
        s = await ChatSession.create(user=user)
        m = await ChatMessage.create(session=s, role=ChatRole.ASSISTANT, content="답")
        src = await MessageSource.create(message=m, source_type=SourceType.DRUG_TEXT, text=text, excerpt="그때 문장")
        await text.delete()
        src = await MessageSource.get(id=src.id)
        assert src.text_id is None and src.excerpt == "그때 문장"  # type: ignore[attr-defined]
