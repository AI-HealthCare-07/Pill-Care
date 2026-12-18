"""운전 주의 안내 (DW-01~04).

- 분류 코드: 의약품 DB 파트가 적재한 drugs.dw_code_broad / dw_code_strict를 그대로 쓴다
  (어느 기준을 쓸지는 scripts/load_e_yak.py의 DRIVING_STATUS_BASIS와 같게 맞춤).
  적재 때 코드를 정하는 규칙은 classify_drug (scripts/load_preprocessed.py, scripts/reclassify_driving.py가 같이 씀).
  12/17 회의: DW-01은 '운전을 피하라'가 명시된 약만. '운전 시 주의하라'는 졸음이면 DW-02, 그 밖은 DW-03.
- 근거 문장: drug_driving_warnings에 행이 없으면 drug_texts 원문에서 규칙으로 문장을 찾아 채운다 (detected_by=RULE).
  drugs 테이블의 값(분류·상태)은 바꾸지 않는다.

SAF-002: 운전 가능/불가를 확정하지 않고 공식 문구와 의료진 확인 필요성만 안내
SAF-003: 문구가 없으면 '안전'이 아니라 DW-04 (확인된 운전 관련 문구 없음, 의사·약사 상담 안내)
"""

import re
from dataclasses import dataclass
from typing import Any

from tortoise.transactions import in_transaction

from app.models.drugs import (
    DRIVING_CODE_INFO,
    DrivingCheckStatus,
    DrivingCode,
    DrivingWarningType,
    Drug,
    DrugDrivingWarning,
    ExtractedBy,
)
from app.services.drug_text import (
    SECTION_CAUTION,
    SECTION_LABEL,
    SECTION_SIDE_EFFECT,
    SECTION_WARNING,
    load_sections,
    split_sentences,
)

# scripts/load_e_yak.py의 DRIVING_STATUS_BASIS와 같은 값으로 둔다 ("broad" 넓게 / "strict" 엄격)
DRIVING_CODE_BASIS = "broad"

# 운전·기계 조작을 말하는 문장 (이 단어가 있어야 "운전 문장"으로 본다)
_DRIVE = re.compile(
    r"운전|기계\s*조작|기계를\s*조작|기계\s*(?:사용|작동)|기계류|중장비|위험한\s*기계|위험(?:이|을)?\s*(?:수반|따르)\S*\s*작업"
)
# 운전 회피 (DW-01): 운전 단어 뒤 가까이에 '피하라·하지 마라·금지' 같은 말이 있을 때만. '주의하라'는 회피가 아니다 (12/17 회의)
# '하지 않도록·삼가도록·피하도록 주의한다'는 하지 말라는 행동을 명시했으므로 회피 (12/17 확인)
_AVOID_VERB = re.compile(
    r"피[하해할함한합]|삼[가갈]|자제|금지|중지|멈[추춰]|"
    r"하지\s*(?:말|마|않도록|않아야|않는다|않습니다|않을\s*것|않는\s*것이)|"
    r"(?:하면|해서는|해선|하여서는)\s*안\s*(?:된다|됩니다|되며|됨)|(?:권장|권고)(?:되지|하지)\s*않"
)
_AVOID_WINDOW = 50  # 회피 단어 앞 이 글자 수 안에 운전 단어가 있어야 한다
# 회피 단어 바로 앞이 운전이 아닌 다른 대상이면 회피가 아니다
# ("운전 시 저혈당을 피하기 위해 주의", "운전 시에는 용량을 초과하여 복용하지 마십시오", "운전 능력을 저하하지 않는다")
_OTHER_TARGET = re.compile(r"저혈당|용량|과량|초과|음주|알코올|술을|저하|손상|방해|악화|영향|변화")
# "졸리/기면"은 앞에 글자가 붙지 않을 때만 (세파졸린·생기면·자기면역은 빼기)
_DROWSY = re.compile(
    r"졸음|졸림|(?<![가-힣])졸리|(?<![가-힣])기면|(?<!시야)몽롱|진정(?!제)|나른|수면\s*유도|잠이\s*오|반수\s*상태"
)
# "암시야"(현미경 검사 이름)는 시야 증상이 아니므로 뺀다
_DIZZY = re.compile(r"어지러|어지럼|(?<!발)현기|현훈|(?<!암)시야|흐려|눈의\s*조절|집중력\s*저하|저혈압|실신")
# 운전 문장 안에서만 보는 시각·인지 기능 단어 (DW-03). 일반 부작용 문장에서는 너무 넓어서 쓰지 않는다
_COGNITIVE = re.compile(
    r"흐릿|시각\s*장애|시력|판단|인지|사고\s*(?:력|기능)|반응\s*(?:속도|시간|능력|성)|반응성|집중|주의력|"
    r"정신적|육체적|신체적|운동\s*기능|중추\s*신경|저혈당|의식"
)
# 운전 문장이지만 운전 주의 근거가 아닌 것: 영향이 없다·연구되지 않았다 (12/17 회의: 이런 약은 DW-04)
_NO_EFFECT = re.compile(
    r"(?:영향|효과)(?:은|는|이|을)?\s*(?:전혀\s*)?(?:없|미미|관찰되지\s*않|연구되지\s*않|알려지지\s*않|알려진\s*바\s*없|평가되지\s*않)|"
    r"(?:시험|연구)(?:이|은|가|는)?\s*(?:수행|실시|시행)?(?:되|하)지\s*않|미치는\s*것으로는\s*보이지\s*않|"
    r"(?:시험|연구|자료|보고|근거|결과)(?:은|는|가|이)?\s*없|알려져\s*있지\s*않|무관|상관(?:이)?\s*없|적이\s*없|"
    r"(?:검토|평가|조사|확인)되지\s*않|이루어지지\s*않|"  # 수행된 시험은 없다, 관련된 자료는 없다
    r"(?:저하시키|손상시키)지(?:는)?\s*않|차이가\s*없|(?:장애|이상)(?:를|을)?\s*(?:일으키|유발하)지\s*않|"
    r"(?:된|한|진)\s*바(?:는|가)?\s*없|"  # 연구된·평가된·확인된·시행된 바 없다
    r"(?:영향|효과)(?:을|를|도)?\s*(?:주|미치|끼치)지\s*(?:는\s*)?않|"  # 영향을 주지 않는다, 미치지 않거나
    r"(?:예측|예상)되지(?:는)?\s*않|(?:예측|예견)할\s*수\s*(?:도\s*)?없|증거(?:는|가)?\s*없|거의\s*(?:없|미치지)"
)
_HEADING_MAX_CHARS = 20  # 이보다 짧고 마침표로 끝나지 않는 줄은 소제목으로 본다
# 조금 길어도 마침표 없이 '…에 대한 영향', '…시 주의'로 끝나는 줄은 소제목 ("2) 운전 및 기계사용 능력에 대한 영향")
_HEADING_END = re.compile(r"(?:영향|효과|주의|사항|조작|능력)\s*[:：]?\s*$")
_HEADING_END_MAX_CHARS = 45

DW_CODE = {
    DrivingWarningType.AVOID_DRIVING: "DW-01",
    DrivingWarningType.DROWSINESS: "DW-02",
    DrivingWarningType.DIZZINESS_VISION: "DW-03",
}
DW_PRIORITY = ["DW-01", "DW-02", "DW-03", "DW-04"]
# 유형·화면 표시 문구는 의약품 DB 파트의 DRIVING_CODE_INFO를 그대로 사용
DW_LABEL = {str(code.value): (info["type"], info["label"]) for code, info in DRIVING_CODE_INFO.items()}
SAFETY_NOTICE = (
    "본 정보는 공식 허가사항 기반 참고 안내이며, 개인의 운전 가능 여부를 확정하지 않습니다. "
    "복용 지속 여부는 의사·약사와 확인하세요."
)
# 멘토 피드백: '안전하다' 대신 사실 그대로 + 상담 안내
NO_WARNING_NOTICE = "공식 허가사항에서 확인된 운전 관련 문구가 없습니다. 운전 전에 의사·약사와 상담하세요."
DRIVING_SAFETY_NOTICE = "운전 중에는 화면 조작을 하지 말고, 안전한 곳에 정차한 뒤 이용하세요."
_SUMMARY = {
    "DW-01": "복용 중 운전이나 위험한 기계 조작을 피하라는 공식 안내가 있습니다.",
    "DW-02": "졸음이나 나른함이 나타날 수 있다는 공식 안내가 있습니다.",
    "DW-03": "어지러움·시야 이상 등 운전에 영향을 줄 수 있는 증상이나, 운전·기계 조작 시 주의하라는 공식 안내가 있습니다.",
    "DW-04": NO_WARNING_NOTICE,
}


def summary_plain(code: str) -> str:
    """DW 코드별 쉬운 설명 한 줄."""
    return _SUMMARY[code]


_SEARCH_SECTIONS = (SECTION_WARNING, SECTION_CAUTION, SECTION_SIDE_EFFECT)

SOURCE_NAME_MFDS = "식품의약품안전처 의약품개요정보(e약은요)"
SOURCE_NAME_SAMPLE = "개발용 샘플 데이터 (공식 원문 아님)"


@dataclass(frozen=True)
class DetectedWarning:
    warning_type: DrivingWarningType
    source_field: str
    sentence: str
    start: int
    end: int


def is_heading(sentence: str) -> bool:
    text = sentence.rstrip()
    if text.endswith("."):
        return False
    return len(text) < _HEADING_MAX_CHARS or (len(text) < _HEADING_END_MAX_CHARS and bool(_HEADING_END.search(text)))


def has_avoid_wording(sentence: str) -> bool:
    """운전 단어 뒤에 '피하라·하지 마라·하지 않는다·금지' 같은 회피 문구가 있는지 (회피 대상이 운전일 때만)."""
    for m in _AVOID_VERB.finditer(sentence):
        before = sentence[max(0, m.start() - _AVOID_WINDOW) : m.start()]
        target = " ".join(before.split()[-2:])  # 회피 단어 바로 앞 두 낱말 (예: "저혈당을", "용량을 초과하여 복용")
        if _DRIVE.search(before) and not _OTHER_TARGET.search(target):
            return True
    return False


def classify_driving_sentence(sentence: str) -> DrivingWarningType | None:
    """운전·기계 조작이 나오는 문장의 종류. 운전 문장이 아니거나, 소제목·'영향 없음' 문장이면 None.

    회피 문구 → DW-01, 졸음 → DW-02 (어지러움과 같이 있어도 졸음), 그 밖의 운전 주의 → DW-03
    (어지러움·시각·인지 단어가 있든 없든 넓은 의미의 운전 주의, 12/17 회의)."""
    if not _DRIVE.search(sentence) or is_heading(sentence):
        return None
    # 회피 문구를 먼저 본다: "…연구되지 않았으나 어지러움을 경험하는 환자는 운전을 피해야 한다"는 회피
    if has_avoid_wording(sentence):
        return DrivingWarningType.AVOID_DRIVING
    if _NO_EFFECT.search(sentence) and not _UNTIL_SURE.search(sentence):
        # "…연구되지 않았으나, 졸음, 어지러움이 나타날 수 있으므로 … 주의해야 한다"는 뒤쪽이 주의 문장
        sentence = _caution_after_but(sentence) or ""
        if not sentence:
            return None
    if _DROWSY.search(sentence):
        return DrivingWarningType.DROWSINESS
    return DrivingWarningType.DIZZINESS_VISION


# '영향 없음' 표현 바로 뒤의 '으나·지만' ("운전이나"의 '나'는 아님)
_BUT = re.compile(r"(?:으나|지만),?\s")
_CAUTION_WORD = re.compile(r"주의|유의|조심|신중")
# "영향을 끼치지 않는다는 것이 확인될 때까지 … 주의해야 한다"는 '영향 없음'이 아니라 주의
_UNTIL_SURE = re.compile(r"(?:확인|확신|확실|분명|알\s*수\s*있)[가-힣\s]{0,12}(?:때까지|전까지)")


def _caution_after_but(sentence: str) -> str | None:
    """'영향 없음·연구 안 됨 … 으나/지만' 뒤에 주의 문장이 이어지면 그 뒤쪽, 아니면 None."""
    no_effect = _NO_EFFECT.search(sentence)
    m = _BUT.search(sentence, no_effect.end()) if no_effect else None
    if not m:
        return None
    tail = sentence[m.end() :]
    if _NO_EFFECT.search(tail) or not (_CAUTION_WORD.search(tail) or has_symptom_word(tail)):
        return None
    return tail


def is_no_effect(sentence: str) -> bool:
    """'운전 능력에 영향이 없다·연구되지 않았다' 같은 문장인지 (운전 주의 근거가 아님)."""
    return bool(_NO_EFFECT.search(sentence))


def has_symptom_word(sentence: str) -> bool:
    """운전 문장에 졸음·어지러움·시각·인지 단어가 있는지 (없으면 '증상 없이 주의만' 문장)."""
    return bool(_DROWSY.search(sentence) or _DIZZY.search(sentence) or _COGNITIVE.search(sentence))


def classify_sentence(sentence: str) -> DrivingWarningType | None:
    """근거 문장 종류. 운전 문장은 classify_driving_sentence, 그 밖의 문장은 졸음·어지러움 단어로."""
    if _DRIVE.search(sentence):
        wtype = classify_driving_sentence(sentence)
        if wtype is not None or _NO_EFFECT.search(sentence):
            return wtype
    if _DROWSY.search(sentence):
        return DrivingWarningType.DROWSINESS
    if _DIZZY.search(sentence):
        return DrivingWarningType.DIZZINESS_VISION
    return None


def _flag(flags: dict[str, bool | None] | None, name: str) -> bool | None:
    return flags.get(name) if flags else None


def classify_drug(
    sections: dict[str, str], flags: dict[str, bool | None] | None
) -> tuple[DrivingCode | None, DrivingCheckStatus]:
    """약 하나의 운전 주의 분류 (12/17 회의 기준). 적재 스크립트와 재분류 스크립트가 같이 쓴다.

    sections: {섹션: 원문} (경고·주의사항·부작용을 본다)
    flags: 전처리 08 시트 Y/N {"drive_caution", "drowsiness", "dizziness"} (True/False/None). 없으면 None

    1. 원문에서 운전·기계 조작 문장을 모은다 (소제목, '영향 없음·연구 안 됨' 문장은 뺀다)
    2. 회피 문구가 있으면 DW-01
    3. 졸음 단어가 있으면 DW-02 (어지러움과 같이 있어도 DW-02)
    4. 어지러움·시각·인지 단어가 있으면 DW-03
    5. 증상 단어 없이 주의만 있으면 플래그로: 졸음 Y → DW-02, 어지러움 Y → DW-03, 둘 다 아니면 DW-03
    6. 운전 문장이 하나도 없는데 플래그 운전주의 Y면 5와 같이 (LLM이 부작용 목록을 보고 붙인 경우)
    7. 그 밖에는 플래그로: 졸음 Y → DW-02, 어지러움 Y → DW-03, 모두 N → DW-04, 모르면 미분석
       ('영향 없음' 문장만 있는 약은 운전주의 플래그를 보지 않는다 → 졸음·어지러움 없으면 DW-04)
    """
    text_code, plain, no_effect_only = _scan_driving_sentences(sections)
    if text_code is not None:
        return text_code, DrivingCheckStatus.WARNING_FOUND
    drowsy_flag, dizzy_flag = _flag(flags, "drowsiness"), _flag(flags, "dizziness")
    if plain or (not no_effect_only and _flag(flags, "drive_caution") is True):
        return (DrivingCode.DW_02 if drowsy_flag is True else DrivingCode.DW_03), DrivingCheckStatus.WARNING_FOUND
    if drowsy_flag is True:
        return DrivingCode.DW_02, DrivingCheckStatus.WARNING_FOUND
    if dizzy_flag is True:
        return DrivingCode.DW_03, DrivingCheckStatus.WARNING_FOUND
    all_no = all(_flag(flags, name) is False for name in ("drive_caution", "drowsiness", "dizziness"))
    if no_effect_only or all_no:
        return DrivingCode.DW_04, DrivingCheckStatus.NO_WARNING_TEXT
    return None, DrivingCheckStatus.NOT_ANALYZED


_TEXT_CODE_ORDER = (
    (DrivingWarningType.AVOID_DRIVING, DrivingCode.DW_01),
    (DrivingWarningType.DROWSINESS, DrivingCode.DW_02),
    (DrivingWarningType.DIZZINESS_VISION, DrivingCode.DW_03),
)


def _scan_driving_sentences(sections: dict[str, str]) -> tuple[DrivingCode | None, bool, bool]:
    """원문의 운전 문장 → (증상·회피 단어로 정한 코드, 증상 없이 주의만 있는 문장이 있는지, '영향 없음' 문장만 있는지)."""
    found: set[DrivingWarningType] = set()
    plain = no_effect = False
    for field in _SEARCH_SECTIONS:
        for sentence, _, _ in split_sentences(sections.get(field)):
            if not _DRIVE.search(sentence) or is_heading(sentence):
                continue
            wtype = classify_driving_sentence(sentence)
            if wtype is None:
                no_effect = no_effect or bool(_NO_EFFECT.search(sentence))
            elif wtype == DrivingWarningType.DIZZINESS_VISION and not has_symptom_word(sentence):
                plain = True
            else:
                found.add(wtype)
    code = next((c for t, c in _TEXT_CODE_ORDER if t in found), None)
    return code, plain, no_effect and not found and not plain


def detect(sections: dict[str, str]) -> list[DetectedWarning]:
    """섹션별 원문에서 운전 관련 문장 찾기. 위치는 drug_texts.raw_text 기준."""
    found: list[DetectedWarning] = []
    for field in _SEARCH_SECTIONS:
        for sentence, start, end in split_sentences(sections.get(field)):
            wtype = classify_sentence(sentence)
            if wtype:
                found.append(DetectedWarning(wtype, str(field), sentence, start, end))
    return found


def overall_code(codes: list[str]) -> str:
    return min(codes, key=DW_PRIORITY.index) if codes else "DW-04"


async def ensure_warnings(drug: Drug) -> list[DrugDrivingWarning]:
    """근거 문장이 아직 없으면 원문에서 찾아 저장 (한 번만). 이미 있으면 그대로 반환."""
    rows = await DrugDrivingWarning.filter(drug=drug).order_by("id")
    if rows:
        return list(rows)
    detected = detect(await load_sections(drug.id))
    if not detected:
        return []
    async with in_transaction():
        return [
            await DrugDrivingWarning.create(
                drug=drug,
                warning_type=d.warning_type,
                source_field=d.source_field,
                source_text=d.sentence,
                start_offset=d.start,
                end_offset=d.end,
                summary=_SUMMARY[DW_CODE[d.warning_type]],
                detected_by=ExtractedBy.RULE,
                source_updated_at=drug.source_updated_at,
            )
            for d in detected
        ]


def drug_code(drug: Drug, warnings: list[DrugDrivingWarning]) -> str:
    """DB 파트 분류(dw_code_broad/strict)를 우선, 없으면 근거 문장으로 판단."""
    code: DrivingCode | None = drug.dw_code_broad if DRIVING_CODE_BASIS == "broad" else drug.dw_code_strict
    if code is not None:
        return str(code.value if isinstance(code, DrivingCode) else code)
    return overall_code([DW_CODE[w.warning_type] for w in warnings])


def relevant_warnings(code: str, warnings: list[DrugDrivingWarning]) -> list[DrugDrivingWarning]:
    """화면에 보여 줄 근거 문장: 약 분류와 같은 종류만, 운전·기계 조작 문장을 앞에.

    같은 종류가 없으면 (예: 졸음 플래그로 DW-02가 됐는데 원문 문장은 운전 주의뿐) 운전 문장을, 그것도 없으면 전부.
    DW-04는 근거 문장을 보여 주지 않는다."""
    if code == "DW-04":
        return []
    same = [w for w in warnings if DW_CODE[w.warning_type] == code]
    picked = same or [w for w in warnings if _DRIVE.search(w.source_text)] or warnings
    return sorted(picked, key=lambda w: not _DRIVE.search(w.source_text))


def source_citation(drug: Drug) -> dict[str, Any]:
    return {
        "source_name": SOURCE_NAME_SAMPLE if drug.item_seq.startswith("SAMPLE") else SOURCE_NAME_MFDS,
        "source_updated_at": drug.source_updated_at.isoformat() if drug.source_updated_at else None,
    }


async def drug_driving_summary(drug: Drug) -> dict[str, Any]:
    """약 1개의 운전 주의 결과 (API 응답용)."""
    warnings = await ensure_warnings(drug)
    code = drug_code(drug, warnings)
    warnings = relevant_warnings(code, warnings)
    type_label, display_label = DW_LABEL[code]
    return {
        "item_seq": drug.item_seq,
        "item_name": drug.item_name,
        "caution_code": code,
        "caution_type_label": type_label,
        "display_label": display_label,
        "summary_plain_korean": _SUMMARY[code],
        "matched_spans": [
            {
                "warning_id": w.id,
                "caution_code": DW_CODE[w.warning_type],
                "section_name": SECTION_LABEL.get(w.source_field, w.source_field),  # type: ignore[call-overload]
                "matched_sentence": w.source_text,
                "start_offset": w.start_offset,
                "end_offset": w.end_offset,
            }
            for w in warnings
        ],
        "source_citation": source_citation(drug),
    }
