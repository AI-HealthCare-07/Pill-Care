"""OCR·사용자 입력 약 이름 → drugs 후보 매칭 (SAF-004: 애매하면 사용자 확인 필요)."""

from dataclasses import dataclass
from difflib import SequenceMatcher

from tortoise.expressions import Q

from app.models.drugs import Drug, DrugAlias
from app.models.medications import MatchStatus
from app.services.drug_text import normalize_name, strip_strength

AUTO_MATCH_SCORE = 0.9
CANDIDATE_SCORE = 0.6
MAX_CANDIDATES = 3


@dataclass
class MatchResult:
    status: MatchStatus
    score: float | None
    drug: Drug | None
    candidates: list[dict[str, object]]


def _similarity(a: str, b: str) -> float:
    full = SequenceMatcher(None, normalize_name(a), normalize_name(b)).ratio()
    base = SequenceMatcher(None, strip_strength(a), strip_strength(b)).ratio()
    # 함량까지 같으면 full이 높고, 함량 표기만 다르면 base가 높음. 함량 불일치는 감점
    return max(full, base * 0.95)


async def find_candidates(raw_name: str, limit: int = 200) -> list[Drug]:
    key = strip_strength(raw_name)
    if not key:
        return []
    prefix = key[:2]
    alias_ids = await DrugAlias.filter(alias_normalized__contains=key[:3]).values_list("drug_id", flat=True)
    query = Drug.filter(Q(product_name__contains=prefix) | Q(id__in=list(alias_ids)))
    return await query.limit(limit)


async def match_drug_name(raw_name: str) -> MatchResult:
    drugs = await find_candidates(raw_name)
    scored = sorted(((round(_similarity(raw_name, d.product_name), 3), d) for d in drugs), key=lambda x: -x[0])
    candidates = [
        {
            "drug_id": d.id,
            "item_seq": d.item_seq,
            "item_name": d.product_name,
            "entp_name": d.company,
            "similarity_score": score,
        }
        for score, d in scored[:MAX_CANDIDATES]
        if score >= CANDIDATE_SCORE
    ]
    if not candidates:
        return MatchResult(MatchStatus.UNMATCHED, scored[0][0] if scored else None, None, [])
    best_score, best = scored[0]
    second = scored[1][0] if len(scored) > 1 else 0
    # 1위가 충분히 높고 2위와 차이가 있어야 자동 연결. 그 외는 사용자 확인
    if best_score >= AUTO_MATCH_SCORE and best_score - second >= 0.05:
        return MatchResult(MatchStatus.AUTO_MATCHED, best_score, best, candidates)
    return MatchResult(MatchStatus.NEEDS_CONFIRM, best_score, best, candidates)
