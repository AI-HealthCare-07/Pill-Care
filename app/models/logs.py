from enum import StrEnum

from tortoise import fields, models

from app.models.users import User


class ApiProvider(StrEnum):
    CLOVA_OCR = "CLOVA_OCR"
    CLAUDE = "CLAUDE"
    OPENAI_EMBEDDING = "OPENAI_EMBEDDING"
    MFDS_API = "MFDS_API"


class SyncStatus(StrEnum):
    SUCCESS = "SUCCESS"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"


class ExternalApiLog(models.Model):
    id = fields.BigIntField(primary_key=True)
    provider = fields.CharEnumField(enum_type=ApiProvider, max_length=20)
    endpoint = fields.CharField(max_length=100)
    user: fields.ForeignKeyNullableRelation[User] = fields.ForeignKeyField(
        "models.User", related_name=False, on_delete=fields.SET_NULL, null=True
    )
    success = fields.BooleanField()
    status_code = fields.IntField(null=True)
    latency_ms = fields.IntField(null=True)
    error_message = fields.TextField(null=True)
    created_at = fields.DatetimeField(auto_now_add=True, db_index=True)

    class Meta:
        table = "external_api_logs"


class DataSyncLog(models.Model):
    id = fields.BigIntField(primary_key=True)
    source_name = fields.CharField(max_length=100)
    started_at = fields.DatetimeField()
    finished_at = fields.DatetimeField(null=True)
    rows_upserted = fields.IntField(default=0)
    rows_failed = fields.IntField(default=0)
    status = fields.CharEnumField(enum_type=SyncStatus, max_length=10)
    error_message = fields.TextField(null=True)

    class Meta:
        table = "data_sync_logs"
