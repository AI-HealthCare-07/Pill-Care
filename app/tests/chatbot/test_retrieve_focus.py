"""근거 문장 좁히기: 여러 문장이 묶인 조각에서 질문 의도에 맞는 문장만 근거로 보여준다 (DB 불필요)."""

from app.services.chatbot.retrieve import select_evidence

# 콘택골드캡슐 주의사항과 같은 형태: 운전 문장이 조각 맨 끝에 있다
CAUTION = (
    "재발되는 기침, 만성 기침, 발열·발진이나 지속적인 두통이 동반되는 기침 환자는 의사 또는 약사와 상의하십시오. "
    "5~6회 복용하여도 증상의 개선이 없을 경우 복용을 즉각 중지하고 의사 또는 약사와 상의하십시오. "
    "정해진 용법과 용량을 잘 지키십시오. "
    "복용 후 졸음이 나타날 수 있으므로 운전 및 기계조작 시 주의하십시오."
)


def _bundle(caution: str, **extra) -> dict:
    return {
        "item_seq": "200607735",
        "item_name": "테스트감기캡슐",
        "texts": {"CAUTION": {"text_id": 7, "raw_text": caution}},
        **extra,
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


def test_interaction_keeps_raw_interaction_text_even_with_many_actions():
    """정제본 처치(action)에 다른 대상이 섞이는 문제가 고쳐질 때까지 INTERACTION 원문을 같이 넘긴다."""
    actions = [{"section": "INTERACTION", "target": f"약{i}", "action": "의사·약사 상의"} for i in range(6)]
    raw = "MAO 억제제를 복용 중이거나 복용 중단 후 2주 이내인 사람은 복용하지 마십시오."
    b = _bundle(CAUTION, actions=actions)
    b["texts"]["INTERACTION"] = {"text_id": 9, "raw_text": raw}
    ev = select_evidence(b, "interaction", "다른 약이랑 같이 먹어도 돼요?")
    assert len(ev) == 4
    assert any(e.section == "ACTION" for e in ev)
    assert any(e.section == "INTERACTION" and e.text == raw and e.text_id == 9 for e in ev)


def test_driving_question_puts_driving_sentence_first():
    from app.services.chatbot.retrieve import text_sentences

    table = "신경계: 졸음, 어지럼, 두통이 보고되었다."
    driving = "이 약이 운전 능력에 미칠 수 있는 영향에 주의한다."
    texts = {"WARNING": {"text_id": 1, "raw_text": table}, "CAUTION": {"text_id": 2, "raw_text": driving}}
    bundle = {"item_seq": "1", "item_name": "가상정", "texts": texts}
    found = sorted(text_sentences(bundle, "driving", "운전해도 되나요?"), key=lambda e: e.score, reverse=True)
    assert [e.text for e in found] == [driving, table]
