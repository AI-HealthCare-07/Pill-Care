import asyncio
import os
from collections.abc import Generator
from typing import Any
from unittest.mock import Mock, patch

import pytest
import pytest_asyncio
from _pytest.fixtures import FixtureRequest
from tortoise import generate_config
from tortoise.contrib.test import finalizer, initializer

from app.core import config
from app.core.db.databases import TORTOISE_APP_MODELS

TEST_BASE_URL = "http://test"
TEST_DB_LABEL = "models"
TEST_DB_TZ = "Asia/Seoul"

# 테스트 DB(test)를 만들 때 Tortoise는 DB 이름 없이 접속하고, asyncpg는 이때 DB_USER와 같은 이름의 DB로 접속을 시도한다.
# DB_USER가 postgres가 아니면(예: ozcoding) 그런 DB가 없어 실패하므로, 항상 존재하는 postgres DB로 접속하도록 지정한다.
os.environ.setdefault("PGDATABASE", "postgres")

# .env에 CLOVA·Anthropic 키가 있어도 테스트는 외부 API를 호출하지 않는다 (호출 과금, 결과가 매번 달라 검증 불가).
# OCR은 개발용 Stub, 가이드·챗봇은 규칙 기반 모드로 동작한다. LLM 경로 테스트는 각 테스트에서 직접 patch한다.
config.CLOVA_OCR_URL = None
config.CLOVA_OCR_SECRET = None
config.ANTHROPIC_API_KEY = None
# 서비스에서는 꺼 둔 비로그인 헤더(X-Session-Token)를 테스트에서만 켠다 (기존 compat 테스트가 이 헤더로 사용자를 만든다).
config.GUEST_SESSION_TOKEN_ENABLED = True


def get_test_db_config() -> dict[str, Any]:
    tortoise_config = generate_config(
        db_url=f"postgres://{config.DB_USER}:{config.DB_PASSWORD}@{config.DB_HOST}:{config.DB_PORT}/test",
        app_modules={TEST_DB_LABEL: TORTOISE_APP_MODELS},
        connection_label=TEST_DB_LABEL,
        testing=True,
    )
    tortoise_config["timezone"] = TEST_DB_TZ

    return tortoise_config


@pytest.fixture(scope="session", autouse=True)
def initialize(request: FixtureRequest) -> Generator[None, None]:
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    with patch("tortoise.contrib.test.getDBConfig", Mock(return_value=get_test_db_config())):
        initializer(modules=TORTOISE_APP_MODELS)
    yield
    finalizer()
    loop.close()


@pytest_asyncio.fixture(autouse=True, scope="session")  # type: ignore[type-var]
def event_loop() -> None:
    pass
