"""OCR 파트(조예진) Raw V2.2 약 이름 엔진 연결부.

- 엔진 코드(app/services/ocr_engine/)는 원본 그대로 쓰고, 제품 목록만 PostgreSQL drugs 테이블에서 만들어 넘긴다.
- CLOVA 응답 → raw_v1으로 글자 조각 복원 → DrugNameEngine.candidates() → DB에 있는 제품 후보 (근거 필드·함량 대조 포함)
- 회사명·포장 문구는 사전에 없으므로 후보가 되지 않는다. 함량이 다르면 selection_blocked로 선택을 막는다.
- 1회량·횟수·일수는 이 엔진이 다루지 않으므로 기존 파서(v9.7·규칙) 결과와 이어 붙인다 (documents.py).
"""

import asyncio
import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from app.core import default_logger
from app.models.drugs import Drug
from app.services.drug_text import normalize_name
from app.services.ocr_engine import product_index, raw_v1
from app.services.ocr_engine.name_v22 import DrugNameEngine
from app.services.prescription_parser import ParsedItem, _mark_unconfirmed

ENGINE_MODEL = "RAW_V2.2"
MAX_CANDIDATES = 3


@dataclass
class _Cache:
    key: tuple[int, str] | None = None
    engine: DrugNameEngine | None = None
    ingredients: frozenset[str] = frozenset()


_cache = _Cache()
_lock = asyncio.Lock()


def _status(cancel_status: str | None) -> str:
    """허가 상태 표시용. 엔진에는 모든 제품을 '정상'으로 넘긴다 (아래 get_engine 참고)."""
    if not cancel_status or "정상" in cancel_status:
        return "정상"
    return cancel_status


def index_name(name: str) -> str:
    """엔진 사전용 이름: 끝 괄호를 중첩 포함 모두 떼고, ', 별칭' 뒤를 버린다.

    엔진(product_index.derive)은 끝 괄호 하나만 떼므로 '히알루미니점안액0.1%(히알루론산나트륨)(1회용)',
    '오구멘틴정375밀리그램(아목시실린·클라불란산칼륨(2:1))', '베이드크림(...)(수출명:...)' 같은 이름은
    제형으로 끝나는 별칭이 만들어지지 않아 OCR 글자와 맞지 않았다. 표시 이름은 원래 이름을 그대로 쓴다.
    """
    s = name.split(", ")[0].strip()
    while s.endswith(")"):
        depth, start = 0, -1
        for i in range(len(s) - 1, -1, -1):
            if s[i] == ")":
                depth += 1
            elif s[i] == "(":
                depth -= 1
                if depth == 0:
                    start = i
                    break
        if start <= 0:
            break
        s = s[:start].rstrip()
    return s or name


# 엔진 제형 목록(product_index.FORMS)에 없어 상표명 별칭이 안 만들어지던 제형 (포장 실사진에서 확인)
EXTRA_FORMS = sorted(
    "구강용해필름 구강붕해필름 필름 질좌제 좌제 질정 질연질캡슐 로션 외용액 안연고 점안겔 스프레이 산".split(),
    key=len,
    reverse=True,
)
# 허가 제품명은 영문 약어를 한글로 적음(락티케어에취씨로션), 포장에는 영문(HC)으로 인쇄됨
_LATIN = {"에이치씨": "HC", "에취씨": "HC", "엑스알": "XR", "에스알": "SR", "씨알": "CR"}
_LATIN_RE = re.compile(r"(" + "|".join(_LATIN) + r")(?=\d|서방정|정|캡슐|로션|크림|연고|액|겔)")


def _latin(name: str) -> str:
    return _LATIN_RE.sub(lambda m: _LATIN[m.group(1)], name)


def _drug_type(is_prescription: bool | None) -> str | None:
    if is_prescription is None:
        return None
    return "전문의약품" if is_prescription else "일반의약품"


def _product(r: dict[str, Any]) -> dict[str, Any]:
    # 취하·유효기간만료 제품도 이미 유통돼 사용자가 갖고 있을 수 있으므로 후보에서 빼지 않는다.
    # 엔진은 status가 '정상'/None인 행만 쓰므로 '정상'으로 넘기고, 실제 상태는 permit_status로 따로 둔다.
    name = r["item_name"]
    core = _latin(index_name(name))
    product = product_index.derive(
        {
            "item_seq": str(r["item_seq"]),
            "name": core,
            "norm": normalize_name(core),
            "drug_type": _drug_type(r["is_prescription"]),
            "status": "정상",
        }
    )
    if product.get("complex_strength") and not product["brand_name"]:
        # 복합 함량 제품('로수젯정10/5밀리그램'): 엔진은 함량을 떼지 않아 '로수젯정' 별칭이 없었음
        stripped = re.sub(r"[\d.,/]+(mg|g|mcg|%)?$", "", product["short_name"])
        form = next((f for f in product_index.FORMS if stripped.endswith(f) and len(stripped) > len(f)), "")
        if form:
            product["complex_tail"] = product["short_name"][len(stripped) :]  # '105mg' (10/5mg)
            product["base_name"] = stripped
            product["brand_name"] = stripped[: -len(form)]
            product["dosage_form"] = form
    if not product["brand_name"]:
        base = product["base_name"]
        form = next((f for f in EXTRA_FORMS if base.endswith(f) and len(base) > len(f)), "")
        if form:
            product["brand_name"] = base[: -len(form)]
            product["dosage_form"] = form
    product["name"] = name
    product["permit_status"] = _status(r["cancel_status"])
    return product


def _unit_kinds(strengths: list[str] | set[str]) -> set[str]:
    return {"%" if s.endswith("%") else "mg" for s in strengths}


def _fix_unit_conflict(hit: dict[str, Any], row: dict[str, Any]) -> None:
    """함량 단위가 달라 비교할 수 없는데 막힌 경우 풀어 준다.

    연고·겔처럼 제품 함량이 %인데 포장의 '15g', '10그램'(포장 용량)을 함량으로 읽어 선택이 막히던 문제.
    """
    if not hit.get("selection_blocked"):
        return
    ev = hit["evidence"][0]
    product = set(row.get("strengths") or [])
    if product and _unit_kinds(product) == {"%"} and _unit_kinds(ev.get("observed_strengths") or []) == {"mg"}:
        hit["selection_blocked"] = False
        ev["strength_status"] = "unverified"


# 성분명은 아니지만 설명문에 자주 나와 제품명으로 잘못 퍼지 매칭되던 단어 (실사진 확인)
FUZZY_STOPWORDS = frozenset({"콜레스테롤"})


def ingredient_words(names: Iterable[str]) -> frozenset[str]:
    """제품명 괄호 속 성분명(4글자 이상 한글). 포장 뒷면 성분표의 성분명이 비슷한 제품명으로 퍼지 매칭되는 것을 막는 데 씀."""
    words = set(FUZZY_STOPWORDS)
    for name in names:
        for group in re.findall(r"\(([^()]*)\)", name):
            for part in re.split(r"[·,/+]", group):
                word = re.sub(r"[\s\d.%]", "", part)
                if re.fullmatch(r"[가-힣]{4,}", word):
                    words.add(word)
    return frozenset(words)


def _ingredient_fuzzy(hit: dict[str, Any], pages: list[dict[str, Any]], words: frozenset[str]) -> bool:
    """퍼지(오타 허용) 후보인데 OCR 글자가 실제로는 성분명인 경우.

    예: 성분표의 '피나스테리드' → 피나스티드정, '플루코나졸' → 플루코졸정, '콜레스테롤' → 콜스테롤정.
    포장 실사진 374장에서 퍼지 후보 49건이 모두 이런 오인식이었다.
    """
    if "fuzzy" not in hit.get("match_type", ""):
        return False
    ev = hit["evidence"][0]
    tokens = {t["id"]: t["text"] for t in pages[ev["page"]]["tokens"]}
    text = re.sub(r"[^가-힣]", "", "".join(tokens.get(i, "") for i in ev.get("name_field_ids") or ev["field_ids"]))
    if len(text) < 4:
        return False
    return any(w in text or text in w for w in words)


async def get_engine() -> DrugNameEngine:
    """drugs 테이블이 바뀌면(개수·최종 수정 시각) 다시 만든다. 만들기는 스레드에서 (수만 건이면 수 초)."""
    count = await Drug.all().count()
    latest = await Drug.all().order_by("-updated_at").limit(1).values_list("updated_at", flat=True)
    key = (count, str(latest[0] if latest else None))
    async with _lock:
        if _cache.engine is not None and _cache.key == key:
            return _cache.engine
        rows = await Drug.all().values("item_seq", "item_name", "is_prescription", "cancel_status")
        products = [_product(r) for r in rows if r["item_name"]]
        _cache.engine = await asyncio.to_thread(DrugNameEngine, products)
        _cache.ingredients = ingredient_words(r["item_name"] for r in rows if r["item_name"])
        _cache.key = key
        default_logger.info("OCR 약 이름 엔진 준비: 제품 %s개", len(products))
        return _cache.engine


# CLOVA가 제형 글자를 자주 틀리게 읽는 경우 (예: 로프민캡슬, 경질캡술). 엔진이 제형을 못 알아봐 이름을 놓친다
_FORM_TYPO = re.compile(r"캡슬|캡술|캡쓸|캅슐|켑슐|캡숄")


def fix_form_typos(text: str) -> str:
    return _FORM_TYPO.sub("캡슐", text)


def pages_from_payload(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """원본 batch_ocr_eval_v22.pages_from_payload와 같은 형식. 제형 오인식 글자는 먼저 바로잡는다."""
    pages = []
    for _, tokens in raw_v1.extract(payload):
        for t in tokens:
            t["text"] = fix_form_typos(t["text"])
        text, order, notes = raw_v1.reconstruct(tokens)
        pages.append(
            {
                "native_text": raw_v1.native_text(tokens),
                "reconstructed_text": text,
                "tokens": tokens,
                "reading_order": order,
                "warnings": notes,
            }
        )
    return pages


def ocr_name(hit: dict[str, Any], pages: list[dict[str, Any]]) -> str:
    """후보의 이름 근거 필드만 이어 붙인 OCR 글자 (예: '코푸 시럽', '피나윈 정 1mg')."""
    ev = hit["evidence"][0]
    tokens = {t["id"]: t["text"] for t in pages[ev["page"]]["tokens"]}
    ids = ev.get("name_field_ids") or ev["field_ids"]
    words = [tokens[i] for i in ids if i in tokens]
    # 이름 뒤에 바로 붙은 함량·제형 조각도 OCR 원문으로 보여 줌
    for i in ev["field_ids"]:
        if i not in ids and i in tokens and (product_index.strength(tokens[i]) or tokens[i] in product_index.FORMS):
            words.append(tokens[i])
    return " ".join(words) or hit["name"]


def field_keys(hit: dict[str, Any]) -> set[str]:
    """v9.7 필드 id 형식('p0_f12')으로 바꾼 근거 필드."""
    return {f"p{ev['page']}_f{i}" for ev in hit["evidence"] for i in ev["field_ids"]}


def brief(hit: dict[str, Any]) -> dict[str, Any]:
    ev = hit["evidence"][0]
    return {
        "item_seq": str(hit["item_seq"]),
        "name": hit["name"],
        "score": hit["score"],
        "match_type": hit["match_type"],
        "strength_status": ev.get("strength_status"),
        "observed_strengths": ev.get("observed_strengths", []),
        "selection_blocked": bool(hit.get("selection_blocked")),
        "permit_status": hit.get("status") or "정상",
    }


async def name_candidates(payload: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(엔진 후보 원본, 페이지). 실패하면 빈 목록 (기존 파서 결과로 진행)."""
    try:
        pages = pages_from_payload(payload)
        engine = await get_engine()
        # 제품 사전 전체를 훑는 CPU 작업이라 이벤트 루프를 막지 않게 스레드에서
        found = await asyncio.to_thread(engine.candidates, pages)
        hits = [h for h in found if not _ingredient_fuzzy(h, pages, _cache.ingredients)]
        observed = {product_index.norm(t["text"]) for p in pages for t in p["tokens"]}
        for h in hits:
            row = engine.rows[str(h["item_seq"])]
            h["status"] = row.get("permit_status", "정상")
            _fix_unit_conflict(h, row)
            if row.get("complex_tail") and row["complex_tail"] in observed:
                h["score"] = round(h["score"] + 0.05, 4)  # 사진에 '10/5mg'처럼 복합 함량이 그대로 있으면 그 제품 우선
        hits.sort(key=lambda h: (h["selection_blocked"], -h["score"], h["name"], h["item_seq"]))
        return hits, pages
    except Exception:
        default_logger.exception("OCR 약 이름 엔진 실패")
        return [], []


_NOISE_ENDING = re.compile(r"(니다|에는|므로|항에|으로|에서|하여|하고|이며|후)$")
_NOISE_TEXT = re.compile(r"[,:■]|^[-·]|\((EP|USP|KP|JP|BP|별규)\)|(특별시|광역시|제약|약품|양행|에스티|바이오|파마)$")
_NOISE_LATIN = frozenset({"only", "simple", "topical", "oral", "tablets", "prescription", "medicine", "use"})


def drop_noise_items(items: list[ParsedItem]) -> list[ParsedItem]:
    """포장 사진인데 엔진 후보가 하나도 없을 때, 파서가 문장 조각·회사명·성분명을 약 이름으로 잡은 항목을 버린다.

    포장 뒷면 실사진에서 확인한 예: '변경되었습니다', '상호작용항에', 'Only', '동아에스티', '서울특별시',
    '살리실산(EP) -', '(티볼론)', '연질캡슐'. 'Monurol', '오엔지'처럼 이름일 수 있는 것은 남겨 사용자가 확인한다.
    """
    forms = set(product_index.FORMS) | set(EXTRA_FORMS)
    kept: list[ParsedItem] = []
    for item in items:
        name = (item.raw_name or "").strip()
        bare = re.sub(r"\s", "", name)
        if (
            not bare
            or _NOISE_ENDING.search(bare)
            or _NOISE_TEXT.search(bare)
            or bare in forms
            or (bare.startswith("(") and bare.endswith(")"))
            or bare.lower() in _NOISE_LATIN
            or re.fullmatch(r"[a-z][a-z-]*", bare)  # 소문자로 시작하는 영문 낱말 (uro-specific)
            or bare in _cache.ingredients
        ):
            continue
        kept.append(item)
    return kept


def link_items(
    items: list[ParsedItem], hits: list[dict[str, Any]], pages: list[dict[str, Any]], *, package: bool = False
) -> list[ParsedItem]:
    """기존 파서 항목(용량·횟수·일수)에 엔진 후보를 붙이고, 파서가 못 찾은 약은 항목으로 추가한다.
    연결 기준: v9.7 근거 필드가 겹치거나, 이름(정규화)이 서로 포함될 때.
    package=True(포장 사진): 엔진 후보가 없는 파서 항목은 버림 (v9.7 포장 후보는 '남성형'처럼 큰 글씨 추정이라).
    포장 사진 한 장 = 제품 하나로 보고, 같은 제품은 한 항목만 남기며 파서가 놓친 약은 항목이 없을 때만 1개 추가."""
    linked_fields = _attach(items, hits, pages)
    if package:
        items = [i for i in items if i.engine_candidates]
    items = _merge_same(items, package=package)
    missing = _missing_items(hits, pages, linked_fields, has_items=bool(items))
    if package:
        missing = missing[:1] if not items else []
    return items + missing


def _top_seq(item: ParsedItem) -> str | None:
    usable = [c for c in item.engine_candidates if not c["selection_blocked"]]
    return usable[0]["item_seq"] if usable else None


def _merge_same(items: list[ParsedItem], *, package: bool) -> list[ParsedItem]:
    """같은 인쇄 글자(엔진 근거 필드)에 연결된 파서 항목 = 같은 약 → 하나로 합침 (예: '나자케어' + '나잘스프레이액').
    포장 사진이면 근거가 달라도 같은 제품이면 합침. 처방전에서 같은 약이 다른 줄에 두 번 나온 경우는 그대로 둠."""
    kept: list[ParsedItem] = []
    keys: list[tuple[str, frozenset[str]]] = []
    for item in items:
        seq = _top_seq(item)
        key = (seq or "", frozenset(item.engine_evidence))
        same = None
        if seq:
            for k, other in zip(keys, kept, strict=True):
                if k[0] == seq and (package or (key[1] and k[1] & key[1])):
                    same = other
                    break
        if same is None:
            kept.append(item)
            keys.append(key)
            continue
        for f in (
            "dose_per_time",
            "dose_per_time_max",
            "dose_unit",
            "times_per_day",
            "times_per_day_max",
            "total_days",
            "route",
            "condition_text",
        ):
            if getattr(same, f) is None and getattr(item, f) is not None:
                setattr(same, f, getattr(item, f))
                if f in same.unconfirmed_fields and f not in item.unconfirmed_fields:
                    same.unconfirmed_fields.remove(f)
        same.field_ids = list(dict.fromkeys([*same.field_ids, *item.field_ids]))
        if len(normalize_name(item.raw_name)) > len(normalize_name(same.raw_name)):
            same.raw_name = item.raw_name
    return kept


def _attach(items: list[ParsedItem], hits: list[dict[str, Any]], pages: list[dict[str, Any]]) -> set[str]:
    names = {id(h): normalize_name(ocr_name(h, pages)) for h in hits}
    linked_fields: set[str] = set()
    for item in items:
        keys = set(item.field_ids)
        linked = [h for h in hits if keys and field_keys(h) & keys]
        if not linked:
            n = normalize_name(item.raw_name)
            linked = [
                h for h in hits if len(names[id(h)]) >= 2 and (names[id(h)] in n or (len(n) >= 2 and n in names[id(h)]))
            ]
        item.engine_candidates = [brief(h) for h in linked[:MAX_CANDIDATES]]
        usable = [h for h in linked if not h.get("selection_blocked")]
        item.engine_evidence = sorted(field_keys(usable[0])) if usable else []
        if usable:
            # 엔진이 이름 뒤 제형·함량까지 찾았으면 그 OCR 글자를 이름으로 (예: '피나윈' → '피나윈 정 1mg')
            full = ocr_name(usable[0], pages)
            if normalize_name(item.raw_name) in normalize_name(full):
                item.raw_name = full
        for h in linked:
            linked_fields |= field_keys(h)
    return linked_fields


def _in_parentheses(hit: dict[str, Any], pages: list[dict[str, Any]]) -> bool:
    """이름 근거가 괄호 안 글자(포장의 성분명 '(피나스테리드)' 등)뿐이면 별도 약으로 보지 않음."""
    ev = hit["evidence"][0]
    tokens = {t["id"]: t["text"].strip() for t in pages[ev["page"]]["tokens"]}
    words = [tokens.get(i, "") for i in (ev.get("name_field_ids") or ev["field_ids"])]
    return bool(words) and words[0].startswith(("(", "（"))


def _missing_items(
    hits: list[dict[str, Any]], pages: list[dict[str, Any]], linked_fields: set[str], *, has_items: bool
) -> list[ParsedItem]:
    """파서가 놓친 약 (포장 앞·뒷면, 표 복원 실패 등): 같은 글자 근거끼리 묶어 가장 좋은 후보를 항목으로."""
    groups: dict[frozenset[str], list[dict[str, Any]]] = {}
    for h in hits:
        if h.get("selection_blocked") or field_keys(h) & linked_fields or _in_parentheses(h, pages):
            continue
        groups.setdefault(frozenset(field_keys(h)), []).append(h)
    strong = 1.0 if has_items else 0.69  # 파서 항목이 있으면 확실한 후보만 추가 (중복 방지)
    added = []
    for group in groups.values():
        best = group[0]
        if best["score"] < strong:
            continue
        text = ocr_name(best, pages)
        item = ParsedItem(raw_text=text, raw_name=text, engine_candidates=[brief(h) for h in group[:MAX_CANDIDATES]])
        _mark_unconfirmed(item, text)
        item.unconfirmed_fields = [f for f in item.unconfirmed_fields if f != "strength"]
        added.append(item)
    return added
