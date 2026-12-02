"""품목 묶음 조회: item_seq → 원문·용법·부작용·처치를 한 JSON으로 묶는다.

묶음 조회 함수 get_drug_bundles()는 app/repositories/drug_repository.py에 있다
(챗봇이 같은 함수를 쓴다).

실행 (프로젝트 맨 위 폴더에서, 적재가 끝난 DB 기준):
    uv run python scripts/export_drug_bundle.py --item-seq 195700020
    uv run python scripts/export_drug_bundle.py --item-seq 195700020 200808876 --out bundles.json
    uv run python scripts/export_drug_bundle.py --sample 16 --out sample_bundles.json

--sample N: 운전주의 분류(엄격) DW-01~04에서 고르게, 경고 원문이 있는 품목과
            용법 행이 많은 품목을 섞어서 고른다. 같은 DB면 항상 같은 품목이 나온다.
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tortoise import Tortoise, connections  # noqa: E402

from app.core.db.databases import TORTOISE_ORM  # noqa: E402
from app.repositories.drug_repository import get_drug_bundles  # noqa: E402


async def pick_sample(n: int) -> list[str]:
    """DW 코드별로 고르게. 코드마다 절반은 경고 원문 있는 품목, 절반은 용법 행이 많은 품목."""
    conn = connections.get("default")
    per_code = max(1, n // 4)
    picked: list[str] = []
    for code in ["DW-01", "DW-02", "DW-03", "DW-04"]:
        rows = await conn.execute_query_dict(
            """
            SELECT d.item_seq,
                   EXISTS (SELECT 1 FROM drug_texts t
                           WHERE t.drug_id = d.id AND t.section = 'WARNING') AS has_warning,
                   (SELECT count(*) FROM drug_dosages x WHERE x.drug_id = d.id) AS n_dosage
            FROM drugs d
            WHERE d.dw_code_strict = $1
            ORDER BY md5(d.item_seq)
            """,
            [code],
        )
        warn = [r["item_seq"] for r in rows if r["has_warning"]]
        many = [r["item_seq"] for r in sorted(rows, key=lambda r: -r["n_dosage"])]
        chosen: list[str] = []
        for pool in (warn[: (per_code + 1) // 2], many):
            for s in pool:
                if len(chosen) >= per_code:
                    break
                if s not in chosen and s not in picked:
                    chosen.append(s)
        picked += chosen
    return picked[:n]


async def main() -> None:
    parser = argparse.ArgumentParser(description="품목 묶음 JSON 조회")
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--item-seq", nargs="+", help="품목기준코드 (여러 개 가능)")
    g.add_argument("--sample", type=int, help="샘플 품목 수 (DW 코드별로 고르게)")
    parser.add_argument("--out", type=Path, help="저장할 JSON 경로 (없으면 화면에 출력)")
    args = parser.parse_args()

    await Tortoise.init(config=TORTOISE_ORM)
    try:
        seqs = args.item_seq or await pick_sample(args.sample)
        bundles = await get_drug_bundles(seqs)
    finally:
        await Tortoise.close_connections()

    missing = sorted(set(seqs) - {b["item_seq"] for b in bundles})
    if missing:
        print(f"DB에 없는 품목코드: {missing}", file=sys.stderr)

    text = json.dumps(bundles, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
        print(f"{len(bundles)}품목 → {args.out}")
        for b in bundles:
            print(f"  {b['item_seq']}  {b['driving']['code_strict']}  {b['item_name']}"
                  f"  (원문 {len(b['texts'])}섹션, 용법 {len(b['dosages'])}, "
                  f"부작용 {len(b['side_effects'])}, 처치 {len(b['actions'])})")
    else:
        print(text)


if __name__ == "__main__":
    asyncio.run(main())
