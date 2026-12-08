"""운전 관련 주의문구 탐지 (DW-01~04). 규칙 기반이라 같은 원문이면 항상 같은 결과.

SAF-002: 운전 가능/불가를 확정하지 않고 공식 문구와 의료진 확인 필요성만 안내
SAF-003: 문구가 없으면 '안전'이 아니라 DW-04(확인된 운전 관련 문구 없음, 의사·약사 상담 안내)
"""

import re
from dataclasses import dataclass
from datetime import datetime

from tortoise.transactions import in_transaction

from app.core import config
from app.models.drugs import DrivingCheckStatus, DrivingWarningType, Drug, DrugDrivingWarning, ExtractedBy
from app.services.drug_text import (
    SECTION_CAUTION,
    SECTION_SIDE_EFFECT,
    SECTION_WARNING,
    split_sections,
    split_sentences,
)

_AVOID = re.compile(r"운전|기계\s*조작|기계를\s*조작|위험한\s*기계|위험이\s*수반되는\s*작업")
_DROWSY = re.compile(r"졸음|진정|나른|수면\s*유도|잠이\s*오")
_DIZZY = re.compile(r"어지러|현기증|시야|흐려|눈의\s*조절|집중력\s*저하|저혈압|실신")

DW_CODE = {
    DrivingWarningType.AVOID_DRIVING: "DW-01",
    DrivingWarningType.DROWSINESS: "DW-02",
    DrivingWarningType.DIZZINESS_VISION: "DW-03",
}
DW_PRIORITY = ["DW-01", "DW-02", "DW-03", "DW-04"]
DW_LABEL = {
    "DW-01": ("운전 회피 관련 명시적 경고", "공식 문구에 따른 운전 회피 안내"),
    "DW-02": ("졸음·진정 관련 주의", "졸음 주의"),
    "DW-03": ("어지러움·시각·인지기능 관련 주의", "운전 관련 증상 주의"),
    "DW-04": ("운전 관련 정보 미확인", "확인된 운전 관련 문구 없음"),
}
SAFETY_NOTICE = (
    "본 정보는 공식 허가사항 기반 참고 안내이며, 개인의 운전 가능 여부를 확정하지 않습니다. "
    "복용 지속 여부는 의사·약사와 확인하세요."
)
# 멘토 피드백: '안전하다' 대신 사실 그대로 + 상담 안내
NO_WARNING_NOTICE = "공식 허가사항에서 확인된 운전 관련 문구가 없습니다. 운전 전에 의사·약사와 상담하세요."
DRIVING_SAFETY_NOTICE = "운전 중에는 화면 조작을 하지 말고, 안전한 곳에 정차한 뒤 이용하세요."
_SUMMARY = {
    DrivingWarningType.AVOID_DRIVING: "복용 중 운전이나 위험한 기계 조작에 주의하라는 공식 안내가 있습니다.",
    DrivingWarningType.DROWSINESS: "졸음이나 나른함이 나타날 수 있다는 공식 안내가 있습니다.",
    DrivingWarningType.DIZZINESS_VISION: "어지러움이나 시야 이상 등 운전에 영향을 줄 수 있는 증상 안내가 있습니다.",
}
_SEARCH_SECTIONS = (SECTION_WARNING, SECTION_CAUTION, SECTION_SIDE_EFFECT)


@dataclass(frozen=True)
class DetectedWarning:
    warning_type: DrivingWarningType
    source_field: str
    sentence: str
    start: int
    end: int
    keywords: list[str]

    @property
    def summary(self) -> str:
        return _SUMMARY[self.warning_type]


def classify_sentence(sentence: str) -> tuple[DrivingWarningType, list[str]] | None:
    if _AVOID.search(sentence) and (_DROWSY.search(sentence) or _DIZZY.search(sentence) or "주의" in sentence):
        return DrivingWarningType.AVOID_DRIVING, _AVOID.findall(sentence) + _DROWSY.findall(sentence)
    if _AVOID.search(sentence) and re.search(r"하지\s*(말|마십시오|않도록)|금지|피하", sentence):
        return DrivingWarningType.AVOID_DRIVING, _AVOID.findall(sentence)
    if _DROWSY.search(sentence):
        return DrivingWarningType.DROWSINESS, _DROWSY.findall(sentence)
    if _DIZZY.search(sentence):
        return DrivingWarningType.DIZZINESS_VISION, _DIZZY.findall(sentence)
    return None


def detect(precautions: str | None) -> list[DetectedWarning]:
    sections = split_sections(precautions)
    found: list[DetectedWarning] = []
    for field in _SEARCH_SECTIONS:
        for sentence, start, end in split_sentences(sections.get(field)):
            classified = classify_sentence(sentence)
            if classified:
                wtype, keywords = classified
                found.append(DetectedWarning(wtype, field, sentence, start, end, sorted(set(keywords))))
    return found


def overall_code(codes: list[str]) -> str:
    return min(codes, key=DW_PRIORITY.index) if codes else "DW-04"


async def analyze_drug(drug: Drug) -> list[DrugDrivingWarning]:
    """원문에서 다시 탐지해 drug_driving_warnings(RULE)를 갱신하고 driving_check_status를 기록."""
    detected = detect(drug.precautions)
    async with in_transaction():
        await DrugDrivingWarning.filter(drug=drug, detected_by=ExtractedBy.RULE).delete()
        rows = [
            await DrugDrivingWarning.create(
                drug=drug,
                warning_type=d.warning_type,
                source_field=d.source_field,
                source_text=d.sentence,
                start_offset=d.start,
                end_offset=d.end,
                summary=d.summary,
                detected_by=ExtractedBy.RULE,
                source_updated_at=drug.source_updated_at,
            )
            for d in detected
        ]
        if not drug.precautions:
            drug.driving_check_status = DrivingCheckStatus.NOT_ANALYZED
        else:
            drug.driving_check_status = DrivingCheckStatus.WARNING_FOUND if rows else DrivingCheckStatus.NO_WARNING_TEXT
        drug.driving_analyzed_at = datetime.now(config.TIMEZONE)
        await drug.save(update_fields=["driving_check_status", "driving_analyzed_at", "updated_at"])
    return rows


async def drug_driving_summary(drug: Drug) -> dict[str, object]:
    """약 1개의 운전 주의 분석 결과 (API 응답용)."""
    warnings = await DrugDrivingWarning.filter(drug=drug).order_by("id")
    codes = [DW_CODE[w.warning_type] for w in warnings]
    code = overall_code(codes)
    type_label, display_label = DW_LABEL[code]
    if code == "DW-04":
        summary = NO_WARNING_NOTICE
    else:
        top = next(w for w in warnings if DW_CODE[w.warning_type] == code)
        summary = top.summary or ""
    return {
        "item_seq": drug.item_seq,
        "item_name": drug.product_name,
        "caution_code": code,
        "caution_type_label": type_label,
        "display_label": display_label,
        "summary_plain_korean": summary,
        "matched_spans": [
            {
                "warning_id": w.id,
                "caution_code": DW_CODE[w.warning_type],
                "section_name": w.source_field,
                "matched_sentence": w.source_text,
                "start_offset": w.start_offset,
                "end_offset": w.end_offset,
            }
            for w in warnings
        ],
        "source_citation": source_citation(drug),
    }


def source_citation(drug: Drug) -> dict[str, object]:
    return {
        "source_name": SOURCE_NAME_SAMPLE if drug.item_seq.startswith("SAMPLE") else SOURCE_NAME_MFDS,
        "source_updated_at": drug.source_updated_at.isoformat() if drug.source_updated_at else None,
    }


SOURCE_NAME_MFDS = "식품의약품안전처 의약품개요정보(e약은요)"
SOURCE_NAME_SAMPLE = "개발용 샘플 데이터 (공식 원문 아님)"
