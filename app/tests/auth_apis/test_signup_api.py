from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.main import app
from app.models.users import User, UserConsent
from app.tests.helpers import signup_payload


class TestSignupAPI(TestCase):
    async def test_signup_success(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post("/api/v1/auth/signup", json=signup_payload("Test@Example.com"))
        assert response.status_code == status.HTTP_201_CREATED
        user = await User.get(id=response.json()["user_id"])
        assert user.email == "test@example.com"  # 소문자로 저장
        assert user.password_hash != "Password123!"
        assert await UserConsent.filter(user=user).count() == 5

    async def test_signup_duplicate_email(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await client.post("/api/v1/auth/signup", json=signup_payload("dup@example.com"))
            response = await client.post("/api/v1/auth/signup", json=signup_payload("dup@example.com"))
        assert response.status_code == status.HTTP_409_CONFLICT

    async def test_signup_invalid_email(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post("/api/v1/auth/signup", json=signup_payload("invalid-email"))
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    async def test_signup_weak_password(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/api/v1/auth/signup", json=signup_payload("weak@example.com", password="password1")
            )
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    async def test_signup_missing_required_consent(self):
        consents = [{"consent_type": "TERMS", "agreed": True}, {"consent_type": "PRIVACY", "agreed": False}]
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/api/v1/auth/signup", json=signup_payload("consent@example.com", consents=consents)
            )
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert not await User.filter(email="consent@example.com").exists()
