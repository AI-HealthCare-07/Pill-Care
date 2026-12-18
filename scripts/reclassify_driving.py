"""이미 적재한 의약품의 운전주의 코드(dw_code_*)를 12/17 회의 기준으로 다시 정한다.

실행 (프로젝트 맨 위 폴더에서):
    uv run python scripts/reclassify_driving.py --preview   # 바뀌는 개수만 보고 취소
    uv run python scripts/reclassify_driving.py             # 실제 적용

- 기준은 app/services/driving_warning.classify_drug (scripts/load_preprocessed.py와 같음).
  DW-01은 '운전을 피하라'가 명시된 약만, 운전 주의 문장에 졸음이 있으면 DW-02, 그 밖의 운전 주의는 DW-03,
  '영향 없음·연구 안 됨' 문장만 있으면 DW-04.
- 읽는 것: drug_texts(경고·주의사항·부작용, 허가정보 원문 우선) + drug_safety_flags(전처리 Y/N)
- 바꾸는 것: drugs.dw_code_broad·dw_code_strict·driving_check_status, drug_driving_warnings는 전부 비운다
  (근거 문장 규칙도 바뀌었으므로. 앱이 필요할 때 다시 찾는다. 가이드·상담의 참조 칸은 NULL이 된다)
- 전처리 플래그가 없고 원문에서도 운전 문장을 못 찾은 약은 그대로 둔다 (예전 방식으로 넣은 약).
- 테이블 구조는 바뀌지 않는다 (마이그레이션 없음). 전체가 한 트랜잭션.
"""

import argparse
import asyncio
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # scripts/에서 실행해도 app 패키지를 찾도록

from tortoise import Tortoise  # noqa: E402
from tortoise.transactions import in_transaction  # noqa: E402

from app.core.db.databases import TORTOISE_ORM  # noqa: E402
from app.models.drugs import TextSection  # noqa: E402
from app.services.driving_warning import classify_drug  # noqa: E402
from app.services.drug_text import source_rank  # noqa: E402

BATCH = 2000
SECTIONS = [TextSection.WARNING.value, TextSection.CAUTION.value, TextSection.SIDE_EFFECT.value]
FLAG_FIELDS = ("drive_caution", "drowsiness", "dizziness")


def _value(v: Any) -> str | None:
    return None if v is None else str(getattr(v, "value", v))


async def _batch_sections(conn: Any, ids: list[int]) -> dict[int, dict[str, str]]:
    rows = await conn.execute_query_dict(
        "SELECT drug_id, section, source, raw_text FROM drug_texts "
        "WHERE drug_id = ANY($1::bigint[]) AND section = ANY($2::text[]) ORDER BY id",
        [ids, SECTIONS],
    )
    picked: dict[int, dict[str, tuple[int, str]]] = {}
    for r in rows:  # 섹션마다 출처 우선순위가 가장 앞인 행 (load_sections와 같은 규칙)
        rank = source_rank(r["source"])
        cur = picked.setdefault(r["drug_id"], {}).get(r["section"])
        if cur is None or rank < cur[0]:
            picked[r["drug_id"]][r["section"]] = (rank, r["raw_text"])
    return {drug_id: {sec: text for sec, (_, text) in secs.items()} for drug_id, secs in picked.items()}


async def classify_all(conn: Any) -> tuple[list[dict[str, Any]], Counter[tuple[str, str]], int]:
    """(바뀌는 약 목록, 이전→이후 개수, 그대로 둔 약 수)."""
    drugs = await conn.execute_query_dict(
        "SELECT d.id, d.dw_code_broad, d.dw_code_strict, d.driving_check_status, "
        "f.drive_caution, f.drowsiness, f.dizziness, (f.item_seq IS NOT NULL) AS has_flags "
        "FROM drugs d LEFT JOIN drug_safety_flags f ON f.item_seq = d.item_seq ORDER BY d.id"
    )
    changes: list[dict[str, Any]] = []
    moves: Counter[tuple[str, str]] = Counter()
    kept = 0
    for i in range(0, len(drugs), BATCH):
        part = drugs[i : i + BATCH]
        sections = await _batch_sections(conn, [d["id"] for d in part])
        for d in part:
            flags = {f: d[f] for f in FLAG_FIELDS} if d["has_flags"] else None
            code, status = classify_drug(sections.get(d["id"], {}), flags)
            old = _value(d["dw_code_broad"])
            if flags is None and code is None:
                kept += 1
                continue
            new = _value(code)
            moves[(old or "없음", new or "없음")] += 1
            same = (old, _value(d["dw_code_strict"]), _value(d["driving_check_status"])) == (new, new, status.value)
            if not same:
                changes.append({"id": d["id"], "code": new, "status": status.value})
        print(f"분류 {min(i + BATCH, len(drugs)):,}/{len(drugs):,}", end="\r")
    print()
    return changes, moves, kept


def print_moves(moves: Counter[tuple[str, str]], kept: int) -> None:
    print("=== 이전 → 이후 (dw_code_broad) ===")
    codes = sorted({c for pair in moves for c in pair})
    print("이전\\이후 " + "".join(f"{c:>8}" for c in codes))
    for old in codes:
        print(f"{old:>8} " + "".join(f"{moves.get((old, new), 0):>8,}" for new in codes))
    after: Counter[str] = Counter()
    for (_, new), n in moves.items():
        after[new] += n
    print("이후 합계:", dict(sorted(after.items())))
    print(f"그대로 둔 약 (플래그 없음 + 운전 문장 없음): {kept:,}")


async def run(preview: bool) -> None:
    await Tortoise.init(config=TORTOISE_ORM)
    try:
        async with in_transaction() as conn:
            t = time.perf_counter()
            changes, moves, kept = await classify_all(conn)
            print_moves(moves, kept)
            for i in range(0, len(changes), BATCH):
                part = changes[i : i + BATCH]
                await conn.execute_query(
                    "UPDATE drugs d SET dw_code_broad = c.code, dw_code_strict = c.code, "
                    "driving_check_status = c.status, updated_at = now() "
                    "FROM unnest($1::bigint[], $2::text[], $3::text[]) AS c(id, code, status) WHERE d.id = c.id",
                    [[c["id"] for c in part], [c["code"] for c in part], [c["status"] for c in part]],
                )
            result = await conn.execute_query_dict(
                "WITH d AS (DELETE FROM drug_driving_warnings RETURNING 1) SELECT count(*) AS n FROM d"
            )
            print(f"drugs 수정: {len(changes):,} / drug_driving_warnings 지움: {result[0]['n']:,}")
            print(f"걸린 시간 {time.perf_counter() - t:.0f}s")
            if preview:
                raise _RollbackError
    except _RollbackError:
        print("--preview: 전부 취소했어요")
    finally:
        await Tortoise.close_connections()


class _RollbackError(Exception):
    pass


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--preview", action="store_true", help="적용해 보고 집계만 본 뒤 취소")
    asyncio.run(run(parser.parse_args().preview))


if __name__ == "__main__":
    main()
