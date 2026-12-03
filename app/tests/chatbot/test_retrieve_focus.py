"""근거 문장 좁히기: 여러 문장이 묶인 조각에서 질문 의도에 맞는 문장만 근거로 보여준다 (DB 불필요)."""

from app.services.chatbot.retrieve import select_evidence

# 콘택골드캡슐 주의사항과 같은 형태: 운전 문장이 조각 맨 끝에 있다
CAUTION = (
    "재발되는 기침, 만성 기침, 발열·발진이나 지속적인 두통이 동반되는 기침 환자는 의사 또는 약사와 상의하십시오. "
    "5~6회 복용하여도 증상의 개선이 없을 경우 복용을 즉각 중지하고 의사 또는 약사와 상의하십시오. "
    "정해진 용법과 용량을 잘 지키십시오. "
    "복용 후 졸음이 나타날 수 있으므로 운전 및 기계조작 시 주의하십시오."
)


def _bundle(caution: str) -> dict:
    return {
        "item_seq": "200607735",
        "item_name": "테스트감기캡슐",
        "texts": {"CAUTION": caution},
        "text_ids": {"CAUTION": 7},
    }


def test_driving_evidence_is_the_driving_sentence_only():
    ev = select_evidence(_bundle(CAUTION), "driving", "운전해도 돼요?")
    assert ev[0].text == "복용 후 졸음이 나타날 수 있으므로 운전 및 기계조작 시 주의하십시오."
    assert ev[0].text_id == 7 and ev[0].section == "CAUTION"


def test_drowsy_evidence_drops_unrelated_sentences():
    ev = select_evidence(_bundle(CAUTION), "drowsy", "먹으면 졸려요?")
    assert "졸음" in ev[0].text and "기침" not in ev[0].text


def test_untagged_chunk_is_kept_whole():
    text = "정해진 용법과 용량을 잘 지키십시오. 어린이에게 투여할 경우 보호자의 지도 감독하에 투여하십시오."
    ev = select_evidence(_bundle(text), "general", "이 약 뭐예요")
    assert ev[0].text == text
