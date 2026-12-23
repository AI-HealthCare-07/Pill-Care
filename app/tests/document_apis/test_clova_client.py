"""CLOVA 호출 재시도: 일시 오류(429·5xx·시간 초과)만 한 번 더 보내고, 인증·형식 오류는 바로 실패."""

import json
from pathlib import Path

import httpx
import pytest
from tortoise.contrib.test import TestCase

from app.services.ocr_client import ClovaOcrClient

PAYLOAD = json.loads(
    (Path(__file__).resolve().parents[1] / "fixtures" / "clova" / "cofu.json").read_text(encoding="utf-8")
)


def client_with(*statuses: int) -> tuple[ClovaOcrClient, list[int]]:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        code = statuses[min(len(calls), len(statuses) - 1)]
        calls.append(code)
        return httpx.Response(code, json=PAYLOAD if code == 200 else {"code": "error"})

    transport = httpx.MockTransport(handler)
    return ClovaOcrClient("https://clova.test/general", "secret", retry_delay=0, transport=transport), calls


class TestClovaRetry(TestCase):
    async def test_retry_once_on_server_error(self):
        client, calls = client_with(503, 200)
        output = await client.recognize(b"img", "image/jpeg")
        assert calls == [503, 200]
        assert "코푸" in output.full_text

    async def test_no_retry_on_auth_error(self):
        client, calls = client_with(401, 200)
        with pytest.raises(httpx.HTTPStatusError):
            await client.recognize(b"img", "image/jpeg")
        assert calls == [401]

    async def test_gives_up_after_retries(self):
        client, calls = client_with(500, 500, 200)
        with pytest.raises(httpx.HTTPStatusError):
            await client.recognize(b"img", "image/jpeg")
        assert calls == [500, 500]


class TestClovaWebp(TestCase):
    async def test_webp_sent_as_jpeg(self):
        # CLOVA는 WebP를 받지 않아 400이 났다 (배포 서버 document 26). 보내기 전에 JPEG로 바꾼다
        import io

        from PIL import Image

        buf = io.BytesIO()
        Image.new("RGB", (40, 20), "white").save(buf, "WEBP")
        sent: dict = {}

        def handler(request: httpx.Request) -> httpx.Response:
            body = request.read()
            sent["is_jpeg"] = b"\xff\xd8\xff" in body
            sent["format_jpg"] = b'\\"format\\": \\"jpg\\"' in body or b'"format": "jpg"' in body
            sent["no_webp"] = b"RIFF" not in body
            return httpx.Response(200, json=PAYLOAD)

        client = ClovaOcrClient("https://clova.test/general", "secret", transport=httpx.MockTransport(handler))
        output = await client.recognize(buf.getvalue(), "image/webp")
        assert sent == {"is_jpeg": True, "format_jpg": True, "no_webp": True}
        assert "코푸" in output.full_text
