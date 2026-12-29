from typing import Any

from fastapi import HTTPException, status
from tortoise.expressions import Case, Q, When

from app.models.drugs import Drug, DrugAction, DrugAlias, DrugDosage, DrugIngredient, TextSection
from app.services.driving_warning import drug_driving_summary, source_citation
from app.services.drug_matching import display_strength
from app.services.drug_text import (
    SECTION_CAUTION,
    SECTION_DOSAGE,
    SECTION_EFFICACY,
    SECTION_INTERACTION,
    SECTION_SIDE_EFFECT,
    SECTION_WARNING,
    load_sections,
    normalize_name,
)

MAX_INTERACTIONS = 5
INGREDIENT_SEP = " | "  # drugs.ingredient_name에서 성분을 잇는 구분자 (전처리 적재 기준)


def unique_ingredients(names: list[str]) -> list[str]:
    """같은 성분 이름을 처음 나온 순서대로 하나만 남긴다.

    허가정보에는 같은 성분이 여러 줄로 들어 있는 약이 있다. 원문이 같은 줄을 반복했거나(수출용, 복합 포장),
    서방정의 속방층과 서방층처럼 함량이 다른 경우다. 데이터는 그대로 두고 화면에 보여 줄 이름만 줄인다.
    """
    return list(dict.fromkeys(n.strip() for n in names if n and n.strip()))


def ingredient_label(ingredient_name: str | None) -> str | None:
    if not ingredient_name:
        return ingredient_name
    return INGREDIENT_SEP.join(unique_ingredients(ingredient_name.split("|")))


def drug_brief(drug: Drug) -> dict[str, Any]:
    return {
        "drug_id": drug.id,
        "item_seq": drug.item_seq,
        "item_name": drug.item_name,
        "entp_name": drug.entp_name,
        "main_ingredient": ingredient_label(drug.ingredient_name),
        "strength": display_strength(drug.item_name),
        "class_name": drug.class_name,
        "dosage_form": drug.dosage_form,
        "is_prescription": drug.is_prescription,
        "permit_status": drug.cancel_status or "정상",
        "driving_check_status": drug.driving_check_status,
        "dw_code_strict": drug.dw_code_strict,
        "dw_code_broad": drug.dw_code_broad,
    }


class DrugService:
    async def search(self, keyword: str, page: int, size: int) -> tuple[int, list[Drug]]:
        normalized = normalize_name(keyword)
        compact = "".join(keyword.split()).lower()  # drugs.item_name_normalized 기준 (공백 제거·소문자)
        alias_ids = await DrugAlias.filter(alias_normalized__contains=normalized).values_list("drug_id", flat=True)
        query = Drug.filter(
            Q(item_name__icontains=keyword.strip())
            | Q(item_name_normalized__contains=compact)
            | Q(ingredient_name__icontains=keyword.strip())
            | Q(id__in=list(alias_ids))
        )
        total = await query.count()
        # 제품명 일치를 성분 일치보다 먼저 (예: '페니라민' → 페니라민정이 클로르페니라민 함유 감기약들보다 앞에)
        # "0": 제품명이 검색어로 시작  "1": 제품명에 포함  "2": 별칭  "3": 성분만 일치 (asyncpg가 문자열만 받아 한 자리 문자로 정렬)
        word = keyword.strip()
        rank = Case(
            When(Q(item_name__istartswith=word) | Q(item_name_normalized__startswith=compact), then="0"),
            When(Q(item_name__icontains=word) | Q(item_name_normalized__contains=compact), then="1"),
            When(id__in=list(alias_ids) or [0], then="2"),
            default="3",
        )
        drugs = await query.annotate(rank=rank).order_by("rank", "item_name").offset((page - 1) * size).limit(size)
        return total, drugs

    async def get_by_item_seq(self, item_seq: str) -> Drug:
        drug = await Drug.get_or_none(item_seq=item_seq)
        if drug is None:
            # FR-013: 조회 실패는 '확인 불가'로 명확히 반환
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={
                    "error_detail": "해당 품목기준코드의 의약품 정보를 찾을 수 없습니다.",
                    "lookup_status": "UNVERIFIED",
                },
            )
        return drug

    async def detail(self, drug: Drug) -> dict[str, Any]:
        sections = await load_sections(drug.id)
        dosages = await DrugDosage.filter(drug=drug).order_by("seq", "id")
        ingredients = await DrugIngredient.filter(drug=drug).order_by("id")
        interactions = await DrugAction.filter(drug=drug, section=TextSection.INTERACTION).order_by("seq")
        brief = drug_brief(drug)
        # 같은 성분, 같은 함량이 반복된 줄은 하나로 본다 (함량이 하나뿐인 약만 함량을 따로 보여 줌)
        amounts = list(dict.fromkeys((i.ingredient_name, i.amount, i.unit) for i in ingredients))
        if len(amounts) == 1 and amounts[0][1] is not None:
            _, amount, unit = amounts[0]
            brief["strength"] = f"{format(amount.normalize(), 'f')}{unit or ''}"
        return {
            **brief,
            # 의약품 DB 파트 drug_ingredients / drug_actions (프론트 약 상세의 성분·함량, 병용 주의)
            "main_ingredients": unique_ingredients([i.ingredient_name for i in ingredients])
            or unique_ingredients((drug.ingredient_name or "").split("|")),
            "dur_info": list(
                dict.fromkeys(
                    f"{a.target or '이 약을 쓰는 모든 사람'}: {a.action_type or a.action}"
                    for a in interactions
                    if a.action_type or a.action
                )
            )[:MAX_INTERACTIONS],
            "efficacy": sections.get(SECTION_EFFICACY),
            "easy_summary": drug.easy_summary,
            "symptom_tags": drug.symptom_tags,
            "official_dosage_raw": sections.get(SECTION_DOSAGE),
            "official_warning_raw": sections.get(SECTION_WARNING),
            "official_caution_raw": sections.get(SECTION_CAUTION),
            "official_interaction_raw": sections.get(SECTION_INTERACTION),
            "official_side_effects_raw": sections.get(SECTION_SIDE_EFFECT),
            "pill_image_url": drug.pill_image_url,
            "structured_dosages": [
                {
                    "dosage_id": d.id,
                    "kind": d.kind,
                    "target_text": d.target_text,
                    "dose_min": float(d.dose_min) if d.dose_min is not None else None,
                    "dose_max": float(d.dose_max) if d.dose_max is not None else None,
                    "dose_unit": d.dose_unit,
                    "times_min": d.times_min,
                    "times_max": d.times_max,
                    "route": d.route,
                    "timing": d.timing,
                    "dose_raw": d.dose_raw,
                    "guide_text": d.guide_text,
                    "extracted_by": d.extracted_by,
                    "verified": d.verified,
                }
                for d in dosages
            ],
            "driving": await drug_driving_summary(drug),
            "source_metadata": {
                **source_citation(drug),
                "last_synced_at": drug.fetched_at.isoformat() if drug.fetched_at else None,
            },
        }

    async def similar(self, drug: Drug, limit: int = 10) -> list[Drug]:
        """의료진 상담용 비교: 같은 성분 → 같은 약효군 순."""
        conditions = Q()
        if drug.ingredient_code:
            conditions |= Q(ingredient_code=drug.ingredient_code)
        if drug.ingredient_name:
            conditions |= Q(ingredient_name=drug.ingredient_name)
        if drug.class_name:
            conditions |= Q(class_name=drug.class_name)
        if not conditions.children and not conditions.filters:
            return []
        return await Drug.filter(conditions).exclude(id=drug.id).order_by("item_name").limit(limit)
