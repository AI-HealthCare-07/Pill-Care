"""OCR 포장 사진 매칭용 자료를 새봄 님 전처리 결과에서 적재한다.

- drug_barcodes: 12_바코드 (품목별 표준코드). 포장 사진의 바코드 숫자로 제품을 바로 찾는다.
- drug_labels: 01_원문의 영문명·영문 업체명·제조자·성상·저장방법·총량. 제품명이 없는 성분표 면을
  같은 성분 복제약끼리 구분할 때 쓴다 (drugs·drug_texts는 scripts/load_preprocessed.py가 채운다).

실행 (프로젝트 맨 위 폴더에서):
    uv run python scripts/load_ocr_reference.py --dir ~/Downloads/preprocessing --dir ~/Downloads/preprocessing\\ 2
    uv run python scripts/load_ocr_reference.py --xlsx "~/oz_final 자료/data/약품_전처리_전체(포장 포함).xlsx"
    uv run python scripts/load_ocr_reference.py --dir ... --dry-run   # DB 없이 읽기·검사만

- --dir는 out/ 폴더를 가진 폴더다 (out/chunk_*/01_원문.csv, 12_바코드.csv). 두 폴더에 흩어져 있으면 둘 다 준다.
- --xlsx는 시트를 하나로 합친 엑셀 파일이다 (01_원문·12_바코드 시트). 읽는 데 몇 분 걸린다.
- 바코드 칸에 코드가 쉼표로 여러 개 있으면 나눈다. 숫자 8~14자리가 아닌 값은 건너뛰고 개수만 알린다.
- 전체가 한 트랜잭션이다. 두 테이블을 비우고 다시 넣으므로 몇 번 실행해도 결과가 같다.
- drugs 테이블에 없는 약도 그대로 넣는다 (item_seq로 연결).

데이터 파일은 git에 올리지 않는다. 경로는 인자로 받는다.
"""

import argparse
import asyncio
import csv
import re
import sys
from collections import Counter
from collections.abc import Iterable, Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # scripts/에서 실행해도 app 패키지를 찾도록

from tortoise import Tortoise  # noqa: E402
from tortoise.transactions import in_transaction  # noqa: E402

from app.core.db.databases import TORTOISE_ORM  # noqa: E402
from app.models.drugs import Drug, DrugBarcode, DrugLabel  # noqa: E402

BARCODE_SHEET = "12_바코드"
LABEL_SHEET = "01_원문"
SOURCE_NAME = "preprocessing"
BATCH = 2000
_CODE = re.compile(r"\d{8,14}")
# 01_원문 열 → drug_labels 필드 (CharField는 길이 제한)
LABEL_COLUMNS = {
    "english_name": ("english_name", 300),
    "company_english": ("company_english", 200),
    "manufacturer": ("manufacturer", 500),
    "appearance": ("appearance", None),
    "storage": ("storage", None),
    "total_content": ("total_content", None),
}

csv.field_size_limit(sys.maxsize)  # 01_원문의 주의사항 칸이 기본 한도(128KB)보다 긴 약이 있음

Row = dict[str, str]


def find_files(dirs: list[Path], sheet: str) -> list[Path]:
    files = sorted(f for d in dirs for f in d.expanduser().glob(f"out/chunk_*/{sheet}.csv"))
    chunks = [f.parent.name for f in files]
    dup = [c for c, n in Counter(chunks).items() if n > 1]
    if dup:
        raise SystemExit(f"같은 묶음의 {sheet}.csv가 두 번 있어요: {dup}")
    if not files:
        raise SystemExit(f"{sheet}.csv를 찾지 못했어요. --dir에 out/ 폴더를 가진 폴더를 주세요")
    return files


def csv_rows(files: list[Path], need: set[str]) -> Iterator[Row]:
    for f in files:
        with f.open(encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            missing = need - set(reader.fieldnames or [])
            if missing:
                raise SystemExit(f"{f}: 열이 없어요 {sorted(missing)}")
            for line in reader:
                yield {k: line[k] or "" for k in need}


def xlsx_rows(path: Path, sheet: str, need: set[str]) -> Iterator[Row]:
    import openpyxl

    wb = openpyxl.load_workbook(path.expanduser(), read_only=True)
    if sheet not in wb.sheetnames:
        raise SystemExit(f"{path}: {sheet} 시트가 없어요")
    it = wb[sheet].iter_rows(values_only=True)
    header = [str(h) for h in next(it)]
    missing = need - set(header)
    if missing:
        raise SystemExit(f"{path}: {sheet} 시트에 열이 없어요 {sorted(missing)}")
    pos = {k: header.index(k) for k in need}
    for row in it:
        yield {k: "" if row[i] is None else str(row[i]) for k, i in pos.items()}


def collect_barcodes(rows: Iterable[Row], stats: Counter[str]) -> set[tuple[str, str]]:
    out: set[tuple[str, str]] = set()
    for line in rows:
        seq = line["item_seq"].strip()
        if not seq:
            stats["바코드: item_seq 빈 행 (건너뜀)"] += 1
            continue
        for part in re.split(r"[,;\s]+", line["barcode"].strip()):
            if not part:
                continue
            if _CODE.fullmatch(part):
                out.add((seq, part))
            else:
                stats["바코드: 숫자 8~14자리가 아닌 값 (건너뜀)"] += 1
    return out


def collect_labels(rows: Iterable[Row], stats: Counter[str]) -> dict[str, dict[str, str | None]]:
    out: dict[str, dict[str, str | None]] = {}
    for line in rows:
        seq = line["item_seq"].strip()
        if not seq:
            stats["표기 정보: item_seq 빈 행 (건너뜀)"] += 1
            continue
        if seq in out:
            raise SystemExit(f"{LABEL_SHEET}: item_seq {seq}가 두 번 나와요")
        values: dict[str, str | None] = {}
        for col, (name, limit) in LABEL_COLUMNS.items():
            v = line[col].strip() or None
            if v and limit and len(v) > limit:
                stats[f"표기 정보: {col} {limit}자 넘어 자름"] += 1
                v = v[:limit]
            values[name] = v
        out[seq] = values
    return out


def summarize(pairs: set[tuple[str, str]], labels: dict[str, dict[str, str | None]], stats: Counter[str]) -> None:
    codes = Counter(code for _, code in pairs)
    print(f"바코드 {len(pairs):,}행 (약 {len({s for s, _ in pairs}):,}개, 코드 {len(codes):,}개)")
    shared = sum(1 for n in codes.values() if n > 1)
    if shared:
        print(f"  여러 약에 같은 코드: {shared:,}개 (OCR에서는 후보 여러 개로 보여 사용자 확인)")
    print(f"표기 정보 {len(labels):,}개")
    for col, (name, _) in LABEL_COLUMNS.items():
        print(f"  {col} 있음: {sum(1 for v in labels.values() if v[name]):,}")
    for k, v in sorted(stats.items()):
        print(f"  {k}: {v:,}")


async def load(pairs: set[tuple[str, str]], labels: dict[str, dict[str, str | None]]) -> None:
    await Tortoise.init(config=TORTOISE_ORM)
    try:
        async with in_transaction() as conn:
            gone_b = await DrugBarcode.all().using_db(conn).delete()
            gone_l = await DrugLabel.all().using_db(conn).delete()
            codes = [DrugBarcode(item_seq=s, barcode=c, source_name=SOURCE_NAME) for s, c in sorted(pairs)]
            rows = [DrugLabel(item_seq=s, **v, source_name=SOURCE_NAME) for s, v in sorted(labels.items())]
            # asyncpg는 한 쿼리에 인자를 32,767개까지 받으므로 직접 나눠 넣는다
            for i in range(0, len(codes), BATCH):
                await DrugBarcode.bulk_create(codes[i : i + BATCH], using_db=conn)
            for i in range(0, len(rows), BATCH):
                await DrugLabel.bulk_create(rows[i : i + BATCH], using_db=conn)
            n_b = await DrugBarcode.all().using_db(conn).count()
            n_l = await DrugLabel.all().using_db(conn).count()
            if (n_b, n_l) != (len(pairs), len(labels)):
                raise RuntimeError(f"넣은 행 수가 달라요: 바코드 {len(pairs)}/{n_b}, 표기 정보 {len(labels)}/{n_l}")
            result = await conn.execute_query_dict(
                f'SELECT count(*) AS n FROM "{Drug._meta.db_table}" d '
                f'WHERE EXISTS (SELECT 1 FROM "{DrugBarcode._meta.db_table}" b WHERE b.item_seq = d.item_seq)'
            )
        print(
            f"적재 완료: 바코드 {gone_b:,}행 지우고 {n_b:,}행, 표기 정보 {gone_l:,}행 지우고 {n_l:,}행 "
            f"(바코드가 있는 drugs 약 {result[0]['n']:,}개)"
        )
    finally:
        await Tortoise.close_connections()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dir", action="append", type=Path, help="out/ 폴더를 가진 폴더 (여러 번 줄 수 있음)")
    parser.add_argument("--xlsx", type=Path, help="시트를 합친 엑셀 파일 (01_원문·12_바코드 시트)")
    parser.add_argument("--dry-run", action="store_true", help="DB에 넣지 않고 읽기·검사만")
    args = parser.parse_args()
    if bool(args.dir) == bool(args.xlsx):
        raise SystemExit("--dir 또는 --xlsx 중 하나를 주세요")

    stats: Counter[str] = Counter()
    need_b = {"item_seq", "barcode"}
    need_l = {"item_seq", *LABEL_COLUMNS}
    if args.xlsx:
        print(f"{args.xlsx.name} 읽는 중 (시트마다 1분쯤)")
        pairs = collect_barcodes(xlsx_rows(args.xlsx, BARCODE_SHEET, need_b), stats)
        labels = collect_labels(xlsx_rows(args.xlsx, LABEL_SHEET, need_l), stats)
    else:
        pairs = collect_barcodes(csv_rows(find_files(args.dir, BARCODE_SHEET), need_b), stats)
        labels = collect_labels(csv_rows(find_files(args.dir, LABEL_SHEET), need_l), stats)
    summarize(pairs, labels, stats)
    if args.dry_run:
        print("--dry-run: DB에 넣지 않았어요")
        return
    asyncio.run(load(pairs, labels))


if __name__ == "__main__":
    main()
