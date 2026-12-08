"""대화 상태 누적: 이전 턴 정보는 유지하고, 새로 나온 값만 반영한다."""

from app.services.chatbot.types import ChatState, Extraction


def merge(state: ChatState, ex: Extraction) -> ChatState:
    return state.model_copy(
        update={
            "symptoms": list(dict.fromkeys([*state.symptoms, *ex.symptoms])),
            "driving_planned": ex.driving_planned if ex.driving_planned is not None else state.driving_planned,
            "driving_time": ex.driving_time if ex.driving_time is not None else state.driving_time,
            # '2번' 같은 후속 답은 의도가 general이므로 직전 의도를 유지한다
            "last_intent": ex.intent if ex.intent != "general" else state.last_intent,
        }
    )
