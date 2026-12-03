from typing import Any

from fastapi import HTTPException, status
from tortoise.expressions import Q

from app.models.drugs import Drug, DrugAlias, DrugDosage
from app.services.driving_warning import drug_driving_summary, source_citation
from app.services.drug_text import (
    SECTION_CAUTION,
    SECTION_INTERACTION,
    SECTION_SIDE_EFFECT,
    SECTION_STORAGE,
    SECTION_WARNING,
    normalize_name,
    split_sections,
)


def drug_brief(drug: Drug) -> dict[str, Any]:
    return {
        "drug_id": drug.id,
        "item_seq": drug.item_seq,
        "item_name": drug.product_name,
        "entp_name": drug.company,
        "main_ingredient": drug.ingredient_name,
        "class_name": drug.class_name,
        "dosage_form": drug.dosage_form,
        "is_prescription": drug.is_prescription,
        "driving_check_status": drug.driving_check_status,
    }


class DrugService:
    async def search(self, keyword: str, page: int, size: int) -> tuple[int, list[Drug]]:
        normalized = normalize_name(keyword)
        alias_ids = await DrugAlias.filter(alias_normalized__contains=normalized).values_list("drug_id", flat=True)
        query = Drug.filter(
            Q(product_name__icontains=keyword.strip())
            | Q(ingredient_name__icontains=keyword.strip())
            | Q(id__in=list(alias_ids))
        )
        total = await query.count()
        drugs = await query.order_by("product_name").offset((page - 1) * size).limit(size)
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
        sections = split_sections(drug.precautions)
        dosages = await DrugDosage.filter(drug=drug).order_by("id")
        return {
            **drug_brief(drug),
            "efficacy": drug.efficacy,
            "easy_summary": drug.easy_summary,
            "official_dosage_raw": drug.dosage,
            "official_warning_raw": sections.get(SECTION_WARNING),
            "official_caution_raw": sections.get(SECTION_CAUTION),
            "official_interaction_raw": sections.get(SECTION_INTERACTION),
            "official_side_effects_raw": sections.get(SECTION_SIDE_EFFECT),
            "storage_raw": sections.get(SECTION_STORAGE),
            "pill_image_url": drug.pill_image_url,
            "structured_dosages": [
                {
                    "dosage_id": d.id,
                    "target_text": d.target_text,
                    "dose_min": float(d.dose_min) if d.dose_min is not None else None,
                    "dose_max": float(d.dose_max) if d.dose_max is not None else None,
                    "dose_unit": d.dose_unit,
                    "times_min": d.times_min,
                    "times_max": d.times_max,
                    "route": d.route,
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
        return await Drug.filter(conditions).exclude(id=drug.id).order_by("product_name").limit(limit)
