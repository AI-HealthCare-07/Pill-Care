"""#38 리뷰 후속: 비로그인 헤더(X-Session-Token)는 설정으로만 켜지고, 예전 가입 주소도 정식 가입과 같은 검사를 한다."""

from httpx import ASGITransport, AsyncClient
from tortoise.contrib.test import TestCase

from app.core import config
from app.main import app
from app.models.users import REQUIRED_CONSENTS, User

SIGNUP = "/api/v1/accounts/signup"


def signup_body(**over: object) -> dict:
    body: dict = {
        "email": "followup@example.com",
        "password": "Password123!",
        "nickname": "후속",
        "consents": [{"consent_type": c, "agreed": True} for c in sorted(REQUIRED_CONSENTS)],
    }
    body.update(over)
    return body


class TestGuestSessionToken(TestCase):
    async def test_header_is_ignored_when_disabled(self) -> None:
        saved = config.GUEST_SESSION_TOKEN_ENABLED
        config.GUEST_SESSION_TOKEN_ENABLED = False
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                res = await client.get("/api/v1/records", headers={"X-Session-Token": "sess_disabled12345"})
        finally:
            config.GUEST_SESSION_TOKEN_ENABLED = saved
        assert res.status_code == 401
        assert not await User.filter(email__startswith="sess_disabled12345").exists()

    async def test_header_works_when_enabled(self) -> None:
        saved = config.GUEST_SESSION_TOKEN_ENABLED
        config.GUEST_SESSION_TOKEN_ENABLED = True
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                res = await client.get("/api/v1/records", headers={"X-Session-Token": "sess_enabled123456"})
        finally:
            config.GUEST_SESSION_TOKEN_ENABLED = saved
        assert res.status_code == 200, res.text

    def test_disabled_by_default(self) -> None:
        assert type(config).model_fields["GUEST_SESSION_TOKEN_ENABLED"].default is False


class TestCompatSignupValidation(TestCase):
    async def test_weak_password_rejected(self) -> None:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            res = await client.post(SIGNUP, json=signup_body(password="password1"))
        assert res.status_code == 422
        assert not await User.filter(email="followup@example.com").exists()

    async def test_duplicate_consent_rejected(self) -> None:
        body = signup_body()
        body["consents"].append({"consent_type": body["consents"][0]["consent_type"], "agreed": False})
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            res = await client.post(SIGNUP, json=body)
        assert res.status_code == 400
        assert not await User.filter(email="followup@example.com").exists()

    async def test_valid_signup_still_works(self) -> None:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            res = await client.post(SIGNUP, json=signup_body())
        assert res.status_code == 201, res.text
