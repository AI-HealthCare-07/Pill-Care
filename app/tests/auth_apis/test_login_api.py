from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.core.utils.security import hash_token
from app.main import app
from app.models.users import RefreshToken, User
from app.tests.helpers import DEMO_BODY, extract_refresh_token, signup_and_login


class TestLoginAPI(TestCase):
    async def test_login_success(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await signup_and_login(client, "login@example.com")
        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        assert body["access_token"]
        assert body["is_demo"] is False
        refresh_token = extract_refresh_token(response)
        assert refresh_token
        # DB에는 원문이 아닌 해시만 저장
        assert await RefreshToken.filter(token_hash=hash_token(refresh_token)).exists()
        assert not await RefreshToken.filter(token_hash=refresh_token).exists()

    async def test_login_wrong_password(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await signup_and_login(client, "wrongpw@example.com")
            response = await client.post(
                "/api/v1/auth/login", json={"email": "wrongpw@example.com", "password": "Wrong123!"}
            )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    async def test_login_unknown_email(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/api/v1/auth/login", json={"email": "nobody@example.com", "password": "Password123!"}
            )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    async def test_demo_login(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post("/api/v1/auth/demo", json=DEMO_BODY)
            assert response.status_code == status.HTTP_201_CREATED
            assert response.json()["is_demo"] is True
            me = await client.get(
                "/api/v1/users/me", headers={"Authorization": f"Bearer {response.json()['access_token']}"}
            )
        assert me.status_code == status.HTTP_200_OK
        assert me.json()["is_demo"] is True
        assert me.json()["email"] is None

    async def test_demo_login_without_required_consents_is_rejected(self):
        one_missing = {"consents": DEMO_BODY["consents"][1:]}
        refused = {"consents": [{**DEMO_BODY["consents"][0], "agreed": False}, *DEMO_BODY["consents"][1:]]}
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            for body in (None, {}, {"consents": []}, one_missing, refused):
                response = await client.post("/api/v1/auth/demo", json=body)
                assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT, body
        assert await User.filter(is_demo=True).count() == 0
