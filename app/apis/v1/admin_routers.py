from datetime import datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, UploadFile, status

from app.core import config
from app.dependencies.security import get_admin_user
from app.models.chat import ChatMessage, ChatRole
from app.models.documents import OcrResult
from app.models.guides import Guide
from app.models.logs import DataSyncLog, ExternalApiLog
from app.models.users import User
from app.services.drug_import import import_edrug_csv

admin_router = APIRouter(prefix="/admin", tags=["admin"])


def _p95(values: list[int]) -> int | None:
    values = sorted(v for v in values if v is not None)
    if not values:
        return None
    return values[min(len(values) - 1, int(len(values) * 0.95))]


@admin_router.get("/health")
async def health(_: Annotated[User, Depends(get_admin_user)]) -> dict[str, Any]:
    """최근 24시간 외부 API 상태와 단계별 응답시간 P95 (평가 5-1 근거)."""
    since = datetime.now(config.TIMEZONE) - timedelta(hours=24)
    api_logs = await ExternalApiLog.filter(created_at__gte=since)
    providers: dict[str, dict[str, Any]] = {}
    for log in api_logs:
        p = providers.setdefault(log.provider, {"calls": 0, "success": 0, "latencies": []})
        p["calls"] += 1
        p["success"] += int(log.success)
        p["latencies"].append(log.latency_ms)
    ocr: list[Any] = await OcrResult.filter(created_at__gte=since).values_list("ocr_ms", "parse_ms")
    guide_ms: list[Any] = await Guide.filter(created_at__gte=since).values_list("latency_ms", flat=True)
    chat_ms: list[Any] = await ChatMessage.filter(created_at__gte=since, role=ChatRole.ASSISTANT).values_list(
        "latency_ms", flat=True
    )
    return {
        "window": "24h",
        "external_apis": {
            k: {
                "calls": v["calls"],
                "success_rate": round(v["success"] / v["calls"], 3),
                "p95_ms": _p95(v["latencies"]),
            }
            for k, v in providers.items()
        },
        "stages_p95_ms": {
            "ocr": _p95([o for o, _ in ocr]),
            "parse": _p95([p for _, p in ocr]),
            "guide_generation": _p95([int(x) for x in guide_ms if x is not None]),
            "chat_answer": _p95([int(x) for x in chat_ms if x is not None]),
        },
        "counts": {"ocr": len(ocr), "guides": len(guide_ms), "chat_answers": len(chat_ms)},
    }


@admin_router.post("/drugs/sync", status_code=status.HTTP_201_CREATED)
async def sync_drugs(
    _: Annotated[User, Depends(get_admin_user)],
    file: Annotated[UploadFile, File(description="e약은요 CSV (UTF-8)")],
) -> dict[str, Any]:
    """e약은요 CSV로 의약품 데이터 갱신 (upsert + 운전 주의 재분석). 결과는 data_sync_logs에 기록."""
    log = await import_edrug_csv(await file.read(), source_name=file.filename or "upload.csv")
    return {
        "sync_log_id": log.id,
        "status": log.status,
        "rows_upserted": log.rows_upserted,
        "rows_failed": log.rows_failed,
        "error_message": log.error_message,
    }


@admin_router.get("/drugs/sync-logs")
async def sync_logs(_: Annotated[User, Depends(get_admin_user)]) -> list[dict[str, Any]]:
    logs = await DataSyncLog.all().order_by("-id").limit(20)
    return [
        {
            "sync_log_id": x.id,
            "source_name": x.source_name,
            "status": x.status,
            "rows_upserted": x.rows_upserted,
            "rows_failed": x.rows_failed,
            "started_at": x.started_at,
            "finished_at": x.finished_at,
        }
        for x in logs
    ]
