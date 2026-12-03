"""의약품 데이터 적재 (개발용 샘플 / e약은요 CSV).

e약은요 CSV 열 이름: itemSeq, itemName, entpName, efcyQesitm, useMethodQesitm, atpnWarnQesitm,
atpnQesitm, intrcQesitm, seQesitm, depositMethodQesitm, updateDe, itemImage
(e_drug_data_all.xlsx를 엑셀에서 'CSV UTF-8'로 저장하면 그대로 사용 가능)
"""

import csv
import io
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from tortoise.transactions import in_transaction

from app.core import config
from app.models.drugs import AliasType, Drug, DrugAlias, DrugDosage, ExtractedBy, HealthContent
from app.models.logs import DataSyncLog, SyncStatus
from app.services import driving_warning
from app.services.drug_text import (
    SECTION_CAUTION,
    SECTION_INTERACTION,
    SECTION_SIDE_EFFECT,
    SECTION_STORAGE,
    SECTION_WARNING,
    build_precautions,
    normalize_name,
)
from app.services.prescription_parser import parse_official_dosage


@dataclass
class DrugRecord:
    item_seq: str
    product_name: str
    company: str | None = None
    ingredient_name: str | None = None
    class_name: str | None = None
    dosage_form: str | None = None
    is_prescription: bool = False
    efficacy: str | None = None
    dosage: str | None = None
    warning: str | None = None
    caution: str | None = None
    interaction: str | None = None
    side_effect: str | None = None
    storage: str | None = None
    easy_summary: str | None = None
    pill_image_url: str | None = None
    source_updated_at: date | None = None
    aliases: tuple[str, ...] = ()


async def upsert_drug(record: DrugRecord) -> Drug:
    precautions = build_precautions(
        {
            SECTION_WARNING: record.warning,
            SECTION_CAUTION: record.caution,
            SECTION_INTERACTION: record.interaction,
            SECTION_SIDE_EFFECT: record.side_effect,
            SECTION_STORAGE: record.storage,
        }
    )
    values: dict[str, Any] = {
        "product_name": record.product_name,
        "company": record.company,
        "ingredient_name": record.ingredient_name,
        "class_name": record.class_name,
        "dosage_form": record.dosage_form,
        "is_prescription": record.is_prescription,
        "efficacy": record.efficacy,
        "dosage": record.dosage,
        "precautions": precautions,
        "easy_summary": record.easy_summary,
        "pill_image_url": record.pill_image_url,
        "source_updated_at": record.source_updated_at,
        "fetched_at": datetime.now(config.TIMEZONE),
    }
    async with in_transaction():
        drug, _ = await Drug.update_or_create(defaults=values, item_seq=record.item_seq)
        # 허가 용법 구조화 (규칙 추출분만 갱신, 사람이 입력한 MANUAL은 유지)
        await DrugDosage.filter(drug=drug, extracted_by=ExtractedBy.RULE).delete()
        for d in parse_official_dosage(record.dosage):
            await DrugDosage.create(
                drug=drug, extracted_by=ExtractedBy.RULE, source_updated_at=record.source_updated_at, **d
            )
        for alias in record.aliases:
            await DrugAlias.get_or_create(
                drug=drug,
                alias_normalized=normalize_name(alias),
                defaults={"alias": alias, "alias_type": AliasType.SHORT_NAME},
            )
    await driving_warning.analyze_drug(drug)
    return drug


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


def _parse_date(value: str | None) -> date | None:
    value = _clean(value)
    if not value:
        return None
    for fmt in ("%Y%m%d", "%Y-%m-%d", "%Y.%m.%d", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(value[: len(datetime.now().strftime(fmt))], fmt).date()
        except ValueError:
            continue
    return None


def record_from_edrug_row(row: dict[str, str]) -> DrugRecord:
    item_seq = _clean(row.get("itemSeq"))
    name = _clean(row.get("itemName"))
    if not item_seq or not name:
        raise ValueError("itemSeq·itemName이 비어 있습니다.")
    return DrugRecord(
        item_seq=item_seq,
        product_name=name,
        company=_clean(row.get("entpName")),
        efficacy=_clean(row.get("efcyQesitm")),
        dosage=_clean(row.get("useMethodQesitm")),
        warning=_clean(row.get("atpnWarnQesitm")),
        caution=_clean(row.get("atpnQesitm")),
        interaction=_clean(row.get("intrcQesitm")),
        side_effect=_clean(row.get("seQesitm")),
        storage=_clean(row.get("depositMethodQesitm")),
        pill_image_url=_clean(row.get("itemImage")),
        source_updated_at=_parse_date(row.get("updateDe")),
    )


async def import_edrug_csv(content: bytes, source_name: str = "e약은요 CSV") -> DataSyncLog:
    log = await DataSyncLog.create(
        source_name=source_name, started_at=datetime.now(config.TIMEZONE), status=SyncStatus.FAILED
    )
    upserted = failed = 0
    errors: list[str] = []
    try:
        text = content.decode("utf-8-sig")
        for line_no, row in enumerate(csv.DictReader(io.StringIO(text)), start=2):
            try:
                await upsert_drug(record_from_edrug_row(row))
                upserted += 1
            except Exception as exc:  # 한 행 실패가 전체를 막지 않도록
                failed += 1
                if len(errors) < 20:
                    errors.append(f"{line_no}행: {exc}")
        log.status = SyncStatus.SUCCESS if failed == 0 else (SyncStatus.PARTIAL if upserted else SyncStatus.FAILED)
    except Exception as exc:
        errors.append(str(exc))
        log.status = SyncStatus.FAILED
    log.rows_upserted, log.rows_failed = upserted, failed
    log.error_message = "\n".join(errors) if errors else None  # type: ignore[assignment]
    log.finished_at = datetime.now(config.TIMEZONE)
    await log.save()
    return log


async def ensure_health_contents(items: list[dict[str, str]]) -> None:
    for item in items:
        await HealthContent.get_or_create(title=item["title"], defaults=item)
