import re
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.dependencies.security import get_request_user
from app.models.chat import ChatMessage
from app.models.users import User
from app.services.driving_warning import DRIVING_SAFETY_NOTICE

tts_router = APIRouter(prefix="/tts", tags=["tts"])


class TtsRequest(BaseModel):
    text: Annotated[str | None, Field(None, max_length=2000)]
    message_id: int | None = Field(None, description="챗봇 답변을 읽을 때")


@tts_router.post("/synthesize")
async def synthesize(body: TtsRequest, user: Annotated[User, Depends(get_request_user)]) -> dict[str, Any]:
    """음성 안내용 문장 분할. 실제 음성 합성은 브라우저 Web Speech API(speechSynthesis)로 재생.
    서버 TTS 엔진 연동 시 audio_url을 채우는 방식으로 확장."""
    text = body.text
    if body.message_id:
        msg = await ChatMessage.get_or_none(id=body.message_id, session__user_id=user.id)
        if msg is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="메시지를 찾을 수 없습니다.")
        text = msg.content
    if not text:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="text 또는 message_id가 필요합니다.")
    plain = re.sub(r"\[[^\]]*\]\s*", "", text)
    segments = [s.strip() for s in re.split(r"(?<=[.?!요다])\s+|\n", plain) if s.strip()]
    return {
        "mode": "CLIENT_SPEECH_SYNTHESIS",
        "lang": "ko-KR",
        "segments": segments,
        "audio_url": None,
        "driving_safety_notice": DRIVING_SAFETY_NOTICE,
    }
