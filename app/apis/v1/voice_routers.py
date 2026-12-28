"""음성 번호 명령 (FR-052~055, NFR-013 평가용 로그).

STT는 클라이언트(브라우저)에서 하고, 인식된 문장('3번', '삼 번', '세 번째')을 받아
챗봇 파트의 추천 질문(PRESETS)으로 연결한 뒤 챗봇 서비스로 답변한다. 결과는 voice_command_logs에 남긴다.
챗봇 파트 코드(app/services/chatbot)는 수정하지 않고 그대로 호출만 한다.
"""

import re
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from fastapi.responses import ORJSONResponse as Response
from pydantic import BaseModel, Field

from app.dependencies.security import get_request_user
from app.dtos.chatbot import ChatMessageRequest
from app.models.chat import ChatInputType, ChatMessage, ChatSession, VoiceCommandLog, VoiceResult
from app.models.users import User
from app.services.chatbot.pipeline import PRESETS
from app.services.chatbot.service import ChatbotError, ChatbotService
from app.services.chatbot.validate import DRIVING_SAFETY_NOTICE

voice_router = APIRouter(prefix="/chatbot", tags=["chatbot"])

_KOREAN_NUMBERS = {
    "하나": 1, "일": 1, "첫": 1, "둘": 2, "이": 2, "두": 2, "셋": 3, "삼": 3, "세": 3,
    "넷": 4, "사": 4, "네": 4, "다섯": 5, "오": 5, "여섯": 6, "육": 6,
}  # fmt: skip


class VoiceCommandRequest(BaseModel):
    recognized_text: Annotated[str, Field(min_length=1, max_length=100, description="STT 결과 (예: '3번')")]
    chat_session_id: int | None = None
    item_seqs: list[Annotated[str, Field(max_length=20)]] | None = None
    guide_id: int | None = Field(None, description='가이드 화면에서 연 상담이면 가이드 id ("12" 같은 문자열도 허용)')


# 번호를 고르는 말만 있는 문장 ("2번", "세 번째 질문 알려줘"). "하루에 3번 먹어야 해"의 3번은 고른 번호가 아니다
_PICK_TAIL = r"(?:질문)?(?:이요|요|으로)?(?:선택|해줘|해주세요|알려줘|알려주세요|읽어줘|읽어주세요|할게요?)?"


def parse_number(text: str) -> int | None:
    compact = re.sub(r"[\s.,!?]", "", text)
    if m := re.fullmatch(rf"(\d+)(?:번째|번)?{_PICK_TAIL}", compact):
        return int(m.group(1))
    words = "하나|다섯|여섯|첫|둘|두|셋|세|넷|네|일|이|삼|사|오|육"
    if m := re.fullmatch(rf"({words})(?:번째|번){_PICK_TAIL}", compact):
        return _KOREAN_NUMBERS[m.group(1)]
    # "하나", "둘"처럼 숫자 말만 한 경우 (문장 전체가 그 낱말일 때만)
    word = compact.replace("요", "")
    if word in ("하나", "둘", "셋", "넷", "다섯", "여섯"):
        return _KOREAN_NUMBERS[word]
    return None


# 번호 대신 질문 내용을 말한 경우: 추천 질문의 의도(intent)별 핵심어로 고른다 (하나만 걸릴 때만)
_INTENT_WORDS = {
    "drowsy": re.compile(r"졸음|졸려|졸리|졸린|잠이"),
    "driving": re.compile(r"운전"),
    "dosage": re.compile(r"언제|몇\s*시|복용\s*시간|먹어야|처방전"),
    "dizzy": re.compile(r"어지러|어지럼|현기증"),
}


def preset_by_words(text: str) -> dict[str, Any] | None:
    hits = [p for p in PRESETS if (pattern := _INTENT_WORDS.get(p.get("intent", ""))) and pattern.search(text)]
    return hits[0] if len(hits) == 1 else None


def find_preset(text: str) -> tuple[dict[str, Any] | None, int | None]:
    compact = re.sub(r"\s", "", text)
    for preset in PRESETS:
        if any(re.sub(r"\s", "", phrase) == compact for phrase in preset.get("voice_trigger_phrases", [])):
            return preset, int(preset["button_number"])
    number = parse_number(text)
    if number is not None:
        return next((p for p in PRESETS if p["button_number"] == number), None), number
    return preset_by_words(text), None


@voice_router.post("/voice-commands")
async def voice_command(
    body: VoiceCommandRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[ChatbotService, Depends(ChatbotService)],
) -> Response:
    preset, number = find_preset(body.recognized_text)
    question = re.sub(r"\s+", " ", body.recognized_text).strip()
    if preset is None and number is None and len(re.sub(r"[^가-힣A-Za-z]", "", question)) >= 4:
        # 번호도 핵심어도 아닌 문장 → 질문으로 보고 챗봇에 그대로 물음 (음성 입력으로 기록)
        return await _ask(service, user, body, question=question, preset_id=None, number=None, free=True)
    if preset is None:
        result = VoiceResult.NOT_RECOGNIZED if number is None else VoiceResult.INVALID_NUMBER
        session = (
            await ChatSession.get_or_none(id=body.chat_session_id, user_id=user.id) if body.chat_session_id else None
        )
        await VoiceCommandLog.create(
            user=user, session=session, recognized_text=body.recognized_text[:100], parsed_number=number, result=result
        )
        return Response(
            {
                "result": result,
                "parsed_number": number,
                "answer": None,
                "guide_text": f"1~{len(PRESETS)}번 중에서 다시 말씀해 주세요. 예: '1번'",
                "driving_safety_notice": DRIVING_SAFETY_NOTICE,
            }
        )
    return await _ask(
        service, user, body, question=preset["question_text"], preset_id=preset["preset_id"], number=number, free=False
    )


async def _ask(
    service: ChatbotService,
    user: User,
    body: VoiceCommandRequest,
    *,
    question: str,
    preset_id: str | None,
    number: int | None,
    free: bool,
) -> Response:
    try:
        answer = await service.send(
            user,
            ChatMessageRequest(
                chat_session_id=body.chat_session_id,
                question=question[:500],
                preset_id=preset_id,
                input_mode=ChatInputType.VOICE,
                item_seqs=body.item_seqs,
                guide_id=body.guide_id,
            ),
        )
    except ChatbotError as e:
        return Response({"error_detail": e.message}, status_code=e.status_code)
    result = VoiceResult.FREE_QUESTION if free else VoiceResult.MATCHED
    await VoiceCommandLog.create(
        user=user,
        session_id=answer.chat_session_id,
        message=await ChatMessage.get_or_none(id=answer.message_id),
        recognized_text=body.recognized_text[:100],
        parsed_number=number,
        result=result,
    )
    return Response(
        {
            "result": result,
            "parsed_number": number,
            "preset_id": preset_id,
            "question_text": question,
            "answer": answer.model_dump(mode="json"),
            "guide_text": None,
            "driving_safety_notice": DRIVING_SAFETY_NOTICE,
        }
    )
