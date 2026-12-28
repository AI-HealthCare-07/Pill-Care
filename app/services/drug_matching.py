"""OCR·사용자 입력 약 이름 → drugs 후보 매칭.

엉뚱한 약에 연결되는 것이 못 찾는 것보다 위험하므로(멘토 피드백, SAF-004) 조건을 단계별로 넓혀 가며,
자동 연결(AUTO_MATCHED)은 '이름과 함량까지 정확히 같은 경우'에만 한다.

1단계 정확 일치: 정규화한 이름(함량 포함)이 제품명·별칭과 같고 후보가 하나 → 자동 연결
2단계 이름 일치·함량 불일치/누락: 이름은 같지만 함량이 다르거나 OCR에 함량이 없음 → 후보만 (확인 필요)
3단계 성분명 단독: '아세트아미노펜'처럼 성분명만 있으면 특정 제품으로 자동 연결하지 않음 → 후보만
4단계 앞글자 일치: 제품명이 OCR 이름으로 시작 → 후보만
5단계 유사도: 0.7 이상이면 후보로 확인 요청, 0.7 미만이면 '못 찾음'으로 두고 참고 후보 3개를 함께 반환
   (OCR이 첫 글자를 잘못 읽어도 후보에 들도록 이름 가운데 글자로도 찾는다)
"""

import re
from dataclasses import dataclass
from difflib import SequenceMatcher

from tortoise.expressions import Q

from app.models.drugs import AliasType, Drug, DrugAlias
from app.models.medications import MatchStatus
from app.services.drug_text import _UNIT_MAP, normalize_name, strip_strength

CANDIDATE_SCORE = 0.7  # 이 이상이면 '확인 필요' 후보, 미만이면 '못 찾음'
REFERENCE_SCORE = 0.4  # '못 찾음'일 때도 참고로 보여줄 최소 유사도
MAX_CANDIDATES = 3

_STRENGTH = re.compile(r"(\d+(?:\.\d+)?)(mg|mcg|g|ml|%)")
_FORM_WORD = re.compile(r"(정|캡슐|시럽|액|산|과립|연고|크림|주|패치|겔|환)")
_TAIL_PAREN = re.compile(r"\s*\([^()]*\)\s*$")
MIDDLE_LIMIT = 50  # 첫 글자 오인식 대비 후보 (가운데 글자로 찾기)


@dataclass
class MatchResult:
    status: MatchStatus
    score: float | None
    drug: Drug | None
    candidates: list[dict[str, object]]
    reason: str = ""


def strength_of(name: str) -> str | None:
    """매칭 비교용 함량. 정규화하면서 '/'와 괄호가 빠져 10/20mg은 '1020mg'이 되므로 화면에는 display_strength를 쓴다."""
    found = _STRENGTH.findall(normalize_name(name))
    return "".join(n + u for n, u in found) if found else None


_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
# 10/20mg 같은 복합제 표기, 뒤에 붙는 /mL·/g·/h(용액 농도, 패치)까지 한 덩어리로 읽는다
_DISPLAY_STRENGTH = re.compile(
    rf"((?:{_NUM})(?:\s*/\s*(?:{_NUM}))*)\s*(mcg|μg|mg|g|ml|iu|%)(\s*/\s*(?:\d+(?:\.\d+)?\s*)?(?:ml|g|h)(?![a-z]))?",
    re.IGNORECASE,
)
_PAREN = re.compile(r"\([^()]*\)|\[[^\[\]]*\]")
_UNIT_LABEL = {"ml": "mL", "iu": "IU", "μg": "mcg"}


def display_strength(name: str) -> str | None:
    """화면에 보여 줄 함량: 아모디핀정5mg → 5mg, 메트마릴정2/500밀리그램 → 2/500mg.

    괄호 밖(제품명 본문)을 먼저 보고, 없을 때만 괄호 안(수출명 등)을 본다. 같은 표기가 반복되면 하나만 남긴다.
    """
    s = name.lower()
    for pattern, repl in _UNIT_MAP:
        s = pattern.sub(repl, s)
    outside = s
    while _PAREN.search(outside):
        outside = _PAREN.sub(" ", outside)
    for text in (outside, s):
        found = []
        for num, unit, per in _DISPLAY_STRENGTH.findall(text):
            value = re.sub(r"\s+", "", num) + _UNIT_LABEL.get(unit, unit)
            if per:
                per = re.sub(r"\s+", "", per)
                value += per[:-2] + "mL" if per.endswith("ml") else per
            found.append(value)
        if found:
            return "/".join(dict.fromkeys(found))
    return None


def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, normalize_name(a), normalize_name(b)).ratio()


def _name_similarity(raw_name: str, item_name: str) -> float:
    """제품명 끝 괄호(성분명 등)를 뺀 이름과도 비교해 높은 쪽을 쓴다.

    예: '씨프로바이정250밀리그램(시프로플록사신염산염수화물)'은 괄호까지 넣으면 OCR 이름보다 훨씬 길어 유사도가 낮게 나온다.
    """
    full = similarity(raw_name, item_name)
    short = _TAIL_PAREN.sub("", item_name)
    return max(full, similarity(raw_name, short)) if short != item_name else full


def _candidate(drug: Drug, score: float) -> dict[str, object]:
    return {
        "drug_id": drug.id,
        "item_seq": drug.item_seq,
        "item_name": drug.item_name,
        "entp_name": drug.entp_name,
        "similarity_score": round(score, 3),
    }


def _ranked(raw_name: str, drugs: list[Drug], min_score: float) -> list[dict[str, object]]:
    scored = sorted(((_name_similarity(raw_name, d.item_name), d) for d in drugs), key=lambda x: (-x[0], x[1].id))
    return [_candidate(d, s) for s, d in scored if s >= min_score][:MAX_CANDIDATES]


async def find_candidates(raw_name: str, limit: int = 200) -> list[Drug]:
    key = strip_strength(raw_name)
    if not key:
        return []
    alias_ids = await DrugAlias.filter(alias_normalized__contains=key[:3]).values_list("drug_id", flat=True)
    query = Drug.filter(
        Q(item_name__contains=key[:2]) | Q(ingredient_name__contains=key[:3]) | Q(id__in=list(alias_ids))
    )
    drugs = await query.limit(limit)
    # OCR이 첫 글자를 잘못 읽은 경우(예: 씨프로바이정 → 세프로바이정) 앞 두 글자로는 정답이 빠지므로
    # 2~4번째 글자로 따로 찾아 합친다. 앞글자 후보가 많아 limit에 걸려도 빠지지 않게 별도 조회
    if len(key) >= 4:
        seen = {d.id for d in drugs}
        middle = await Drug.filter(item_name__contains=key[1:4]).limit(MIDDLE_LIMIT)
        drugs += [d for d in middle if d.id not in seen]
    return drugs


async def match_drug_name(raw_name: str) -> MatchResult:
    normalized = normalize_name(raw_name)
    drugs = await find_candidates(raw_name)
    if not strip_strength(raw_name) or not drugs:
        return MatchResult(MatchStatus.UNMATCHED, None, None, [], "후보 없음")

    # 사용자가 고쳐 생긴 별칭(USER_CORRECTED)은 모든 사용자가 함께 쓰므로, 한 사람의 잘못 고른 약이
    # 다른 사람의 처방에 연결되지 않게 자동 연결에 쓰지 않고 이름 매칭 결과 뒤에 후보로만 붙인다
    aliases = await DrugAlias.filter(alias_normalized=normalized, drug_id__in=[d.id for d in drugs])
    alias_hits = {a.drug_id for a in aliases if a.alias_type != AliasType.USER_CORRECTED}  # type: ignore[attr-defined]
    learned = {a.drug_id for a in aliases} - alias_hits  # type: ignore[attr-defined]
    result = _match_by_name(raw_name, drugs, alias_hits)
    if result.status == MatchStatus.AUTO_MATCHED:
        return result
    return _with_learned(result, raw_name, [d for d in drugs if d.id in learned])


def _with_learned(result: MatchResult, raw_name: str, learned: list[Drug]) -> MatchResult:
    """수정 이력 약을 후보에 넣고 출처(source)를 표시한다. 화면은 이 표시를 보고 확인을 부탁한다."""
    learned = [d for d in learned if strength_of(raw_name) == strength_of(d.item_name)]
    if not learned:
        return result
    ids = {d.id for d in learned}
    mark = {"source": "user_correction"}
    listed = [{**c, **mark} if c["drug_id"] in ids else c for c in result.candidates]
    known = {c["drug_id"] for c in listed}
    extra = [{**_candidate(d, _name_similarity(raw_name, d.item_name)), **mark} for d in learned if d.id not in known]
    if extra:
        listed = listed[: MAX_CANDIDATES - 1]  # 수정 이력 후보가 들어갈 자리를 하나 남긴다
    candidates = [*listed, *extra][:MAX_CANDIDATES]
    return MatchResult(MatchStatus.NEEDS_CONFIRM, result.score, None, candidates, result.reason or "사용자 수정 이력")


def _match_by_name(raw_name: str, drugs: list[Drug], alias_hits: set[int]) -> MatchResult:
    normalized = normalize_name(raw_name)
    base = strip_strength(raw_name)
    raw_strength = strength_of(raw_name)

    # 1단계: 이름+함량 정확 일치 (제품명 또는 별칭)
    # 별칭이 일치해도 함량이 제품과 다르면(예: 별칭 '아모디핀' → 5mg 제품) 자동 연결하지 않음
    exact = [
        d
        for d in drugs
        if normalize_name(d.item_name) == normalized
        or (d.id in alias_hits and raw_strength == strength_of(d.item_name))
    ]
    if len(exact) == 1:
        return MatchResult(MatchStatus.AUTO_MATCHED, 1.0, exact[0], [_candidate(exact[0], 1.0)], "정확 일치")
    if len(exact) > 1:
        return MatchResult(
            MatchStatus.NEEDS_CONFIRM,
            1.0,
            None,
            [_candidate(d, 1.0) for d in exact][:MAX_CANDIDATES],
            "동일 이름 여러 개",
        )

    # 2단계: 이름은 같고 함량이 다르거나 OCR에 함량이 없음 → 자동 연결 금지
    same_base = [d for d in drugs if strip_strength(d.item_name) == base]
    if same_base:
        reason = "함량 불일치" if raw_strength else "함량 미확인"
        return MatchResult(MatchStatus.NEEDS_CONFIRM, None, None, _ranked(raw_name, same_base, 0), reason)

    # 3단계: 성분명만 인식된 경우 (제형 단어 없음 + 성분명과 일치) → 특정 제품으로 연결하지 않음
    if not _FORM_WORD.search(base):
        by_ingredient = [d for d in drugs if d.ingredient_name and normalize_name(d.ingredient_name).startswith(base)]
        if by_ingredient:
            cands = [_candidate(d, 0) for d in by_ingredient[:MAX_CANDIDATES]]
            return MatchResult(MatchStatus.NEEDS_CONFIRM, None, None, cands, "성분명만 인식")

    # 4단계: 앞글자 일치 (이름 앞부분만 인식)
    prefix = [d for d in drugs if len(base) >= 2 and strip_strength(d.item_name).startswith(base)]
    if prefix:
        return MatchResult(MatchStatus.NEEDS_CONFIRM, None, None, _ranked(raw_name, prefix, 0), "앞글자 일치")

    # 5단계: 유사도 (오탈자 보완). 자동 연결은 하지 않음
    ranked = _ranked(raw_name, drugs, REFERENCE_SCORE)
    if ranked and float(str(ranked[0]["similarity_score"])) >= CANDIDATE_SCORE:
        return MatchResult(
            MatchStatus.NEEDS_CONFIRM, float(str(ranked[0]["similarity_score"])), None, ranked, "유사도 후보"
        )
    best = float(str(ranked[0]["similarity_score"])) if ranked else None
    return MatchResult(MatchStatus.UNMATCHED, best, None, ranked, "유사도 0.7 미만")
