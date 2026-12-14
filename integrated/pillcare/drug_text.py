"""의약품 원문 텍스트 공통 처리: 섹션 구분, 이름 정규화, 문장 분리."""

import re

SECTION_WARNING = "경고"
SECTION_CAUTION = "주의사항"
SECTION_INTERACTION = "상호작용"
SECTION_SIDE_EFFECT = "부작용"
SECTION_STORAGE = "보관법"
SECTIONS = (SECTION_WARNING, SECTION_CAUTION, SECTION_INTERACTION, SECTION_SIDE_EFFECT, SECTION_STORAGE)

_SECTION_HEADER = re.compile(r"^\[(" + "|".join(SECTIONS) + r")\]\s*$", re.MULTILINE)


def build_precautions(sections: dict[str, str | None]) -> str | None:
    """섹션별 원문을 drugs.precautions 한 컬럼에 [섹션명] 머리말로 합친다."""
    parts = [f"[{name}]\n{text.strip()}" for name in SECTIONS if (text := sections.get(name)) and text.strip()]
    return "\n\n".join(parts) or None


def split_sections(precautions: str | None) -> dict[str, str]:
    if not precautions:
        return {}
    matches = list(_SECTION_HEADER.finditer(precautions))
    if not matches:
        return {SECTION_CAUTION: precautions.strip()}
    result: dict[str, str] = {}
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(precautions)
        result[m.group(1)] = precautions[m.end() : end].strip()
    return result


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
