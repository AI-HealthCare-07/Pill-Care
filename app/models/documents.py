from enum import StrEnum
from typing import Any

from tortoise import fields, models

from app.models.enums import JobStatus
from app.models.users import User


class DocType(StrEnum):
    PRESCRIPTION = "PRESCRIPTION"  # 처방전
    PILL_ENVELOPE = "PILL_ENVELOPE"  # 약봉투
    DRUG_PACKAGE = "DRUG_PACKAGE"  # 의약품 포장지·설명서 (FR-001)
    OTHER = "OTHER"


class QualityStatus(StrEnum):
    OK = "OK"
    LOW_QUALITY = "LOW_QUALITY"  # 흐림·빛 반사 등으로 재촬영 권장 (FR-007)


class Document(models.Model):
    id = fields.BigIntField(primary_key=True)
    user: fields.ForeignKeyRelation[User] = fields.ForeignKeyField(
        "models.User", related_name="documents", on_delete=fields.CASCADE, db_index=True
    )
    # 한 번에 올린 여러 장(처방전 앞뒤, 포장지 여러 면)을 묶는 ID
    upload_group_id = fields.UUIDField(db_index=True)
    doc_type = fields.CharEnumField(enum_type=DocType, max_length=20)
    # 원본 이미지는 저장하지 않음 (즉시 파기, NFR-004). 형식·크기만 기록
    mime_type = fields.CharField(max_length=50)
    file_size = fields.IntField()
    # 처방 의료기관명·처방일: OCR/LLM 추출 후 사용자가 확인·수정
    institution_name = fields.CharField(max_length=100, null=True)
    issued_date = fields.DateField(null=True)
    status = fields.CharEnumField(enum_type=JobStatus, max_length=20, default=JobStatus.PENDING)
    # OCR 전에는 판단 불가하므로 null
    quality_status = fields.CharEnumField(enum_type=QualityStatus, max_length=20, null=True)
    created_at = fields.DatetimeField(auto_now_add=True)
    deleted_at = fields.DatetimeField(null=True)

    ocr_results: fields.ReverseRelation["OcrResult"]

    class Meta:
        table = "documents"


class OcrResult(models.Model):
    id = fields.BigIntField(primary_key=True)
    document: fields.ForeignKeyRelation[Document] = fields.ForeignKeyField(
        "models.Document", related_name="ocr_results", on_delete=fields.CASCADE, db_index=True
    )
    engine = fields.CharField(max_length=30)
    # CLOVA 원본 응답은 개인정보가 섞여 있어 저장하지 않음 (항상 null). 필요 시 개인정보 없는 요약만
    raw_response: fields.JSONField[Any] = fields.JSONField(null=True)
    full_text = fields.TextField(null=True)  # 주민번호·전화번호·환자명 가린 텍스트 (app/services/privacy.py)
    avg_confidence = fields.DecimalField(max_digits=4, decimal_places=3, null=True)
    # LLM이 정리한 결과 (약 이름·용법 등). 파싱 단계 구현 전까지는 null
    parsed_json: fields.JSONField[Any] = fields.JSONField(null=True)
    parse_model = fields.CharField(max_length=50, null=True)
    prompt_version = fields.CharField(max_length=20, null=True)
    ocr_ms = fields.IntField(null=True)
    parse_ms = fields.IntField(null=True)
    error_message = fields.TextField(null=True)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "ocr_results"
