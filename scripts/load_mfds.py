"""식약처 의약품 허가정보(전문·일반의약품)를 drugs·drug_texts에 추가한다. e약은요에 없는 품목만 넣는다.

OCR 약 이름 엔진은 DB 제품 사전으로 이름을 찾기 때문에, e약은요(약 4,700개, 대부분 일반의약품)만 있으면
전문의약품은 이름을 정확히 읽어도 찾지 못한다. 예진 님이 정리한 허가정보(약 4만 건)를 그대로 옮겨 쓴다.

입력 (둘 중 하나):
    --sqlite data/pillcare.sqlite3     예진 님 통합판 DB (products + sources 테이블, source='mfds')
    --csv drug_details_flat_20000.csv 허가정보 원본 CSV (item_seq,item_name,drug_type,cancel_name,efficacy,dosage,precautions)

사용법 (프로젝트 폴더):
    uv run python -m scripts.load_mfds --sqlite "경로/pillcare.sqlite3" --dry-run   # 개수만 확인
    uv run python -m scripts.load_mfds --sqlite "경로/pillcare.sqlite3"
- 이미 있는 품목(item_seq)은 건드리지 않는다 (e약은요 원문·부작용 등 은지 님 적재 결과 유지)
- 원문: 효능→EFFICACY, 용법→DOSAGE, 사용상의 주의사항→CAUTION (source=MFDS_PERMIT)
- 운전 주의 문구는 조회할 때 원문에서 찾아 채운다 (driving_warning.ensure_warnings)
"""

import argparse
import asyncio
import csv
import json
import sqlite3
import sys
import unicodedata
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from tortoise import Tortoise
from tortoise.transactions import in_transaction

from app.core.db.databases import TORTOISE_ORM
from app.models.drugs import Drug, DrugText, TextSection, TextSource

BATCH = 500
SECTIONS = {"efficacy": TextSection.EFFICACY, "dosage": TextSection.DOSAGE, "precautions": TextSection.CAUTION}


def normalize_name(name: str) -> str:
    """load_e_yak.normalize_name과 같은 규칙 (drugs.item_name_normalized)."""
    return "".join(unicodedata.normalize("NFKC", name).split()).lower()


def from_sqlite(path: Path) -> Iterator[dict[str, Any]]:
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    try:
        sql = (
            "SELECT p.item_seq, p.name, p.drug_type, p.status, s.payload FROM products p "
            "JOIN sources s ON s.item_seq = p.item_seq AND s.source = 'mfds'"
        )
        for r in con.execute(sql):
            payload = json.loads(r["payload"])
            yield {
                "item_seq": str(r["item_seq"]),
                "item_name": r["name"],
                "drug_type": r["drug_type"],
                "cancel_name": r["status"],
                **{k: payload.get(k) for k in SECTIONS},
            }
    finally:
        con.close()


def from_csv(path: Path) -> Iterator[dict[str, Any]]:
    csv.field_size_limit(sys.maxsize)
    with path.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            yield {
                k: (r.get(k) or "").strip() or None
                for k in ("item_seq", "item_name", "drug_type", "cancel_name", *SECTIONS)
            }


async def load(rows: Iterator[dict[str, Any]], dry_run: bool) -> None:
    existing = set(await Drug.all().values_list("item_seq", flat=True))
    new, skipped, batch = 0, 0, []
    for r in rows:
        if not r.get("item_seq") or not r.get("item_name") or r["item_seq"] in existing:
            skipped += 1
            continue
        existing.add(r["item_seq"])
        batch.append(r)
        if len(batch) >= BATCH:
            new += await _insert(batch, dry_run)
            batch = []
            print(f"추가 {new:,}건", flush=True)
    new += await _insert(batch, dry_run)
    print(f"{'(확인만) ' if dry_run else ''}새로 추가 {new:,}건, 건너뜀(이미 있음·빈 값) {skipped:,}건")


async def _insert(batch: list[dict[str, Any]], dry_run: bool) -> int:
    if dry_run or not batch:
        return len(batch)
    async with in_transaction():
        drugs = [
            Drug(
                item_seq=r["item_seq"],
                item_name=r["item_name"],
                item_name_normalized=normalize_name(r["item_name"]),
                is_prescription=("전문" in r["drug_type"]) if r.get("drug_type") else None,
                cancel_status=(r.get("cancel_name") or None),
            )
            for r in batch
        ]
        await Drug.bulk_create(drugs)
        ids = dict(await Drug.filter(item_seq__in=[r["item_seq"] for r in batch]).values_list("item_seq", "id"))
        texts = [
            DrugText(drug_id=ids[r["item_seq"]], section=section, source=TextSource.MFDS_PERMIT, raw_text=str(r[key]))
            for r in batch
            for key, section in SECTIONS.items()
            if r.get(key) and str(r[key]).strip()
        ]
        await DrugText.bulk_create(texts)
    return len(batch)


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--sqlite", type=Path)
    src.add_argument("--csv", type=Path)
    ap.add_argument("--dry-run", action="store_true", help="DB에 쓰지 않고 추가될 개수만 확인")
    args = ap.parse_args()
    await Tortoise.init(config=TORTOISE_ORM)
    try:
        await load(from_sqlite(args.sqlite) if args.sqlite else from_csv(args.csv), args.dry_run)
    finally:
        await Tortoise.close_connections()


if __name__ == "__main__":
    asyncio.run(main())
