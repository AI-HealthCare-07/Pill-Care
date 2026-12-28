"""Claude 호출 래퍼.

키가 없거나, 안전 분류기가 거절하거나, 어떤 오류든 나면 None을 돌려준다.
호출한 쪽은 None을 받으면 규칙 기반 결과를 쓴다 (시연 중 네트워크가 끊겨도 멈추지 않게).
"""

import logging
from typing import Any

from anthropic import AsyncAnthropic
from pydantic import BaseModel, ValidationError

from app.core import config

log = logging.getLogger("pillcare.llm")

_client: AsyncAnthropic | None = None
last_model: str | None = None


def is_available() -> bool:
    return bool(config.ANTHROPIC_API_KEY)


def _get_client() -> AsyncAnthropic:
    global _client
    if _client is None:
        _client = AsyncAnthropic(api_key=config.ANTHROPIC_API_KEY, timeout=config.LLM_TIMEOUT_SECONDS, max_retries=1)
    return _client


async def parse[T: BaseModel](
    system: str,
    user: str,
    schema: type[T],
    messages: list[dict[str, Any]] | None = None,
    max_tokens: int = 1024,
) -> T | None:
    """구조화 출력으로 schema 인스턴스를 받는다. 실패하면 None."""
    global last_model
    if not is_available():
        return None
    msgs = messages if messages is not None else [{"role": "user", "content": user}]
    try:
        response = await _get_client().messages.parse(
            model=config.LLM_MODEL,
            max_tokens=max_tokens,
            system=system,
            messages=msgs,  # type: ignore[arg-type]
            output_config={"effort": config.LLM_EFFORT},  # type: ignore[arg-type]
            output_format=schema,
        )
    except Exception as e:  # noqa: BLE001 - 어떤 오류든 규칙 기반으로 대체
        # 형식 검증 오류 메시지에는 답변 원문이 들어 있어 종류만 남긴다
        log.warning(
            "Claude 호출 실패, 규칙 기반으로 대체: %s", type(e).__name__ if isinstance(e, ValidationError) else e
        )
        return None
    if response.stop_reason == "refusal" or response.parsed_output is None:
        log.warning("Claude 응답 사용 불가 (stop_reason=%s)", response.stop_reason)
        return None
    last_model = response.model
    return response.parsed_output
