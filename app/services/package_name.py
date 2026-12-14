"""의약품 포장(상자 앞·뒷면) 사진에서 제품명 찾기.

OCR v9.7의 포장 처리는 '크게 인쇄된 낱말 하나'를 제품명 후보로 고른다. 그래서
- 글자 2개짜리 이름(코푸)은 빠지고, 아이콘 안의 '시럽'과 합쳐지지 않으며
- 크게 인쇄된 회사명(유한양행)이 제품명으로 잡히는 문제가 있다.

여기서는 OCR 파트 코드(v9.7의 필드·줄 복원)는 그대로 쓰고, 그 위에서
1) 옆에 붙은 글자 조각을 합쳐 이름 후보를 만들고 (코푸 + 시럽 → 코푸시럽, 피나윈 + 정 1mg)
2) 회사명·분류 문구(전문의약품, 진해·거담제 등)를 빼고
3) 글자 크기와 의약품 DB 이름 일치도로 점수를 매겨 고른다.
'제품명: ○○' 처럼 표시된 줄(뒷면)은 우선한다.
"""

import re
from dataclasses import dataclass
from typing import Any

from app.models.drugs import Drug
from app.services import ocr_v97
from app.services.drug_matching import match_drug_name
from app.services.drug_text import normalize_name

MAX_SPAN = 3  # 이어 붙일 최대 조각 수
MAX_DB_CHECKS = 12  # DB로 확인할 후보 수 (큰 글자 순)
MIN_SCORE = 0.35

# 제품명이 아닌 포장 문구
_GENERIC = re.compile(
    r"^(전문의약품|일반의약품|의약외품|안전상비의약품|kgmp|gmp|적격업체|sugarfree|무설탕|간편한|스틱포장|"
    r"[가-힣·ㆍ.\s]*(치료제|개선제|거담제|진해제|해열진통제|소염진통제|소화제|영양제|보충제|정장제|"
    r"점안제|점비제|외용제|파스)|tabs?|tablets?|capsules?)$",
    re.I,
)
_COMPANY = re.compile(
    r"(제약|약품|양행|파마|팜|바이오|헬스케어|㈜|\(주\)|주식회사|pharm|pharma|co\.?,?\s*ltd|inc\.?)$", re.I
)
_LABEL = re.compile(r"^(제품명|품목명|품명|의약품명|상품명)\s*[:：]?\s*(.+)$")
_HANGUL = re.compile(r"[가-힣]")
_NUMERIC_ONLY = re.compile(r"^[\d.,\s×xX%㎎㎖mgMLlLg포정회tabs]+$", re.I)


@dataclass
class PackageName:
    text: str
    score: float
    prominence: float
    db_score: float
    labeled: bool


def _fields(payload: dict[str, Any]) -> list[dict[str, Any]]:
    module = ocr_v97.load_v97()
    return module.extract_fields(payload) if module else []


def _spans(fields: list[dict[str, Any]]) -> list[tuple[str, float]]:
    """옆(오른쪽)에 붙은 조각을 최대 3개까지 이어 붙인 후보 (글자, 가장 큰 글자 높이)."""
    out: list[tuple[str, float]] = []
    by_page: dict[int, list[dict[str, Any]]] = {}
    for f in fields:
        by_page.setdefault(f["page"], []).append(f)
    for fs in by_page.values():
        for a in fs:
            chain = [a]
            out.append((a["text"], a["bbox"]["h"]))
            while len(chain) < MAX_SPAN:
                last = chain[-1]
                nxt = _right_neighbor(last, chain[0], fs, chain)
                if nxt is None:
                    break
                chain.append(nxt)
                out.append(("".join(c["text"] for c in chain), max(c["bbox"]["h"] for c in chain)))
            # 두 줄로 인쇄된 제품명 (나자케어 / 나잘스프레이액): 바로 아래, 왼쪽이 겹치고, 글자가 같거나 작은 줄
            if (below := _below(a, fs)) is not None:
                out.append((a["text"] + below["text"], a["bbox"]["h"]))
    return out


def _below(a: dict[str, Any], fs: list[dict[str, Any]]) -> dict[str, Any] | None:
    ab = a["bbox"]
    best, best_gap = None, float("inf")
    for f in fs:
        b = f["bbox"]
        gap = b["y"] - (ab["y"] + ab["h"])
        x_overlap = min(ab["x"] + ab["w"], b["x"] + b["w"]) - max(ab["x"], b["x"])
        if f is a or gap < -ab["h"] * 0.1 or gap > ab["h"] * 0.5 or x_overlap < min(ab["w"], b["w"]) * 0.5:
            continue
        if not (ab["h"] * 0.4 <= b["h"] <= ab["h"]):
            continue
        if gap < best_gap:
            best, best_gap = f, gap
    return best


def _right_neighbor(
    last: dict[str, Any], first: dict[str, Any], fs: list[dict[str, Any]], used: list[dict[str, Any]]
) -> dict[str, Any] | None:
    lb, top = last["bbox"], first["bbox"]
    span_top = min(c["bbox"]["y"] for c in used)
    span_bottom = max(c["bbox"]["y"] + c["bbox"]["h"] for c in used)
    big = max(c["bbox"]["h"] for c in used)
    best, best_gap = None, float("inf")
    for f in fs:
        if any(f is c for c in used):
            continue
        b = f["bbox"]
        gap = b["x"] - (lb["x"] + lb["w"])
        if gap < -b["w"] * 0.3 or gap > big * 0.9:
            continue
        # 세로로 겹쳐야 같은 이름 (작은 글자가 큰 글자 높이 안쪽에 있어도 됨: 코푸 + 아이콘 안 '시럽')
        overlap = min(span_bottom, b["y"] + b["h"]) - max(span_top, b["y"])
        if overlap < min(b["h"], top["h"]) * 0.4:
            continue
        if gap < best_gap:
            best, best_gap = f, gap
    return best


def _label_names(fields: list[dict[str, Any]]) -> list[str]:
    module = ocr_v97.load_v97()
    lines = module.reconstruct_lines(fields) if module else []
    names = []
    for line in lines:
        if m := _LABEL.match(line["text"].strip()):
            names.append(m.group(2).strip())
    return names


def _clean(text: str) -> str:
    text = re.sub(r"[®™©]", "", text)
    text = re.sub(r"(?<=[가-힣])R$", "", text)  # 등록상표 ®를 OCR이 R로 읽은 경우
    return re.sub(r"^[\s\[\]【】()（）:：·]+|[\s\[\]【】()（）:：·]+$", "", text)


async def _company_names() -> set[str]:
    rows = await Drug.all().distinct().values_list("entp_name", flat=True)
    return {normalize_name(str(r)) for r in rows if r}


def _is_candidate(text: str, companies: set[str]) -> bool:
    key = normalize_name(text)
    if len(_HANGUL.findall(text)) < 2 or len(key) > 40 or _NUMERIC_ONLY.match(text):
        return False
    if _GENERIC.match(key) or _COMPANY.search(text.strip()) or key in companies:
        return False
    return not any(company and key.startswith(company) and len(key) - len(company) < 2 for company in companies)


async def resolve_package_names(payload: dict[str, Any], limit: int = 3) -> list[PackageName]:
    """포장 사진의 제품명 후보 (점수 높은 순). DB에 없는 약이어도 크게 인쇄된 이름이면 후보로 남긴다."""
    fields = [f for f in _fields(payload) if f["bbox"]["h"] > 1]
    if not fields:
        return []
    companies = await _company_names()
    max_h = max(f["bbox"]["h"] for f in fields)

    phrases: dict[str, tuple[str, float, bool]] = {}
    for text, h in _spans(fields):
        text = _clean(text)
        if _is_candidate(text, companies):
            key = normalize_name(text)
            if key not in phrases or phrases[key][1] < h:
                phrases[key] = (text, h, False)
    for text in _label_names(fields):
        text = _clean(text)
        if _is_candidate(text, companies):
            phrases[normalize_name(text)] = (text, max_h, True)

    ranked = sorted(phrases.values(), key=lambda p: (-p[2], -p[1], -len(p[0])))[:MAX_DB_CHECKS]
    results = []
    for text, h, labeled in ranked:
        match = await match_drug_name(text)
        db_score = float(match.score or 0) if match.candidates or match.drug else 0.0
        prominence = h / max_h
        score = 0.5 * prominence + 0.5 * db_score + (0.3 if labeled else 0.0)
        results.append(PackageName(text, round(score, 3), round(prominence, 3), round(db_score, 3), labeled))
    results.sort(key=lambda r: (-r.score, -len(r.text)))
    return [r for r in results if r.score >= MIN_SCORE][:limit]
