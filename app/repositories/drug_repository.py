"""의약품 품목 묶음 조회: item_seq → 원문·용법·부작용·처치를 한 dict로 묶는다.

scripts/export_drug_bundle.py(데이터 담당)의 get_drug_bundles()를 백엔드에서 쓰도록 옮겼다.
묶음 형식은 그 스크립트의 JSON과 같다 (texts.{섹션} = {"text_id", "raw_text"}, driving = 분류 코드 + 정의서 문구 + 원문 문장).
"""

from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from app.models.drugs import (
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
from app.services.drug_text import source_rank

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


def plain(v: Any) -> Any:
    """JSON으로 내보내기 좋은 값으로: enum → 값, Decimal → 숫자, 날짜 → 문자열."""
    if hasattr(v, "value"):
        return v.value
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() else float(v.normalize())
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return v


def compact(row: dict[str, Any], drop: tuple[str, ...] = ("drug_id",)) -> dict[str, Any]:
    """NULL과 내부 키를 뺀다 (LLM 입력을 짧게)."""
    return {k: plain(v) for k, v in row.items() if k not in drop and v is not None}


async def _grouped(model: Any, ids: list[int], fields: list[str]) -> dict[int, list[dict[str, Any]]]:
    out: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in await model.filter(drug_id__in=ids).order_by("drug_id", "seq").values(*fields):
        out[r["drug_id"]].append(r)
    return out


def driving_info(d: dict[str, Any], warnings: list[dict[str, Any]]) -> dict[str, Any]:
    """운전주의: code_strict/code_broad + 정의서 문구(type_*, label_*) + 원문 문장(warnings)."""
    out: dict[str, Any] = {}
    for basis in ("strict", "broad"):
        code = d[f"dw_code_{basis}"]
        out[f"code_{basis}"] = plain(code)
        if code is not None:
            info = DRIVING_CODE_INFO[DrivingCode(code)]
            out[f"type_{basis}"] = info["type"]
            out[f"label_{basis}"] = info["label"]
    out["warnings"] = warnings
    return out


async def get_drug_bundles(item_seqs: list[str]) -> list[dict[str, Any]]:
    """item_seq 목록 → 품목 묶음 목록 (입력 순서 유지, 없는 코드는 건너뜀)."""
    drugs = await Drug.filter(item_seq__in=item_seqs).values(*DRUG_FIELDS)
    by_seq = {d["item_seq"]: d for d in drugs}
    ids = [d["id"] for d in drugs]

    # 뒤 공백만 지운다: 앞을 지우면 문장 위치(offset)가 DB 원문과 어긋난다
    texts: dict[int, dict[str, dict[str, Any]]] = defaultdict(dict)
    other_texts: dict[int, list[dict[str, Any]]] = defaultdict(list)
    # 한 섹션에 출처가 여러 개면 drug_text.SOURCE_PRIORITY의 앞 출처 (뒤 출처부터 넣어 앞 출처가 덮어쓰게)
    rows = (
        await DrugText.filter(drug_id__in=ids).order_by("id").values("id", "drug_id", "section", "source", "raw_text")
    )
    for t in sorted(rows, key=lambda t: -source_rank(t["source"])):
        section = plain(t["section"])
        if replaced := texts[t["drug_id"]].get(section):
            other_texts[t["drug_id"]].append({"section": section, **replaced})
        texts[t["drug_id"]][section] = {"text_id": t["id"], "raw_text": t["raw_text"].rstrip()}

    warnings: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for w in (
        await DrugDrivingWarning.filter(drug_id__in=ids)
        .order_by("drug_id", "start_offset", "id")
        .values("id", "drug_id", "warning_type", "source_field", "source_text", "start_offset", "end_offset")
    ):
        warnings[w["drug_id"]].append(
            {
                "warning_id": w["id"],
                "warning_type": plain(w["warning_type"]),
                "section": plain(w["source_field"]),
                "text": w["source_text"],
                "start_offset": w["start_offset"],
                "end_offset": w["end_offset"],
            }
        )

    symptoms = await _grouped(DrugSymptom, ids, SYMPTOM_FIELDS)
    dosages = await _grouped(DrugDosage, ids, DOSAGE_FIELDS)
    side_effects = await _grouped(DrugSideEffect, ids, SIDE_EFFECT_FIELDS)
    actions = await _grouped(DrugAction, ids, ACTION_FIELDS)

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
                # 같은 섹션의 다른 출처 원문. 한쪽에만 있는 음주 금지 문구를 놓치지 않으려고 둔다 (retrieve.mandatory_warnings)
                "other_texts": other_texts[i],
                "symptoms": [compact(r, ("drug_id", "seq")) for r in symptoms[i]],
                # dosage_id는 출처(message_sources.dosage_id)를 남길 때 쓴다
                "dosages": [{"dosage_id": r["id"], **compact(r, ("drug_id", "id"))} for r in dosages[i]],
                "side_effects": [compact(r) for r in side_effects[i]],
                "actions": [compact(r) for r in actions[i]],
            }
        )
    return bundles


async def drug_summaries(item_seqs: list[str]) -> list[dict[str, Any]]:
    """화면 표시용 가벼운 조회: item_seq, item_name, 운전주의 분류(넓게). 입력 순서 유지."""
    rows = await Drug.filter(item_seq__in=item_seqs).values("item_seq", "item_name", "dw_code_broad")
    by_seq = {r["item_seq"]: r for r in rows}
    return [
        {
            "item_seq": s,
            "item_name": by_seq[s]["item_name"],
            "driving_class": plain(by_seq[s]["dw_code_broad"]) or "",  # 분석 전 (validate.NOT_ANALYZED)
        }
        for s in item_seqs
        if s in by_seq
    ]
