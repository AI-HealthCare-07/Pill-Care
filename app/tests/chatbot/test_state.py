from app.services.chatbot.state import merge
from app.services.chatbot.types import ChatState, Extraction


def test_merge_keeps_previous_turn():
    s = merge(ChatState(), Extraction(symptoms=["콧물"], driving_planned=True, driving_time="야간"))
    s = merge(s, Extraction(drug_mentions=["A감기약"], intent="drowsy"))
    assert s.symptoms == ["콧물"] and s.driving_time == "야간" and s.driving_planned is True
    assert s.last_intent == "drowsy"


def test_merge_unions_symptoms_in_order_and_overwrites_scalars():
    s = merge(
        ChatState(symptoms=["콧물"], driving_time="야간"), Extraction(symptoms=["기침", "콧물"], driving_time="새벽")
    )
    assert s.symptoms == ["콧물", "기침"] and s.driving_time == "새벽"


def test_merge_general_intent_does_not_erase_last_intent():
    s = merge(ChatState(last_intent="food"), Extraction(intent="general"))
    assert s.last_intent == "food"


def test_merge_does_not_touch_item_seqs():
    assert merge(ChatState(item_seqs=["1"]), Extraction()).item_seqs == ["1"]
