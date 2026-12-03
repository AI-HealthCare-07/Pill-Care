import shutil
import tempfile
from pathlib import Path

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.core import config
from app.main import app
from app.models.documents import Document
from app.services.ocr_client import OcrOutput, get_ocr_client
from app.tests.helpers import auth_header, signup_and_login

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64


class FailingOcrClient:
    engine = "FAILING"

    async def recognize(self, content: bytes, mime_type: str) -> OcrOutput:
        raise RuntimeError("OCR 서버 응답 없음")


class LowConfidenceOcrClient:
    engine = "LOW"

    async def recognize(self, content: bytes, mime_type: str) -> OcrOutput:
        return OcrOutput(engine=self.engine, full_text="흐릿", avg_confidence=0.3)


class TestDocumentApis(TestCase):
    def setUp(self) -> None:
        super().setUp()
        self._original_media_dir = config.MEDIA_DIR
        self.media_dir = tempfile.mkdtemp()
        config.MEDIA_DIR = self.media_dir

    def tearDown(self) -> None:
        config.MEDIA_DIR = self._original_media_dir
        shutil.rmtree(self.media_dir, ignore_errors=True)
        app.dependency_overrides.clear()
        super().tearDown()

    async def _upload(self, client: AsyncClient, headers: dict[str, str], files: list[tuple[str, bytes, str]]):
        return await client.post(
            "/api/v1/documents",
            headers=headers,
            data={"doc_type": "PRESCRIPTION"},
            files=[("files", f) for f in files],
        )

    async def test_upload_and_ocr_done(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers = auth_header(await signup_and_login(client, "doc@example.com"))
            response = await self._upload(
                client, headers, [("front.png", PNG, "image/png"), ("back.jpg", JPEG, "image/jpeg")]
            )
            assert response.status_code == status.HTTP_202_ACCEPTED
            body = response.json()
            assert len(body["documents"]) == 2
            assert {d["upload_group_id"] for d in body["documents"]} == {body["upload_group_id"]}

            # 백그라운드 OCR(개발용 Stub)이 끝난 뒤 상태 확인
            detail = await client.get(f"/api/v1/documents/{body['documents'][0]['id']}", headers=headers)
            listed = await client.get(
                "/api/v1/documents", headers=headers, params={"upload_group_id": body["upload_group_id"]}
            )
        assert detail.status_code == status.HTTP_200_OK
        assert detail.json()["status"] == "DONE"
        assert detail.json()["quality_status"] == "OK"
        assert detail.json()["ocr_result"]["engine"] == "STUB"
        assert len(listed.json()) == 2
        # 파일은 MEDIA_DIR 아래 실제 저장
        doc = await Document.get(id=body["documents"][0]["id"])
        assert (Path(self.media_dir) / doc.file_path).exists()
        assert doc.mime_type == "image/png"

    async def test_ocr_failure_marks_failed(self):
        app.dependency_overrides[get_ocr_client] = FailingOcrClient
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers = auth_header(await signup_and_login(client, "fail@example.com"))
            response = await self._upload(client, headers, [("a.png", PNG, "image/png")])
            detail = await client.get(f"/api/v1/documents/{response.json()['documents'][0]['id']}", headers=headers)
        assert detail.json()["status"] == "FAILED"
        assert "OCR 서버 응답 없음" in detail.json()["ocr_result"]["error_message"]

    async def test_low_confidence_marks_low_quality(self):
        app.dependency_overrides[get_ocr_client] = LowConfidenceOcrClient
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers = auth_header(await signup_and_login(client, "low@example.com"))
            response = await self._upload(client, headers, [("a.png", PNG, "image/png")])
            detail = await client.get(f"/api/v1/documents/{response.json()['documents'][0]['id']}", headers=headers)
        assert detail.json()["status"] == "DONE"
        assert detail.json()["quality_status"] == "LOW_QUALITY"

    async def test_reject_unsupported_file(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers = auth_header(await signup_and_login(client, "type@example.com"))
            # 확장자·Content-Type을 속여도 내용으로 판별
            response = await self._upload(client, headers, [("fake.png", b"hello world", "image/png")])
        assert response.status_code == status.HTTP_415_UNSUPPORTED_MEDIA_TYPE
        assert await Document.all().count() == 0

    async def test_reject_too_many_files(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers = auth_header(await signup_and_login(client, "many@example.com"))
            response = await self._upload(client, headers, [(f"{i}.png", PNG, "image/png") for i in range(6)])
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    async def test_other_user_cannot_access(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            owner = auth_header(await signup_and_login(client, "owner@example.com"))
            other = auth_header(await signup_and_login(client, "other@example.com"))
            response = await self._upload(client, owner, [("a.png", PNG, "image/png")])
            doc_id = response.json()["documents"][0]["id"]
            got = await client.get(f"/api/v1/documents/{doc_id}", headers=other)
            deleted = await client.delete(f"/api/v1/documents/{doc_id}", headers=other)
        assert got.status_code == status.HTTP_404_NOT_FOUND
        assert deleted.status_code == status.HTTP_404_NOT_FOUND

    async def test_delete_document(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers = auth_header(await signup_and_login(client, "del@example.com"))
            response = await self._upload(client, headers, [("a.png", PNG, "image/png")])
            doc_id = response.json()["documents"][0]["id"]
            deleted = await client.delete(f"/api/v1/documents/{doc_id}", headers=headers)
            got = await client.get(f"/api/v1/documents/{doc_id}", headers=headers)
        assert deleted.status_code == status.HTTP_204_NO_CONTENT
        assert got.status_code == status.HTTP_404_NOT_FOUND
        doc = await Document.get(id=doc_id)
        assert doc.deleted_at is not None
        assert not (Path(self.media_dir) / doc.file_path).exists()

    async def test_upload_requires_login(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/api/v1/documents",
                data={"doc_type": "PRESCRIPTION"},
                files=[("files", ("a.png", PNG, "image/png"))],
            )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
