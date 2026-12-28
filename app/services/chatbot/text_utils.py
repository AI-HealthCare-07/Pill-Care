"""의약품 원문 처리 유틸: 이름 정규화, 조각 나누기, 조각 태그."""

import re
import unicodedata

TAG_PATTERNS: dict[str, re.Pattern[str]] = {
    "driving": re.compile(r"운전|기계조작|기계류"),
    # 성분 이름('티아졸리딘디온', '리네졸리드')의 졸리, 약 종류('진정제')와 처치('디아제팜으로 진정시킨다')의 진정은 졸음이 아니다
    "drowsy": re.compile(
        r"졸음|졸림|(?<![가-힣])졸[리린립]|진정(?!제|약|수면제|시[키킨킬켜]|\s*목적|될\s*때까지|을\s*위)"
    ),
    "dizzy": re.compile(r"어지[러럼]|현기증|시야|흐려"),
    # '정맥주사', '국소주사'의 맥주, 소주는 술이 아니다
    "alcohol": re.compile(r"음주|알코올|과음|(?<!정)맥주|(?<!국)소주|와인|(?<![가-힣])술(?![폰파피])"),
    "food": re.compile(r"자몽|우유|커피|카페인|음식|식품|주스|쥬스|녹차"),
    "missed": re.compile(r"잊[은었]|놓[친쳤]|빠뜨|복용하지\s*못"),
    "interaction": re.compile(r"병용|함께\s*복용|다른\s*약"),
    "pregnancy": re.compile(r"임부|임신|임산부|수유|모유"),
    # 성분 이름 '트레티노인'의 노인은 고령자가 아니다
    "elderly": re.compile(r"고령|(?<!티)노인(?!성)|노약자|(?:6[05]|7\d)세\s*이상"),
    # '어린이의 손이 닿지 않는 곳에 보관', '어린이 안전용기'는 보관 방법이라 소아 복용 이야기가 아니다
    "child": re.compile(
        r"(?:소아|어린이|영아|(?<!수)유아|젖먹이|청소년)(?!(?:들)?의?\s*손[이에길]|\s*(?:안전|보호)\s*(?:용기|포장))"
        r"|(?<!\d)(?:\d|1[0-8])\s*세\s*(?:미만|이하)"
    ),
    "dose": re.compile(r"\d+\s*(mg|mL|정|캡슐|회|방울)"),
}

_PAREN = re.compile(r"\([^()]*\)")
# 경계: 줄바꿈, "숫자)" 항목 앞, "다." / "요." / "오."(…하십시오.) 뒤
_SPLIT = re.compile(r"\n+|(?<=[다요오]\.)\s+|\s+(?=\d+\)\s)")
# 마침표 뒤에 띄어쓰기가 없는 원문("…나타날 수 있다.드물게 실신을…")의 문장 경계 ("가.나.다.라" 같은 항목 이름은 빼고)
_GLUED = re.compile(r"(?<=[가-힣][다요오]\.)(?=[가-힣]|\d+\)\s)")


def normalize_db_name(name: str) -> str:
    """drugs.item_name_normalized와 같은 규칙 (scripts/load_e_yak.py): NFKC, 공백 제거, 소문자. 괄호는 남긴다."""
    return "".join(unicodedata.normalize("NFKC", name).split()).lower()


def normalize_name(name: str) -> str:
    """괄호(성분명·수출명)까지 뺀 짧은 이름. 사용자가 부르는 이름과 비교할 때 쓴다."""
    prev = None
    s = unicodedata.normalize("NFKC", name)
    while prev != s:  # 중첩 괄호는 안쪽부터 반복 제거
        prev = s
        s = _PAREN.sub("", s)
    return re.sub(r"\s+", "", s).lower()


def _force_split(sentence: str, max_len: int) -> list[str]:
    parts: list[str] = []
    rest = sentence
    while len(rest) > max_len:
        cut = rest.rfind(" ", 0, max_len + 1)
        if cut <= 0:
            cut = max_len
        parts.append(rest[:cut].strip())
        rest = rest[cut:].strip()
    if rest:
        parts.append(rest)
    return parts


def space_glued(text: str) -> str:
    """붙어 있는 문장 사이에 띄어쓰기를 넣는다 ("…있다.드물게…" → "…있다. 드물게…"). 글자는 바꾸지 않는다.
    고른 근거를 보여 줄 때만 쓴다: 나누는 경계(_SPLIT)를 바꾸면 고르는 근거가 달라져 중요한 문장이 빠질 수 있다."""
    return _GLUED.sub(" ", text)


def split_sentences(text: str) -> list[str]:
    """조각을 문장 단위로 나눈다 (split_chunks 와 같은 경계)."""
    return [s.strip() for s in _SPLIT.split(text or "") if s.strip()]


def split_chunks(text: str, max_len: int = 500) -> list[str]:
    if not text or not text.strip():
        return []
    sentences: list[str] = []
    for s in _SPLIT.split(text):
        s = s.strip()
        if s:
            sentences.extend(_force_split(s, max_len) if len(s) > max_len else [s])
    chunks: list[str] = []
    cur = ""
    for s in sentences:
        joined = f"{cur} {s}" if cur else s
        if len(joined) <= max_len:
            cur = joined
        else:
            chunks.append(cur)
            cur = s
    if cur:
        chunks.append(cur)
    return chunks


def josa(word: str, with_final: str, without_final: str) -> str:
    """앞말 받침에 맞는 조사 ('스틸녹스' + 과/와 → '와'). 끝 글자가 한글이 아니면 '과(와)'처럼 둘 다 쓴다.
    따옴표나 닫는 괄호는 건너뛰고 본다 ('스틸녹스'를 따옴표로 감싸도 끝 글자는 '스')."""
    last = word.rstrip("'\"’” )]")[-1:]
    if "가" <= last <= "힣":
        return with_final if (ord(last) - ord("가")) % 28 else without_final
    return f"{with_final}({without_final})"


def chunk_tags(text: str) -> list[str]:
    if not text:
        return []
    return [tag for tag, rx in TAG_PATTERNS.items() if rx.search(text)]


_TABLE_RULE = re.compile(r"[\s|:\-]*\|[\s|:\-]*")  # 마크다운 표의 구분 줄 ("|---|---|")
_LINE_MARK = re.compile(r"^\s*(?:#{1,6}|[-*•])\s+")
_EMPHASIS = re.compile(r"\*\*|__|`")


def plain_text(text: str) -> str:
    """화면에 보일 글에서 마크다운·표 기호를 없앤다. 표의 칸 구분(|)은 '·'로 바꾼다. 글자와 숫자는 바꾸지 않는다."""
    lines = []
    for line in (text or "").split("\n"):
        if _TABLE_RULE.fullmatch(line):
            continue
        line = _EMPHASIS.sub("", _LINE_MARK.sub("", line))
        if "|" in line:
            line = " · ".join(cell for c in line.split("|") if (cell := c.strip()))
        if line.strip():
            lines.append(line.strip())
    return "\n".join(lines)


def _sentence_key(text: str) -> str:
    """근거 번호·띄어쓰기·마침표만 다른 문장은 같은 문장으로 본다."""
    # 소수점은 남긴다: '1.5 mg'과 '15 mg'은 다른 말이다
    return re.sub(r"\[\d+\]|[\s·…]", "", text).rstrip(".!?")


# 근거 번호로 끝나는 문장("… [1].")도 나눈다. split_sentences는 '다.' 뒤에서만 나눈다
_SENTENCE_GAP = re.compile(r"(?<=[.?!])\s+(?!\[)")


def without_repeats(summary: str, points: list[str]) -> tuple[str, list[str]]:
    """결론 안에서 되풀이되는 문장, 결론이나 앞 항목과 같은 행동 안내를 뺀다."""
    seen: set[str] = set()
    lines = []
    for line in summary.split("\n"):
        kept = []
        for sentence in _SENTENCE_GAP.split(line.strip()):
            if (key := _sentence_key(sentence)) not in seen:
                seen.add(key)
                kept.append(sentence)
        if kept:
            lines.append(" ".join(kept))
    out = []
    for point in points:
        if (key := _sentence_key(point)) not in seen:
            seen.add(key)
            out.append(point)
    return "\n".join(lines), out
