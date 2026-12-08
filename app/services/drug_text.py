"""의약품 원문 텍스트 공통 처리: 섹션별 원문 읽기, 이름 정규화, 문장 분리."""

import re

from app.models.drugs import DrugText, TextSection

# 원문은 의약품 DB 파트의 drug_texts 테이블(섹션별 한 행)에 있다. 섹션 값은 TextSection을 그대로 쓴다.
SECTION_EFFICACY = TextSection.EFFICACY
SECTION_DOSAGE = TextSection.DOSAGE
SECTION_WARNING = TextSection.WARNING
SECTION_CAUTION = TextSection.CAUTION
SECTION_INTERACTION = TextSection.INTERACTION
SECTION_SIDE_EFFECT = TextSection.SIDE_EFFECT
SECTION_LABEL = {
    TextSection.EFFICACY: "효능",
    TextSection.DOSAGE: "용법·용량",
    TextSection.WARNING: "경고",
    TextSection.CAUTION: "주의사항",
    TextSection.INTERACTION: "상호작용",
    TextSection.SIDE_EFFECT: "부작용",
}


async def load_sections(drug_id: int) -> dict[str, str]:
    """약 하나의 원문을 {섹션: 원문} 으로 (출처가 여러 개면 먼저 들어온 것)."""
    result: dict[str, str] = {}
    for text in await DrugText.filter(drug_id=drug_id).order_by("id"):
        result.setdefault(text.section, text.raw_text)
    return result


async def load_section_rows(drug_id: int) -> dict[str, DrugText]:
    rows: dict[str, DrugText] = {}
    for text in await DrugText.filter(drug_id=drug_id).order_by("id"):
        rows.setdefault(text.section, text)
    return rows


_UNIT_MAP = [
    (re.compile(r"밀리그(?:램|람)"), "mg"),
    (re.compile(r"마이크로그(?:램|람)"), "mcg"),
    (re.compile(r"그(?:램|람)"), "g"),
    (re.compile(r"밀리리터"), "ml"),
]


def normalize_name(name: str) -> str:
    """약 이름 비교용 정규화: 단위 통일, 공백·기호 제거, OCR이 숫자 사이 O를 0으로 읽은 경우 보정."""
    s = name.lower()
    for pattern, repl in _UNIT_MAP:
        s = pattern.sub(repl, s)
    # 5OOmg, 1O0 처럼 숫자와 붙은 o → 0
    s = re.sub(r"(?<=\d)o|o(?=\d)", "0", s)
    s = re.sub(r"(?<=\d)o", "0", s)
    s = re.sub(r"[\s\-_·,()\[\]/]", "", s)
    return s


def strip_strength(name: str) -> str:
    """함량 표기 제거 (아모디핀정5mg → 아모디핀정)."""
    return re.sub(r"\d+(?:\.\d+)?(mg|mcg|g|ml|%)?$", "", normalize_name(name))


def split_sentences(text: str | None) -> list[tuple[str, int, int]]:
    """문장 단위로 나누고 원문 내 시작·끝 위치를 함께 반환."""
    if not text:
        return []
    result = []
    for m in re.finditer(r"[^.\n!?]+[.!?]?", text):
        sentence = m.group(0).strip()
        if len(sentence) >= 2:
            start = m.start() + (len(m.group(0)) - len(m.group(0).lstrip()))
            result.append((sentence, start, start + len(sentence)))
    return result
