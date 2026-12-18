"""개발·테스트용 샘플 데이터 적재: uv run python -m app.scripts.seed

실제 의약품 데이터는 의약품 DB 파트 스크립트로 적재한다:
    uv run --with openpyxl python scripts/load_e_yak.py --file <e약은요 엑셀 경로>
이 스크립트는 엑셀이 없을 때 백엔드 흐름을 확인하기 위한 샘플(item_seq SAMPLE000x) 5종과 건강정보만 넣는다.
실제 의약품이 이미 적재된 DB에서는 샘플 의약품을 넣지 않고 건강정보만 넣는다.
샘플이 실제 약과 섞이면 검색과 OCR 후보에 업체 "샘플제약"인 가짜 약이 함께 나오기 때문이다.
"""

import asyncio
import unicodedata
from datetime import datetime

from tortoise import Tortoise
from tortoise.transactions import in_transaction

from app.core import config
from app.core.db.databases import TORTOISE_ORM
from app.models.drugs import (
    AliasType,
    DosageKind,
    DrivingCheckStatus,
    DrivingCode,
    Drug,
    DrugAlias,
    DrugDosage,
    DrugText,
    ExtractedBy,
    TextSection,
    TextSource,
)
from app.models.guides import HealthContent
from app.scripts.sample_data import SAMPLE_DRUGS, SAMPLE_HEALTH_CONTENTS, SampleDrug
from app.services.driving_warning import DW_CODE, detect, ensure_warnings, overall_code
from app.services.drug_text import normalize_name
from app.services.prescription_parser import parse_official_dosage


def _compact(name: str) -> str:
    # scripts/load_e_yak.py의 item_name_normalized 규칙과 같게: NFKC, 공백 제거, 소문자
    return "".join(unicodedata.normalize("NFKC", name).split()).lower()


async def upsert_sample(sample: SampleDrug) -> Drug:
    texts = {
        TextSection.EFFICACY: sample.efficacy,
        TextSection.DOSAGE: sample.dosage,
        TextSection.WARNING: sample.warning,
        TextSection.CAUTION: sample.caution,
        TextSection.INTERACTION: sample.interaction,
        TextSection.SIDE_EFFECT: sample.side_effect,
    }
    sections = {str(k): v for k, v in texts.items() if v}
    code = DrivingCode(overall_code([DW_CODE[d.warning_type] for d in detect(sections)]))
    async with in_transaction():
        drug, _ = await Drug.update_or_create(
            defaults={
                "item_name": sample.item_name,
                "item_name_normalized": _compact(sample.item_name),
                "entp_name": sample.entp_name,
                "ingredient_name": sample.ingredient_name,
                "class_name": sample.class_name,
                "dosage_form": sample.dosage_form,
                "is_prescription": sample.is_prescription,
                "easy_summary": sample.easy_summary,
                "dw_code_strict": code,
                "dw_code_broad": code,
                "driving_check_status": DrivingCheckStatus.NO_WARNING_TEXT
                if code == DrivingCode.DW_04
                else DrivingCheckStatus.WARNING_FOUND,
                "source_updated_at": sample.source_updated_at,
                "fetched_at": datetime.now(config.TIMEZONE),
            },
            item_seq=sample.item_seq,
        )
        await DrugText.filter(drug=drug).delete()
        for section, raw in texts.items():
            if raw:
                await DrugText.create(
                    drug=drug,
                    section=section,
                    source=TextSource.E_YAK_EUN_YO,
                    raw_text=raw,
                    source_updated_at=sample.source_updated_at,
                )
        await DrugDosage.filter(drug=drug).delete()
        for seq, d in enumerate(parse_official_dosage(sample.dosage), start=1):
            await DrugDosage.create(drug=drug, seq=seq, kind=DosageKind.RULE, extracted_by=ExtractedBy.RULE, **d)
        for alias in sample.aliases:
            await DrugAlias.get_or_create(
                drug=drug,
                alias_normalized=normalize_name(alias),
                defaults={"alias": alias, "alias_type": AliasType.SHORT_NAME},
            )
    await ensure_warnings(drug)
    return drug


SAMPLE_PREFIX = "SAMPLE"


async def has_real_drugs() -> bool:
    return await Drug.exclude(item_seq__startswith=SAMPLE_PREFIX).exists()


async def seed() -> bool:
    """샘플 의약품을 넣었으면 True. 실제 의약품이 있어 건너뛰었으면 False."""
    add_drugs = not await has_real_drugs()
    if add_drugs:
        for sample in SAMPLE_DRUGS:
            await upsert_sample(sample)
    for item in SAMPLE_HEALTH_CONTENTS:
        await HealthContent.get_or_create(title=item["title"], defaults=item)
    return add_drugs


async def main() -> None:
    await Tortoise.init(config=TORTOISE_ORM)
    try:
        if await seed():
            print(f"샘플 의약품 {len(SAMPLE_DRUGS)}건, 건강정보 {len(SAMPLE_HEALTH_CONTENTS)}건 적재 완료")
        else:
            print(f"실제 의약품이 있어 샘플 의약품은 건너뜀. 건강정보 {len(SAMPLE_HEALTH_CONTENTS)}건 적재 완료")
        left = await Drug.filter(item_seq__startswith=SAMPLE_PREFIX).count()
        if left and await has_real_drugs():
            print(f"주의: 예전에 넣은 샘플 의약품 {left}건이 실제 의약품과 섞여 있음. BACKEND_GUIDE의 정리 방법 참고")
    finally:
        await Tortoise.close_connections()


if __name__ == "__main__":
    asyncio.run(main())
