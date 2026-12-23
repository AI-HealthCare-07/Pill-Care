"""약 이름 → item_seq 후보 찾기 (정확 일치 → 앞부분 → 포함 → 오타 유사도)."""

import difflib
import re
from typing import Any

from app.models.drugs import Drug
from app.services.chatbot.text_utils import normalize_name
from app.services.chatbot.types import DrugCandidate
from app.services.chatbot.understand import GENERIC_WORDS
from app.services.chatbot.validate import NOT_ANALYZED

_FIELDS = ("item_seq", "item_name", "item_name_normalized", "dw_code_broad")
Row = dict[str, Any]


def _short(row: Row) -> str:
    return normalize_name(row["item_name"])


def _candidate(row: Row) -> DrugCandidate:
    code = row["dw_code_broad"]
    return DrugCandidate(
        item_seq=row["item_seq"],
        item_name=row["item_name"],
        driving_class=getattr(code, "value", code) or NOT_ANALYZED,
    )


def _to_candidates(rows: list[Row], limit: int) -> list[DrugCandidate]:
    rows = sorted(rows, key=lambda r: (len(_short(r)), _short(r)))[:limit]
    return [_candidate(r) for r in rows]


async def find_candidates(mention: str, limit: int = 5) -> list[DrugCandidate]:
    """drugs.item_name_normalized(괄호 포함)로 찾되, 비교는 괄호를 뺀 짧은 이름으로 한다."""
    norm = normalize_name(mention)
    if not norm:
        return []
    prefixed = await Drug.filter(item_name_normalized__startswith=norm).limit(200).values(*_FIELDS)
    exact = [r for r in prefixed if _short(r) == norm]
    if exact or prefixed:
        return _to_candidates(exact or prefixed, limit)
    contains = await Drug.filter(item_name_normalized__contains=norm).limit(200).values(*_FIELDS)
    if contains:
        return _to_candidates(contains, limit)

    pool = await Drug.filter(item_name_normalized__startswith=norm[:2]).limit(5000).values(*_FIELDS)
    by_short: dict[str, list[Row]] = {}
    for r in pool:
        by_short.setdefault(_short(r), []).append(r)
    close = difflib.get_close_matches(norm, list(by_short), n=limit, cutoff=0.6)
    ranked = [r for name in close for r in by_short[name]]  # 유사도 순서를 지킨다
    return [_candidate(r) for r in ranked[:limit]]


_TOKEN_RE = re.compile(r"[가-힣A-Za-z0-9]+")
_PARTICLE_RE = re.compile(
    r"(?:은요|는요|이요|도요|이랑|하고|이나|에서|으로|랑|은|는|이|가|을|를|도|만|에|과|와|의|요)$"
)
MAX_TOKENS = 12


async def guess_mentions(question: str, skip: list[str] | None = None) -> list[str]:
    """질문 속 단어 중 약 이름 사전(drugs.item_name_normalized)에 있는 것을 찾는다.

    3글자 이상은 이름 앞부분 일치, 2글자는 이름 전체 일치일 때만 인정한다
    ('하루', '아이'처럼 흔한 2글자 단어가 약 이름 앞부분과 겹치기 때문).
    """
    skip_set = {normalize_name(s) for s in skip or []} | GENERIC_WORDS
    found: list[str] = []
    for raw in _TOKEN_RE.findall(question)[:MAX_TOKENS]:
        token = _PARTICLE_RE.sub("", raw) if len(raw) > 3 else raw
        norm = normalize_name(token)
        if len(norm) < 2 or norm in skip_set or norm in found or re.match(r"\d", norm):
            continue
        if len(norm) >= 3:
            hit = await Drug.filter(item_name_normalized__startswith=norm).exists()
        else:  # 2글자는 이름 전체(괄호 앞까지) 일치만
            rows = await Drug.filter(item_name_normalized__startswith=norm).limit(50).values("item_name")
            hit = any(normalize_name(r["item_name"]) == norm for r in rows)
        if hit:
            found.append(norm)
    return found
