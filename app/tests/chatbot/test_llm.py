from types import SimpleNamespace
from unittest.mock import AsyncMock

from app.core import config
from app.services.chatbot import llm
from app.services.chatbot.types import AnswerOut


def _fake_client(monkeypatch, parse_mock):
    client = SimpleNamespace(messages=SimpleNamespace(parse=parse_mock))
    monkeypatch.setattr(llm, "_get_client", lambda: client)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "test-key")


async def test_parse_returns_none_without_key(monkeypatch):
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", None)
    assert await llm.parse("s", "u", AnswerOut) is None


async def test_parse_returns_parsed_output_and_records_model(monkeypatch):
    out = AnswerOut(summary="요약", points=["가"])
    mock = AsyncMock(return_value=SimpleNamespace(stop_reason="end_turn", parsed_output=out, model="claude-opus-5-5"))
    _fake_client(monkeypatch, mock)
    assert await llm.parse("sys", "질문", AnswerOut) == out
    assert llm.last_model == "claude-opus-5-5"
    kwargs = mock.call_args.kwargs
    assert kwargs["model"] == config.LLM_MODEL and kwargs["output_format"] is AnswerOut
    assert kwargs["output_config"] == {"effort": config.LLM_EFFORT}
    assert kwargs["messages"] == [{"role": "user", "content": "질문"}]


async def test_parse_returns_none_on_refusal(monkeypatch):
    mock = AsyncMock(return_value=SimpleNamespace(stop_reason="refusal", parsed_output=None, model="m"))
    _fake_client(monkeypatch, mock)
    assert await llm.parse("s", "u", AnswerOut) is None


async def test_parse_returns_none_on_exception(monkeypatch):
    _fake_client(monkeypatch, AsyncMock(side_effect=RuntimeError("network down")))
    assert await llm.parse("s", "u", AnswerOut) is None
