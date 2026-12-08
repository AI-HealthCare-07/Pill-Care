from datetime import date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from app.dtos.base import BaseSerializerModel
from app.models.documents import DocType, QualityStatus
from app.models.enums import JobStatus


class OcrResultSummary(BaseSerializerModel):
    engine: str
    full_text: str | None
    avg_confidence: float | None
    parsed_json: dict[str, Any] | list[Any] | None
    ocr_ms: int | None
    parse_ms: int | None
    error_message: str | None
    created_at: datetime


class DocumentResponse(BaseSerializerModel):
    id: int
    upload_group_id: UUID
    doc_type: DocType
    mime_type: str
    file_size: int
    status: JobStatus
    quality_status: QualityStatus | None
    institution_name: str | None
    issued_date: date | None
    created_at: datetime
    ocr_result: OcrResultSummary | None = None


class DocumentUploadResponse(BaseModel):
    upload_group_id: UUID
    documents: list[DocumentResponse]
