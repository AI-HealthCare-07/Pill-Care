from httpx import ASGITransport, AsyncClient
from tortoise.contrib.test import TestCase

from app.main import app


class TestHealth(TestCase):
    async def test_health_without_login(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/api/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
