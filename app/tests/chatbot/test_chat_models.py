import pytest
from tortoise.contrib.test import TestCase
from tortoise.exceptions import IntegrityError

from app.models.chat import (
    ChatMessage,
    ChatSession,
    FeedbackReason,
    MessageFeedback,
    MessageSource,
    Rating,
    Role,
    SafetyFlag,
)


class TestChatModels(TestCase):
    async def test_session_message_source_feedback_roundtrip(self):
        s = await ChatSession.create(session_token="t1", state={"symptoms": ["콧물"]})
        m = await ChatMessage.create(session=s, role=Role.ASSISTANT, content="답", safety_flag=SafetyFlag.ESCALATED)
        await MessageSource.create(
            message=m,
            item_seq="1",
            text_id=3,
            section="CAUTION",
            item_name="A정",
            source_name="식약처 의약품개요정보(e약은요)",
            excerpt="졸음",
        )
        await MessageFeedback.create(message=m, rating=Rating.DOWN, reason=FeedbackReason.WRONG_INFO)
        fetched = await ChatSession.get(id=s.id)
        assert fetched.state == {"symptoms": ["콧물"]}
        assert (await m.sources.all())[0].excerpt == "졸음"
        assert (await MessageFeedback.get(message_id=m.id)).reason == FeedbackReason.WRONG_INFO

    async def test_feedback_is_one_per_message(self):
        s = await ChatSession.create(session_token="t2")
        m = await ChatMessage.create(session=s, role=Role.ASSISTANT, content="답")
        await MessageFeedback.create(message=m, rating=Rating.UP)
        with pytest.raises(IntegrityError):
            await MessageFeedback.create(message=m, rating=Rating.DOWN)
