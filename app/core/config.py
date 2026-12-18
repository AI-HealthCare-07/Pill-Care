import os
import uuid
import zoneinfo
from dataclasses import field
from enum import StrEnum
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Env(StrEnum):
    LOCAL = "local"
    DEV = "dev"
    PROD = "prod"


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="allow")

    ENV: Env = Env.LOCAL
    SECRET_KEY: str = f"default-secret-key{uuid.uuid4().hex}"
    TIMEZONE: zoneinfo.ZoneInfo = field(default_factory=lambda: zoneinfo.ZoneInfo("Asia/Seoul"))
    TEMPLATE_DIR: str = os.path.join(Path(__file__).resolve().parent.parent, "templates")

    DB_HOST: str = "localhost"
    DB_PORT: int = 5432
    DB_USER: str = "postgres"
    DB_PASSWORD: str = "pw1234"
    DB_NAME: str = "ai_health"
    DB_CONNECT_TIMEOUT: int = 5
    DB_CONNECTION_POOL_MAXSIZE: int = 10

    COOKIE_DOMAIN: str = "localhost"

    # 비로그인 헤더(X-Session-Token)로 임시 사용자를 쓰는 경로. 만료·동의 기록이 없어 기본은 끈다.
    # frontend_v5는 로그인·데모 토큰(Authorization: Bearer)만 쓴다. 테스트와 scripts/load_test.py용으로만 켠다.
    GUEST_SESSION_TOKEN_ENABLED: bool = False

    # 업로드 제한 (원본 이미지는 저장하지 않고 메모리에서 OCR 후 파기)
    UPLOAD_MAX_FILES: int = 5
    UPLOAD_MAX_FILE_SIZE_MB: int = 10

    # CLOVA OCR (값이 없으면 개발용 StubOcrClient 사용)
    CLOVA_OCR_URL: str | None = None
    CLOVA_OCR_SECRET: str | None = None

    # LLM (비우면 규칙 기반 모드)
    ANTHROPIC_API_KEY: str | None = None
    LLM_MODEL: str = "claude-opus-5-5"
    LLM_EFFORT: str = "low"
    LLM_TIMEOUT_SECONDS: float = 30.0

    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_MINUTES: int = 14 * 24 * 60
    JWT_LEEWAY: int = 5
