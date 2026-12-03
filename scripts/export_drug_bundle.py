"""품목 묶음 조회: item_seq → 원문·용법·부작용·처치를 한 JSON으로 묶는다.

LLM 파트와 "어떤 형식으로 받을지" 맞추기 위한 초안이다. 형식이 정해지면
get_drug_bundles()를 백엔드 repositories로 옮겨 쓰면 된다.

실행 (프로젝트 맨 위 폴더에서, 적재가 끝난 DB 기준):
    uv run python scripts/export_drug_bundle.py --item-seq 195700020
    uv run python scripts/export_drug_bundle.py --item-seq 195700020 200808876 --out bundles.json
    uv run python scripts/export_drug_bundle.py --sample 16 --out sample_bundles.json

--sample N: 운전주의 분류(엄격) DW-01~04에서 고르게, 경고 원문이 있는 품목과
            용법 행이 많은 품목을 섞어서 고른다. 같은 DB면 항상 같은 품목이 나온다.

출처(근거)로 남길 id (모두 재적재해도 바뀌지 않음)
- texts.{섹션}.text_id        → drug_texts.id
- dosages[].dosage_id          → drug_dosages.id
- driving.warnings[].warning_id → drug_driving_warnings.id (운전주의 원문 문장, 아직 비어 있음)

driving: code_strict/code_broad(기존) + type_*/label_*(요구사항 정의서 8장 문구) + warnings(원문 문장)
"""

import argparse
import asyncio
import json
import sys
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tortoise import Tortoise, connections  # noqa: E402

from app.core.db.databases import TORTOISE_ORM  # noqa: E402
from app.models.drugs import (  # noqa: E402
    DRIVING_CODE_INFO,
    DrivingCode,
    Drug,
    DrugAction,
    DrugDosage,
    DrugDrivingWarning,
    DrugSideEffect,
    DrugSymptom,
    DrugText,
    TextSection,
)

SECTION_ORDER = [s.value for s in TextSection]

DRUG_FIELDS = [
    "id",
    "item_seq",
    "item_name",
    "entp_name",
    "dw_code_strict",
    "dw_code_broad",
    "symptom_tags",
    "pill_image_url",
    "source_updated_at",
]
SYMPTOM_FIELDS = ["drug_id", "seq", "raw_term", "category", "standard_term", "easy_term"]
DOSAGE_FIELDS = [
    "drug_id",
    "seq",
    "kind",
    "target_text",
    "target_group",
    "age_min_months",
    "age_max_months",
    "condition_text",
    "dose_min",
    "dose_max",
    "dose_unit",
    "dose_raw",
    "times_min",
    "times_max",
    "times_max_limit",
    "daily_max_raw",
    "min_interval_hours",
    "timing",
    "route",
    "duration",
    "adjustment_text",
    "guide_text",
    "guide_tags",
    "confidence",
    "source_text",
    "id",
]
SIDE_EFFECT_FIELDS = [
    "drug_id",
    "seq",
    "kind",
    "frequency",
    "frequency_basis",
    "effect",
    "standard_term",
    "easy_term",
    "detail",
    "body_system",
    "target",
    "condition",
    "note",
]
ACTION_FIELDS = ["drug_id", "seq", "section", "frequency", "target", "condition", "action", "action_type"]


def plain(v):
    """JSON으로 내보내기 좋은 값으로: enum → 값, Decimal → 숫자, 날짜 → 문자열."""
    if hasattr(v, "value"):
        return v.value
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() else float(v.normalize())
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return v


def compact(row: dict, drop: tuple = ("drug_id",)) -> dict:
    """NULL과 내부 키를 뺀다 (LLM 입력을 짧게)."""
    return {k: plain(v) for k, v in row.items() if k not in drop and v is not None}


def driving_info(d: dict, warnings: list[dict]) -> dict:
    """운전주의: 기존 키(code_strict, code_broad)는 그대로 두고 정의서 문구와 원문 문장을 더한다."""
    out = {}
    for basis in ("strict", "broad"):
        code = d[f"dw_code_{basis}"]
        out[f"code_{basis}"] = plain(code)
        if code is not None:
            info = DRIVING_CODE_INFO[DrivingCode(code)]
            out[f"type_{basis}"] = info["type"]
            out[f"label_{basis}"] = info["label"]
    out["warnings"] = warnings
    return out


async def get_drug_bundles(item_seqs: list[str]) -> list[dict]:
    """item_seq 목록 → 품목 묶음 목록 (입력 순서 유지, 없는 코드는 건너뜀)."""
    drugs = await Drug.filter(item_seq__in=item_seqs).values(*DRUG_FIELDS)
    by_seq = {d["item_seq"]: d for d in drugs}
    ids = [d["id"] for d in drugs]

    # text_id는 답변 출처(근거)를 남길 때 쓴다. 재적재해도 바뀌지 않는다 (품목·섹션·출처 기준 upsert).
    # 뒤 공백만 지운다: 앞을 지우면 문장 위치(offset)가 DB 원문(raw_text)과 어긋난다.
    texts: defaultdict[int, dict] = defaultdict(dict)
    for t in await DrugText.filter(drug_id__in=ids).values("id", "drug_id", "section", "raw_text"):
        texts[t["drug_id"]][plain(t["section"])] = {"text_id": t["id"], "raw_text": t["raw_text"].rstrip()}

    # 운전주의 원문 문장 (팀 결정: 안내는 의약품 원문 문구로). 아직 비어 있으면 빈 목록.
    warnings = defaultdict(list)
    for w in (
        await DrugDrivingWarning.filter(drug_id__in=ids)
        .order_by("drug_id", "start_offset", "id")
        .values("id", "drug_id", "warning_type", "source_field", "source_text", "start_offset", "end_offset")
    ):
        warnings[w["drug_id"]].append(
            {
                "warning_id": w["id"],  # guide_sources.driving_warning_id로 근거를 남길 때 쓴다
                "warning_type": w["warning_type"],
                "section": w["source_field"],
                "text": w["source_text"],
                "start_offset": w["start_offset"],
                "end_offset": w["end_offset"],
            }
        )

    async def grouped(model, fields):
        out = defaultdict(list)
        for r in await model.filter(drug_id__in=ids).order_by("drug_id", "seq").values(*fields):
            out[r["drug_id"]].append(r)
        return out

    symptoms = await grouped(DrugSymptom, SYMPTOM_FIELDS)
    dosages = await grouped(DrugDosage, DOSAGE_FIELDS)
    side_effects = await grouped(DrugSideEffect, SIDE_EFFECT_FIELDS)
    actions = await grouped(DrugAction, ACTION_FIELDS)

    bundles = []
    for seq in item_seqs:
        d = by_seq.get(seq)
        if d is None:
            continue
        i = d["id"]
        bundles.append(
            {
                "item_seq": d["item_seq"],
                "item_name": d["item_name"],
                "entp_name": d["entp_name"],
                "source": "식약처 e약은요",
                "source_updated_at": plain(d["source_updated_at"]),
                "driving": driving_info(d, warnings[i]),
                "symptom_tags": d["symptom_tags"] or [],
                "pill_image_url": d["pill_image_url"],
                "texts": {s: texts[i][s] for s in SECTION_ORDER if s in texts[i]},
                "symptoms": [compact(r, ("drug_id", "seq")) for r in symptoms[i]],
                # dosage_id는 guide_sources.dosage_id로 근거를 남길 때 쓴다
                "dosages": [{"dosage_id": r["id"], **compact(r, ("drug_id", "id"))} for r in dosages[i]],
                "side_effects": [compact(r) for r in side_effects[i]],
                "actions": [compact(r) for r in actions[i]],
            }
        )
    return bundles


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
            print(
                f"  {b['item_seq']}  {b['driving']['code_strict']}  {b['item_name']}"
                f"  (원문 {len(b['texts'])}섹션, 용법 {len(b['dosages'])}, "
                f"부작용 {len(b['side_effects'])}, 처치 {len(b['actions'])})"
            )
    else:
        print(text)


if __name__ == "__main__":
    asyncio.run(main())
