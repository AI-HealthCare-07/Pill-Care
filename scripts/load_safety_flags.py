"""전처리 결과(preprocessing/out)의 08_주의사항.csv에서 운전·졸음·어지러움·음주 주의 Y/N을 읽어
drug_safety_flags 테이블에 적재한다.

실행 (프로젝트 맨 위 폴더에서):
    uv run python scripts/load_safety_flags.py --dir ~/Downloads/preprocessing --dir ~/Downloads/preprocessing\\ 2
    uv run python scripts/load_safety_flags.py --dir ... --dry-run   # DB 없이 읽기·검사만

- --dir는 out/ 폴더를 가진 폴더다. 드라이브에서 받은 zip이 두 개로 나뉘어 묶음 파일이 흩어져 있으면 둘 다 준다.
- Y → True, N → False, 빈 값 → None(모름). 다른 값이 있으면 멈춘다.
- 전체가 한 트랜잭션이다. 테이블을 비우고 다시 넣으므로 몇 번 실행해도 결과가 같다.
- drugs 테이블에 없는 약도 그대로 넣는다 (item_seq로 연결).

데이터 파일은 git에 올리지 않는다. 경로는 인자로 받는다.
"""

import argparse
import asyncio
import csv
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # scripts/에서 실행해도 app 패키지를 찾도록

from tortoise import Tortoise  # noqa: E402
from tortoise.transactions import in_transaction  # noqa: E402

from app.core.db.databases import TORTOISE_ORM  # noqa: E402
from app.models.drugs import Drug, DrugSafetyFlag, ExtractedBy  # noqa: E402

FILE_NAME = "08_주의사항.csv"
SOURCE_NAME = "preprocessing_08"
# CSV 열 이름 → 모델 필드
COLUMNS = {
    "운전주의": "drive_caution",
    "졸음": "drowsiness",
    "어지러움": "dizziness",
    "음주주의": "alcohol_caution",
}
YN = {"Y": True, "N": False, "": None}
BATCH = 2000

csv.field_size_limit(sys.maxsize)  # 주의사항 원문 칸이 기본 한도(128KB)보다 긴 약이 있음


def find_files(dirs: list[Path]) -> list[Path]:
    files = sorted(f for d in dirs for f in d.expanduser().glob(f"out/chunk_*/{FILE_NAME}"))
    chunks = [f.parent.name for f in files]
    dup = [c for c, n in Counter(chunks).items() if n > 1]
    if dup:
        raise SystemExit(f"같은 묶음의 {FILE_NAME}이 두 번 있어요: {dup}")
    return files


def read_rows(files: list[Path]) -> dict[str, dict[str, bool | None]]:
    rows: dict[str, dict[str, bool | None]] = {}
    for f in files:
        with f.open(encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            missing = {"item_seq", *COLUMNS} - set(reader.fieldnames or [])
            if missing:
                raise SystemExit(f"{f}: 열이 없어요 {sorted(missing)}")
            for line in reader:
                seq = line["item_seq"].strip()
                if not seq:
                    raise SystemExit(f"{f}: item_seq가 빈 행이 있어요")
                if seq in rows:
                    raise SystemExit(f"{f}: item_seq {seq}가 두 번 나와요")
                values = {}
                for col, field in COLUMNS.items():
                    raw = (line[col] or "").strip().upper()
                    if raw not in YN:
                        raise SystemExit(f"{f}: item_seq {seq}의 {col} 값이 Y/N이 아니에요: {line[col]!r}")
                    values[field] = YN[raw]
                rows[seq] = values
    return rows


def summarize(rows: dict[str, dict[str, bool | None]]) -> None:
    print(f"약 {len(rows):,}개")
    for col, field in COLUMNS.items():
        c = Counter(v[field] for v in rows.values())
        print(f"  {col}: Y {c[True]:,} / N {c[False]:,} / 빈 값 {c[None]:,}")
    any_y = sum(1 for v in rows.values() if True in (v["drive_caution"], v["drowsiness"], v["dizziness"]))
    print(f"  운전주의·졸음·어지러움 중 하나라도 Y: {any_y:,}")


async def load(rows: dict[str, dict[str, bool | None]]) -> None:
    await Tortoise.init(config=TORTOISE_ORM)
    try:
        async with in_transaction() as conn:
            deleted = await DrugSafetyFlag.all().using_db(conn).delete()
            objs = [
                DrugSafetyFlag(item_seq=seq, **values, extracted_by=ExtractedBy.MODEL, source_name=SOURCE_NAME)
                for seq, values in rows.items()
            ]
            # asyncpg는 한 쿼리에 인자를 32,767개까지 받으므로 직접 나눠 넣는다
            for i in range(0, len(objs), BATCH):
                await DrugSafetyFlag.bulk_create(objs[i : i + BATCH], using_db=conn)
            count = await DrugSafetyFlag.all().using_db(conn).count()
            if count != len(rows):
                raise RuntimeError(f"넣은 행 수가 달라요: 파일 {len(rows)}, 테이블 {count}")
            # drugs와 겹치는 수는 DB 안에서 센다 (item_seq 4만 개를 인자로 넘기면 asyncpg 한도를 넘음)
            result = await conn.execute_query_dict(
                f'SELECT count(*) AS n FROM "{Drug._meta.db_table}" d '
                f'JOIN "{DrugSafetyFlag._meta.db_table}" f ON f.item_seq = d.item_seq'
            )
            in_drugs = result[0]["n"]
        print(
            f"적재 완료: 지운 행 {deleted:,}, 넣은 행 {count:,} (drugs에 있는 약 {in_drugs:,}, 없는 약 {count - in_drugs:,})"
        )
    finally:
        await Tortoise.close_connections()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--dir", action="append", required=True, type=Path, help="out/ 폴더를 가진 폴더 (여러 번 줄 수 있음)"
    )
    parser.add_argument("--dry-run", action="store_true", help="DB에 넣지 않고 읽기·검사만")
    args = parser.parse_args()

    files = find_files(args.dir)
    if not files:
        raise SystemExit(f"{FILE_NAME}을 찾지 못했어요. --dir에 out/ 폴더를 가진 폴더를 주세요")
    print(f"{FILE_NAME} {len(files)}개 읽는 중")
    rows = read_rows(files)
    summarize(rows)
    if args.dry_run:
        print("--dry-run: DB에 넣지 않았어요")
        return
    asyncio.run(load(rows))


if __name__ == "__main__":
    main()
