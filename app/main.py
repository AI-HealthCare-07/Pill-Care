import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import ORJSONResponse

from app.apis.v1 import v1_routers
from app.core.db.databases import initialize_tortoise
from app.services import ocr_yejin
from app.services.recovery import recover_stale_jobs


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # register_tortoise가 DB 연결 후 이 lifespan을 실행함
    await recover_stale_jobs()
    # OCR 약 이름 엔진(제품 사전) 미리 준비: 첫 업로드가 느려지지 않게 (실패해도 업로드 때 다시 만듦)
    warmup = asyncio.create_task(ocr_yejin.get_engine())
    warmup.add_done_callback(lambda t: t.exception())
    yield


app = FastAPI(
    default_response_class=ORJSONResponse,
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)
initialize_tortoise(app)


@app.get("/api/health", include_in_schema=False)
async def health() -> dict[str, str]:
    """배포 후 확인용. 로그인 없이 서버가 떠 있는지만 알려 준다 (DB 조회 없음)."""
    return {"status": "ok"}


app.include_router(v1_routers)
