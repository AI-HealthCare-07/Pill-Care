"""공식 근거 기반 복약 상담 챗봇.

기본 응답기는 규칙 기반(RuleBasedChatResponder): 사용자의 복약 목록에서 질문 의도에 맞는 공식 문장을 찾아
출처와 함께 답한다. LLM(RAG) 담당은 ChatResponder 형식으로 구현해 get_chat_responder()에서 반환하면 된다.
"""

import re
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from fastapi import HTTPException, status
from tortoise.transactions import in_transaction

from app.models.chat import (
    ChatInputType,
    ChatMessage,
    ChatPresetQuestion,
    ChatRole,
    ChatSession,
    MessageFeedback,
    MessageSource,
    SafetyFlag,
    VoiceCommandLog,
    VoiceResult,
)
from app.models.documents import Document
from app.models.guides import FeedbackReason, RatingType, SourceType
from app.models.medications import Medication
from app.models.users import User
from app.services.driving_warning import DRIVING_SAFETY_NOTICE, DW_LABEL
from app.services.drug_matching import match_drug_name
from app.services.drug_text import (
    SECTION_CAUTION,
    SECTION_INTERACTION,
    SECTION_SIDE_EFFECT,
    SECTION_WARNING,
    split_sections,
    split_sentences,
    strip_strength,
)
from app.services.med_context import DrugContext, build_contexts, dose_text, frequency_text

DISCLAIMER = "AI 안내는 참고용이에요. 정확한 판단은 의사·약사와 상담하세요."
MISSED_DOSE_TEXT = (
    "생각난 즉시 복용하되, 다음 복용 시간이 가까우면 건너뛰고 두 번 분량을 한꺼번에 먹지 마세요. "
    "약마다 다를 수 있으니 약사에게 확인하세요."
)
_ESCALATE = re.compile(
    r"숨[이을]?\s*(안|못)\s*쉬|호흡\s*곤란|가슴[이]?\s*(통증|아프|조여)|의식|쓰러|경련|피를\s*토|"
    r"(많이|한꺼번에|통째로)\s*(먹었|삼켰)|과다\s*복용|얼굴[이]?\s*붓|입술[이]?\s*붓"
)
_REFUSE = re.compile(
    r"끊어도|중단해도|그만\s*먹어도|안\s*먹어도\s*되|두\s*배로|용량을?\s*(늘|줄)|더\s*먹어도|진단|무슨\s*병|처방해\s*줘"
)
_INTENTS: list[tuple[str, re.Pattern[str]]] = [
    ("driving", re.compile(r"운전|졸음|졸려|기계\s*조작")),
    ("alcohol", re.compile(r"술|음주|알코올|맥주|소주|와인")),
    ("missed", re.compile(r"놓쳤|깜빡|잊었|빼먹|못\s*먹었")),
    ("interaction", re.compile(r"같이|함께|병용|음식|자몽|커피|우유|주스|영양제|건강기능식품")),
    ("side_effect", re.compile(r"부작용|이상\s*반응|증상")),
    ("dosage", re.compile(r"언제|어떻게\s*먹|복용법|몇\s*번|몇\s*알|몇\s*정|용법|용량|식전|식후")),
    ("efficacy", re.compile(r"무슨\s*약|어떤\s*약|효능|어디에\s*쓰|뭐에\s*좋|왜\s*먹")),
]
_DRUG_TOKEN = re.compile(r"[가-힣A-Za-z0-9]{2,}(?:정|캡슐|시럽|액|산|과립)")


@dataclass
class ChatAnswer:
    content: str
    sources: list[dict[str, Any]] = field(default_factory=list)
    safety_flag: SafetyFlag | None = None


class ChatResponder(Protocol):
    model: str

    async def respond(self, question: str, contexts: list[DrugContext]) -> ChatAnswer: ...


def _source(ctx: DrugContext, section: str, source_type: SourceType = SourceType.DRUG, ref_id: int | None = None):
    citation = ctx.citation() or {}
    return {
        "source_type": source_type,
        "ref_id": ref_id if ref_id is not None else (ctx.drug.id if ctx.drug else None),
        "drug_id": ctx.drug.id if ctx.drug else None,
        "item_name": ctx.name,
        "section": section,
        "source_name": citation.get("source_name"),
    }


def _sentences(
    ctx: DrugContext, sections: tuple[str, ...], pattern: re.Pattern[str] | None = None
) -> list[tuple[str, str]]:
    found = []
    for section in sections:
        for sentence, _, _ in split_sentences(ctx.sections.get(section)):
            if pattern is None or pattern.search(sentence):
                found.append((section, sentence))
    return found


class RuleBasedChatResponder:
    model = "rule-chat-v1"

    async def respond(self, question: str, contexts: list[DrugContext]) -> ChatAnswer:
        if _ESCALATE.search(question):
            return ChatAnswer(
                "위험할 수 있는 증상이에요. 지금 바로 119에 연락하거나 가까운 응급실을 방문하세요. "
                "복용한 약 봉투나 처방전을 함께 가져가면 도움이 돼요.",
                safety_flag=SafetyFlag.ESCALATED,
            )
        if _REFUSE.search(question):
            return ChatAnswer(
                "복용 중단이나 용량 변경, 진단은 제가 판단할 수 없어요. "
                "처방한 의사나 약사와 꼭 상의해 주세요. 공식 복용법이나 주의사항은 안내해 드릴 수 있어요.",
                safety_flag=SafetyFlag.REFUSED,
            )
        if not contexts:
            return ChatAnswer(
                "등록된 약이 없어 답변할 근거를 찾지 못했어요. 처방전을 등록하거나 질문에 약 이름을 함께 적어 주세요."
            )
        intent = next((name for name, pattern in _INTENTS if pattern.search(question)), None)
        lines: list[str] = []
        sources: list[dict[str, Any]] = []
        for ctx in contexts:
            body, srcs = self._answer_for(intent, question, ctx)
            lines.append(f"[{ctx.name}] {body}")
            sources += srcs
        if intent is None:
            lines.append("더 궁금한 점은 '운전', '같이 먹으면 안 되는 것', '부작용'처럼 물어보세요.")
        return ChatAnswer("\n".join(lines), sources)

    def _answer_for(self, intent: str | None, question: str, ctx: DrugContext) -> tuple[str, list[dict[str, Any]]]:
        if ctx.drug is None:
            return "공식 의약품 정보와 연결되지 않은 약이라 근거를 찾지 못했어요. 약 이름을 확인해 주세요.", []
        if intent == "missed":
            return MISSED_DOSE_TEXT, []
        if intent == "driving":
            d = ctx.driving()
            if d["caution_code"] == "DW-04":
                return (
                    "공식 정보에서 확인된 운전 관련 문구가 없어요. 운전 전에 의사·약사와 상담하세요.",
                    [_source(ctx, "운전 주의")],
                )
            text = f"{DW_LABEL[d['caution_code']][1]}: " + " ".join(d["sentences"][:2])
            return text, [_source(ctx, "운전 주의", SourceType.DRIVING_WARNING, wid) for wid in d["warning_ids"][:2]]
        if intent == "dosage":
            med = ctx.medication
            personal = " ".join(x for x in (dose_text(med), frequency_text(med), med.route) if x)
            text = f"처방: {personal or '처방 정보 없음'}. 공식 용법: {ctx.drug.dosage or '정보 없음'}"
            return text, [_source(ctx, "용법·용량")]
        if intent == "efficacy":
            return ctx.drug.easy_summary or ctx.drug.efficacy or "효능 정보가 없어요.", [_source(ctx, "효능")]

        sections_by_intent: dict[str | None, tuple[tuple[str, ...], re.Pattern[str] | None]] = {
            "alcohol": ((SECTION_WARNING, SECTION_CAUTION, SECTION_INTERACTION), re.compile(r"술|음주|알코올")),
            "interaction": ((SECTION_INTERACTION, SECTION_CAUTION), _food_pattern(question)),
            "side_effect": ((SECTION_SIDE_EFFECT,), None),
            None: ((SECTION_WARNING, SECTION_CAUTION), None),
        }
        sections, pattern = sections_by_intent[intent]
        found = _sentences(ctx, sections, pattern)
        if not found and intent == "interaction" and pattern is not None:
            found = _sentences(ctx, sections)
        if not found:
            return "공식 정보에서 관련 문구를 찾지 못했어요. 의사·약사에게 확인해 주세요.", []
        prefix = (ctx.drug.easy_summary + " ") if intent is None and ctx.drug.easy_summary else ""
        return prefix + " ".join(s for _, s in found[:3]), [
            _source(ctx, sec) for sec in dict.fromkeys(s for s, _ in found[:3])
        ]


def _food_pattern(question: str) -> re.Pattern[str] | None:
    words = re.findall(r"자몽|커피|카페인|우유|술|알코올|주스|녹차", question)
    return re.compile("|".join(words)) if words else None


def get_chat_responder() -> ChatResponder:
    # TODO(챗봇 담당): RAG + LLM 응답기로 교체
    return RuleBasedChatResponder()


class ChatService:
    def __init__(self) -> None:
        self.responder: ChatResponder = get_chat_responder()

    async def create_session(self, user: User, document_id: int | None, guide_id: int | None) -> ChatSession:
        if document_id and not await Document.filter(id=document_id, user_id=user.id, deleted_at__isnull=True).exists():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="문서를 찾을 수 없습니다.")
        return await ChatSession.create(user=user, document_id=document_id, guide_id=guide_id)

    async def get_session(self, user: User, session_id: int) -> ChatSession:
        session = await ChatSession.get_or_none(id=session_id, user_id=user.id)
        if session is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="대화를 찾을 수 없습니다.")
        return session

    async def list_sessions(self, user: User, limit: int = 20) -> list[ChatSession]:
        return await ChatSession.filter(user_id=user.id).order_by("-updated_at").limit(limit)

    async def messages(self, session: ChatSession) -> list[ChatMessage]:
        return await ChatMessage.filter(session=session).order_by("id")

    async def _contexts(self, user: User, session: ChatSession, question: str) -> list[DrugContext]:
        query = Medication.filter(user_id=user.id)
        query = query.filter(document_id=session.document_id) if session.document_id else query.filter(is_active=True)  # type: ignore[attr-defined]
        meds = await query.order_by("id")
        contexts = await build_contexts(meds)
        # 질문에 특정 약 이름이 있으면 그 약으로 좁힘
        normalized_q = re.sub(r"\s", "", question)
        mentioned = [c for c in contexts if strip_strength(c.name)[:3] and strip_strength(c.name)[:3] in normalized_q]
        if mentioned:
            return mentioned
        if contexts:
            return contexts
        # 등록된 약이 없으면 질문 속 약 이름으로 검색
        for token in _DRUG_TOKEN.findall(question):
            match = await match_drug_name(token)
            if match.drug:
                temp = Medication(user_id=user.id, raw_name=token, drug_id=match.drug.id, id=0)
                temp.drug = match.drug
                return [DrugContext(medication=temp, drug=match.drug, sections=split_sections(match.drug.precautions))]
        return []

    async def ask(
        self,
        user: User,
        session: ChatSession,
        content: str,
        input_type: ChatInputType = ChatInputType.TEXT,
        preset: ChatPresetQuestion | None = None,
    ) -> tuple[ChatMessage, ChatMessage]:
        started = time.perf_counter()
        contexts = await self._contexts(user, session, content)
        answer = await self.responder.respond(content, contexts)
        latency = int((time.perf_counter() - started) * 1000)
        async with in_transaction():
            user_msg = await ChatMessage.create(
                session=session, role=ChatRole.USER, input_type=input_type, preset_question=preset, content=content
            )
            assistant = await ChatMessage.create(
                session=session,
                role=ChatRole.ASSISTANT,
                content=answer.content,
                sources=answer.sources,
                safety_flag=answer.safety_flag,
                model=self.responder.model,
                latency_ms=latency,
            )
            for src in answer.sources:
                ref = {_SOURCE_FIELD[src["source_type"]]: src["ref_id"]} if src.get("ref_id") else {}
                await MessageSource.create(message=assistant, source_type=src["source_type"], **ref)
            if not session.title:
                session.title = content[:100]
            await session.save()  # updated_at 갱신
        return user_msg, assistant

    async def get_message(self, user: User, message_id: int) -> ChatMessage:
        message = await ChatMessage.get_or_none(id=message_id, session__user_id=user.id)
        if message is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="메시지를 찾을 수 없습니다.")
        return message

    async def add_feedback(
        self, user: User, message_id: int, rating: RatingType, reason: FeedbackReason | None, comment: str | None
    ) -> MessageFeedback:
        message = await self.get_message(user, message_id)
        if message.role != ChatRole.ASSISTANT:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="AI 답변에만 피드백할 수 있습니다.")
        return await MessageFeedback.create(
            message=message, user=user, rating=rating, reason=reason, comment=comment, model=message.model
        )

    async def presets(self) -> list[ChatPresetQuestion]:
        return await ChatPresetQuestion.filter(is_active=True).order_by("order_no")

    async def preset_by_id(self, preset_id: int) -> ChatPresetQuestion:
        preset = await ChatPresetQuestion.get_or_none(id=preset_id, is_active=True)
        if preset is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="프리셋 질문을 찾을 수 없습니다.")
        return preset

    async def voice_command(
        self, user: User, session: ChatSession, recognized_text: str
    ) -> tuple[VoiceResult, ChatMessage | None, int | None]:
        """'3번' 같은 음성 인식 결과를 버튼식 질문 번호로 해석해 답변 (FR-052~055)."""
        number = _parse_number(recognized_text)
        preset = await ChatPresetQuestion.get_or_none(order_no=number, is_active=True) if number else None
        if number is None:
            result = VoiceResult.NOT_RECOGNIZED
        elif preset is None:
            result = VoiceResult.INVALID_NUMBER
        else:
            result = VoiceResult.MATCHED
        assistant = None
        if preset is not None:
            _, assistant = await self.ask(user, session, preset.question_text, ChatInputType.VOICE, preset)
        await VoiceCommandLog.create(
            user=user,
            session=session,
            message=assistant,
            recognized_text=recognized_text[:100],
            parsed_number=number,
            preset_question=preset,
            result=result,
        )
        return result, assistant, number


_KOREAN_NUMBERS = {
    "일": 1,
    "하나": 1,
    "이": 2,
    "둘": 2,
    "삼": 3,
    "셋": 3,
    "사": 4,
    "넷": 4,
    "오": 5,
    "다섯": 5,
    "육": 6,
    "여섯": 6,
}


def _parse_number(text: str) -> int | None:
    if m := re.search(r"(\d+)\s*번?", text):
        return int(m.group(1))
    if m := re.search(r"(하나|다섯|여섯|둘|셋|넷|일|이|삼|사|오|육)\s*번", text):
        return _KOREAN_NUMBERS[m.group(1)]
    return None


_SOURCE_FIELD = {
    SourceType.DRUG: "drug_id",
    SourceType.DOSAGE: "dosage_id",
    SourceType.DRIVING_WARNING: "driving_warning_id",
    SourceType.HEALTH_INFO: "health_content_id",
}

__all__ = ["DISCLAIMER", "DRIVING_SAFETY_NOTICE", "ChatService"]
