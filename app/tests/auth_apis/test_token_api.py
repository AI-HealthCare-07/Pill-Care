from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.core.utils.security import hash_token
from app.main import app
from app.models.users import RefreshToken
from app.tests.helpers import extract_refresh_token, signup_and_login

REFRESH_URL = "/api/v1/auth/token/refresh"


class TestTokenAPI(TestCase):
    async def test_refresh_rotates_token(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            login = await signup_and_login(client, "rotate@example.com")
            old_rt = extract_refresh_token(login)
            response = await client.post(REFRESH_URL, cookies={"refresh_token": old_rt})
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["access_token"]
        new_rt = extract_refresh_token(response)
        assert new_rt and new_rt != old_rt
        old = await RefreshToken.get(token_hash=hash_token(old_rt))
        assert old.revoked_at is not None

    async def test_reused_refresh_token_revokes_all(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            login = await signup_and_login(client, "reuse@example.com")
            old_rt = extract_refresh_token(login)
            first = await client.post(REFRESH_URL, cookies={"refresh_token": old_rt})
            new_rt = extract_refresh_token(first)
            # 폐기된 토큰 재사용 → 거부 + 새 토큰까지 모두 폐기
            reused = await client.post(REFRESH_URL, cookies={"refresh_token": old_rt})
            after = await client.post(REFRESH_URL, cookies={"refresh_token": new_rt})
        assert reused.status_code == status.HTTP_401_UNAUTHORIZED
        assert after.status_code == status.HTTP_401_UNAUTHORIZED

    async def test_refresh_missing_token(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(REFRESH_URL)
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    async def test_logout_revokes_token(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            login = await signup_and_login(client, "logout@example.com")
            rt = extract_refresh_token(login)
            logout = await client.post("/api/v1/auth/logout", cookies={"refresh_token": rt})
            response = await client.post(REFRESH_URL, cookies={"refresh_token": rt})
        assert logout.status_code == status.HTTP_200_OK
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
