"""의약품 원문 텍스트 공통 처리: 섹션별 원문 읽기, 이름 정규화, 문장 분리."""

import re

from app.models.drugs import DrugText, TextSection, TextSource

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


# 한 섹션에 출처가 여러 개면 앞의 출처를 쓴다. 모든 약을 같은 형식(허가정보 전처리본)으로 맞추고,
# e약은요는 허가정보 원문이 없는 약에만 쓰는 보조 자료로 둔다.
SOURCE_PRIORITY = [TextSource.MFDS_DETAIL, TextSource.E_YAK_EUN_YO]


def source_rank(source: str) -> int:
    return SOURCE_PRIORITY.index(TextSource(source)) if source in SOURCE_PRIORITY else len(SOURCE_PRIORITY)


async def load_section_rows(drug_id: int) -> dict[str, DrugText]:
    """약 하나의 원문 행을 {섹션: 행} 으로 (출처는 SOURCE_PRIORITY 순, 같은 출처면 먼저 들어온 것)."""
    rows: dict[str, DrugText] = {}
    texts = await DrugText.filter(drug_id=drug_id).order_by("id")
    for text in sorted(texts, key=lambda t: source_rank(t.source)):
        rows.setdefault(text.section, text)
    return rows


async def load_sections(drug_id: int) -> dict[str, str]:
    """약 하나의 원문을 {섹션: 원문} 으로."""
    return {section: row.raw_text for section, row in (await load_section_rows(drug_id)).items()}


# 효능 원문에서 '고혈압을 치료하는 약'만 고른다. 단어만 찾으면 '위험인자(예, 고혈압)'가 적힌 고지혈증약·아스피린·비만약과
# 폐동맥고혈압 약까지 혈압약이 되므로, 괄호를 지운 뒤 치료 대상 자리에 온 고혈압만 본다
_PAREN = re.compile(r"\([^()]*\)|\[[^\[\]]*\]")
_INDICATION_SPLIT = re.compile(r"\n|(?:^|(?<=\s))\d{1,2}[.)]\s*|[○◆◇▷▶♦◎●■□※*]")
_BP_KIND = r"(?:(?:본태성?|경증|중등도|중등증|중증|심한|신성|악성|내지|또는|및|이나|[~∼～\-])\s*)*"
_TREATS_BP = (
    # '고혈압, 협심증'처럼 항목이 고혈압으로 시작 (위험군 목록의 '고혈압 환자', '고혈압의 보조요법'은 제외)
    re.compile(
        rf"^\s*{_BP_KIND}고혈압(?!\s*환자\s*(?:$|-)|의\s*(?:보조|동반)|에\s*(?:따|수반)|[을를]?\s*(?:동반|수반))"
    ),
    # '부정맥, 본태고혈압, 편두통'처럼 나열 중간에 있는 본태고혈압
    re.compile(rf",\s*{_BP_KIND}본태성?\s*고혈압\s*(?:,|$)"),
    # '단독요법으로 혈압이 조절되지 않는 본태성 고혈압'처럼 항목이 고혈압으로 끝남
    re.compile(
        r"(?:조절되지\s*(?:않는|않은)|충분치\s*않은|잘\s*되지\s*않는|의한|배뇨장애,)\s*(?:환자의\s*)?"
        r"(?:본태성?\s*)?고혈압(?:의\s*치료)?\s*\.?\s*$"
    ),
)


def treats_hypertension(efficacy: str | None) -> bool:
    """효능·효과 원문을 보고 혈압약인지 판단한다 (약효 분류 class_name은 원천 데이터에 없어 비어 있다)."""
    text = efficacy or ""
    while (stripped := _PAREN.sub(" ", text)) != text:
        text = stripped
    return any(rx.search(item) for item in _INDICATION_SPLIT.split(text) for rx in _TREATS_BP)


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
