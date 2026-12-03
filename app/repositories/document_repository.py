from datetime import datetime
from uuid import UUID

from app.core import config
from app.models.documents import DocType, Document, OcrResult
from app.models.users import User


class DocumentRepository:
    def __init__(self):
        self._model = Document

    async def create(
        self,
        *,
        user: User,
        upload_group_id: UUID,
        doc_type: DocType,
        file_path: str,
        mime_type: str,
        file_size: int,
    ) -> Document:
        return await self._model.create(
            user=user,
            upload_group_id=upload_group_id,
            doc_type=doc_type,
            file_path=file_path,
            mime_type=mime_type,
            file_size=file_size,
        )

    async def get(self, document_id: int) -> Document | None:
        return await self._model.get_or_none(id=document_id, deleted_at__isnull=True)

    async def get_for_user(self, user_id: int, document_id: int) -> Document | None:
        return await self._model.get_or_none(id=document_id, user_id=user_id, deleted_at__isnull=True)

    async def list_for_user(self, user_id: int, upload_group_id: UUID | None, limit: int) -> list[Document]:
        query = self._model.filter(user_id=user_id, deleted_at__isnull=True)
        if upload_group_id is not None:
            query = query.filter(upload_group_id=upload_group_id)
        return await query.order_by("-created_at", "-id").limit(limit)

    async def soft_delete(self, document: Document) -> None:
        document.deleted_at = datetime.now(config.TIMEZONE)
        await document.save(update_fields=["deleted_at"])

    async def latest_ocr_result(self, document_id: int) -> OcrResult | None:
        return await OcrResult.filter(document_id=document_id).order_by("-created_at", "-id").first()

    async def latest_ocr_results(self, document_ids: list[int]) -> dict[int, OcrResult]:
        results = await OcrResult.filter(document_id__in=document_ids).order_by("created_at", "id")
        # 같은 문서의 결과가 여러 개면 가장 마지막 것이 남음
        return {r.document_id: r for r in results}  # type: ignore[attr-defined]
