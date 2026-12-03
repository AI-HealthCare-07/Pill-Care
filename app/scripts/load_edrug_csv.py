"""e약은요 CSV 적재: uv run python -m app.scripts.load_edrug_csv e_drug_data_all.csv"""

import asyncio
import sys
from pathlib import Path

from tortoise import Tortoise

from app.core.db.databases import TORTOISE_ORM
from app.services.drug_import import import_edrug_csv


async def main(path: str) -> None:
    await Tortoise.init(config=TORTOISE_ORM)
    try:
        log = await import_edrug_csv(Path(path).read_bytes(), source_name=Path(path).name)
        print(f"상태 {log.status} · 적재 {log.rows_upserted}건 · 실패 {log.rows_failed}건")
        if log.error_message:
            print(log.error_message)
    finally:
        await Tortoise.close_connections()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("사용법: python -m app.scripts.load_edrug_csv <CSV 경로>")
    asyncio.run(main(sys.argv[1]))
