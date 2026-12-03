"""샘플 데이터 적재: uv run python -m app.scripts.seed"""

import asyncio

from tortoise import Tortoise

from app.core.db.databases import TORTOISE_ORM
from app.models.chat import ChatPresetQuestion
from app.scripts.sample_data import PRESET_QUESTIONS, SAMPLE_DRUGS, SAMPLE_HEALTH_CONTENTS
from app.services.drug_import import ensure_health_contents, upsert_drug


async def seed() -> None:
    for record in SAMPLE_DRUGS:
        await upsert_drug(record)
    await ensure_health_contents(SAMPLE_HEALTH_CONTENTS)
    for order_no, text in enumerate(PRESET_QUESTIONS, start=1):
        await ChatPresetQuestion.update_or_create(defaults={"question_text": text}, order_no=order_no)


async def main() -> None:
    await Tortoise.init(config=TORTOISE_ORM)
    try:
        await seed()
        print(f"샘플 의약품 {len(SAMPLE_DRUGS)}건, 건강정보 {len(SAMPLE_HEALTH_CONTENTS)}건, 프리셋 질문 적재 완료")
    finally:
        await Tortoise.close_connections()


if __name__ == "__main__":
    asyncio.run(main())
