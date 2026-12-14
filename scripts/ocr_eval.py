"""저장해 둔 CLOVA 응답(JSON) 폴더를 한 번에 평가한다: 약 이름 인식률 (OCR 파트 Raw V2.2 엔진 + 팀 DB).

예진 님 batch_ocr_eval_v22.py의 평가 방식(정답표 file,item_seq → Top1/Top5)을 팀 PostgreSQL drugs 기준으로 옮긴 것.
CLOVA를 다시 호출하지 않는다.

사용법 (프로젝트 폴더, DB가 켜져 있어야 함):
    uv run python -m scripts.ocr_eval "Claude outputs/clova"
    uv run python -m scripts.ocr_eval "Claude outputs/clova" --labels labels.csv --out ocr_eval.md
정답표(labels.csv): file,item_seq 두 칸. file은 JSON 파일 이름(예: cofu.json). 약이 여러 개면 같은 file로 여러 줄.
정답표가 없으면 후보가 나온 비율만 계산하고, labels_template.csv를 만들어 준다.
"""

import argparse
import asyncio
import csv
import json
import time
from pathlib import Path

from tortoise import Tortoise

from app.core.db.databases import TORTOISE_ORM
from app.models.drugs import Drug
from app.services import ocr_yejin


def load_labels(path: Path | None) -> dict[str, set[str]]:
    labels: dict[str, set[str]] = {}
    if path:
        with path.open(encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                if r.get("file") and r.get("item_seq"):
                    labels.setdefault(r["file"].strip(), set()).add(r["item_seq"].strip())
    return labels


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ocr_dir", type=Path)
    ap.add_argument("--labels", type=Path)
    ap.add_argument("--out", type=Path, help="결과 표(markdown)")
    args = ap.parse_args()
    files = sorted(args.ocr_dir.glob("*.json"))
    if not files:
        raise SystemExit("JSON 파일이 없습니다.")
    labels = load_labels(args.labels)
    await Tortoise.init(config=TORTOISE_ORM)
    try:
        engine_start = time.perf_counter()
        await ocr_yejin.get_engine()
        build_ms = (time.perf_counter() - engine_start) * 1000
        known = set(await Drug.all().values_list("item_seq", flat=True))
        rows, top1, top5, labeled, with_candidate, missing_in_db = [], 0, 0, 0, 0, 0
        for path in files:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
            started = time.perf_counter()
            hits, pages = await ocr_yejin.name_candidates(payload)
            ms = (time.perf_counter() - started) * 1000
            usable = [h for h in hits if not h.get("selection_blocked")]
            seqs = [str(h["item_seq"]) for h in usable]
            with_candidate += bool(seqs)
            expected = labels.get(path.name, set())
            hit1 = hit5 = ""
            if expected:
                labeled += 1
                missing_in_db += not (expected & known)
                hit1 = "O" if seqs[:1] and seqs[0] in expected else "X"
                hit5 = "O" if expected & set(seqs[:5]) else "X"
                top1 += hit1 == "O"
                top5 += hit5 == "O"
            top = usable[0] if usable else None
            rows.append(
                [
                    path.name,
                    ocr_yejin.ocr_name(top, pages) if top else "-",
                    f"{top['name']} [{top['item_seq']}]" if top else "후보 없음",
                    f"{top['score']:.2f}" if top else "-",
                    ";".join(sorted(expected)) or "-",
                    hit1 or "-",
                    hit5 or "-",
                    f"{ms:.0f}",
                ]
            )
            print(f"{path.name}: {rows[-1][2]}")
        lines = [
            f"# OCR 약 이름 인식 평가 ({len(files)}장, 제품 사전 {len(known)}개, 엔진 준비 {build_ms:.0f}ms)",
            "",
            "| 파일 | OCR 글자 | 1순위 후보 | 점수 | 정답 | Top1 | Top5 | 처리(ms) |",
            "|---|---|---|---|---|---|---|---|",
            *["| " + " | ".join(r) + " |" for r in rows],
            "",
            f"- 후보가 나온 사진: {with_candidate}/{len(files)}",
        ]
        if labeled:
            lines += [
                f"- Top1 정확도: {top1}/{labeled} ({top1 / labeled:.0%})",
                f"- Top5 정확도: {top5}/{labeled} ({top5 / labeled:.0%})",
                f"- 정답 약이 DB에 없는 사진: {missing_in_db} (DB 범위 문제, OCR 문제와 구분)",
            ]
        else:
            template = args.ocr_dir / "labels_template.csv"
            with template.open("w", encoding="utf-8-sig", newline="") as f:
                csv.writer(f).writerows([["file", "item_seq"], *[[p.name, ""] for p in files]])
            lines.append(f"- 정답표 없음: {template}에 정답 품목코드를 채워 --labels로 다시 실행하면 Top1/Top5 계산")
        report = "\n".join(lines)
        print("\n" + report)
        if args.out:
            args.out.write_text(report + "\n", encoding="utf-8")
            print(f"저장: {args.out}")
    finally:
        await Tortoise.close_connections()


if __name__ == "__main__":
    asyncio.run(main())
