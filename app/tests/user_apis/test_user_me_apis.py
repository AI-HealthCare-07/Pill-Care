from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.main import app
from app.models.users import User
from app.tests.helpers import DEFAULT_PASSWORD, auth_header, extract_refresh_token, signup_and_login


class TestUserMeApis(TestCase):
    async def test_get_user_me(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            login = await signup_and_login(client, "me@example.com")
            response = await client.get("/api/v1/users/me", headers=auth_header(login))
        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        assert body["email"] == "me@example.com"
        assert body["role"] == "USER"
        assert "password_hash" not in body

    async def test_update_user_me(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            login = await signup_and_login(client, "update@example.com")
            response = await client.patch(
                "/api/v1/users/me",
                json={"name": "수정후", "tts_enabled": True},
                headers=auth_header(login),
            )
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["name"] == "수정후"
        assert response.json()["tts_enabled"] is True

    async def test_get_user_me_unauthorized(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/api/v1/users/me")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    async def test_withdraw_user_me(self):
        email = "withdraw@example.com"
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            login = await signup_and_login(client, email)
            rt = extract_refresh_token(login)
            response = await client.delete("/api/v1/users/me", headers=auth_header(login))
            me = await client.get("/api/v1/users/me", headers=auth_header(login))
            refresh = await client.post("/api/v1/auth/token/refresh", cookies={"refresh_token": rt})
            relogin = await client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
        assert response.status_code == status.HTTP_200_OK
        assert (await User.get(email=email)).deleted_at is not None
        assert me.status_code == status.HTTP_401_UNAUTHORIZED
        assert refresh.status_code == status.HTTP_401_UNAUTHORIZED
        assert relogin.status_code == status.HTTP_401_UNAUTHORIZED
