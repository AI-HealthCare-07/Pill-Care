from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.main import app
from app.models.documents import Document, OcrResult
from app.services.documents import OCR_FAILED_MESSAGE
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
    def tearDown(self) -> None:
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
        # 원본 이미지는 저장하지 않음 (형식·크기만 기록)
        doc = await Document.get(id=body["documents"][0]["id"])
        assert not hasattr(doc, "file_path")
        assert doc.mime_type == "image/png"

    async def test_ocr_failure_marks_failed(self):
        app.dependency_overrides[get_ocr_client] = FailingOcrClient
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers = auth_header(await signup_and_login(client, "fail@example.com"))
            response = await self._upload(client, headers, [("a.png", PNG, "image/png")])
            detail = await client.get(f"/api/v1/documents/{response.json()['documents'][0]['id']}", headers=headers)
        assert detail.json()["status"] == "FAILED"
        # 원인 문자열(호출 주소 등)은 화면에 보내지 않고 고정 문구만
        assert detail.json()["ocr_result"]["error_message"] == OCR_FAILED_MESSAGE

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

    async def test_upload_requires_login(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/api/v1/documents",
                data={"doc_type": "PRESCRIPTION"},
                files=[("files", ("a.png", PNG, "image/png"))],
            )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED


class PiiOcrClient:
    engine = "PII"

    async def recognize(self, content: bytes, mime_type: str) -> OcrOutput:
        return OcrOutput(
            engine=self.engine,
            full_text="처방전\n환자명 김지민 주민등록번호 900101-1234567 연락처 010-1234-5678\n코메키나캡슐 1일 3회 1캡슐 3일분",
            avg_confidence=0.95,
            raw_response={"images": [{"fields": [{"inferText": "900101-1234567"}]}]},
        )


class TestDocumentPrivacy(TestCase):
    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        super().tearDown()

    async def test_ocr_text_masked_and_raw_not_saved(self):
        app.dependency_overrides[get_ocr_client] = PiiOcrClient
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers = auth_header(await signup_and_login(client, "pii@example.com"))
            response = await client.post(
                "/api/v1/documents",
                headers=headers,
                data={"doc_type": "PRESCRIPTION"},
                files=[("files", ("a.png", PNG, "image/png"))],
            )
            detail = await client.get(f"/api/v1/documents/{response.json()['documents'][0]['id']}", headers=headers)
        text = detail.json()["ocr_result"]["full_text"]
        assert "1234567" not in text and "900101-1******" in text
        assert "010-****-5678" in text
        assert "김**" in text and "김지민" not in text
        ocr = await OcrResult.get(document_id=response.json()["documents"][0]["id"])
        assert ocr.raw_response is None
