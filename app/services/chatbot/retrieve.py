"""컨텍스트 빌더: 품목 묶음(get_drug_bundles) 하나에서 질문 의도에 맞는 근거만 고른다.

묶음 전체(품목당 평균 약 27KB)를 LLM에 넘기지 않는다. 의도별로
- 정형 데이터 한 줄(용법 규칙, 부작용 쉬운 표현, 상호작용 처치)을 먼저 두고
- 원문 섹션을 문장 단위로 잘라 태그·글자 겹침으로 고른 문장을 뒤에 붙인다.
DB에 의존하지 않는 순수 함수라 단위 테스트가 쉽다. 나중에 pgvector를 붙여도 이 안만 바꾸면 된다.
"""

from typing import Any

from app.services.chatbot.text_utils import TAG_PATTERNS, chunk_tags, split_chunks, split_sentences
from app.services.chatbot.types import DrugInfo, Evidence, Intent

SENTENCE_CHARS = 250
FACT_SCORE = 10.0  # 정형 데이터는 원문 문장보다 앞에 둔다
MAX_ACTIONS = 4
MAX_DOSAGE_RULES = 4
MAX_SIDE_EFFECTS = 15
# 정제본 처치(action) 칸에 다른 대상이 섞이는 문제가 고쳐질 때까지, 이 의도에는 원문 문장 자리를 남겨 둔다
RAW_TEXT_INTENTS: set[Intent] = {"interaction", "food", "alcohol"}

_CAUTION = ["WARNING", "CAUTION", "SIDE_EFFECT"]
INTENT_FILTER: dict[Intent, tuple[list[str], list[str]]] = {
    "driving": (_CAUTION, ["driving"]),
    "drowsy": (_CAUTION, ["drowsy", "driving"]),
    "dizzy": (_CAUTION, ["dizzy", "driving"]),
    "alcohol": (["WARNING", "CAUTION", "INTERACTION"], ["alcohol"]),
    "food": (["CAUTION", "INTERACTION"], ["food", "alcohol"]),
    "missed_dose": (["DOSAGE", "CAUTION"], ["missed"]),
    "dosage": (["DOSAGE"], []),
    "interaction": (["INTERACTION", "CAUTION"], []),
    "side_effect": (["SIDE_EFFECT", "WARNING"], []),
    "general": (["EFFICACY", "DOSAGE", "WARNING", "CAUTION"], []),
}


def raw_texts(bundle: dict[str, Any]) -> dict[str, str]:
    """묶음의 texts({섹션: {"text_id", "raw_text"}}) → {섹션: 원문}."""
    return {sec: t.get("raw_text") or "" for sec, t in bundle.get("texts", {}).items()}


def drug_info(bundle: dict[str, Any]) -> DrugInfo:
    """안전 규칙용 약 요약. 운전주의 분류는 '넓게' 기준(경고를 놓치지 않는 쪽)을 쓴다."""
    driving_class = (bundle.get("driving") or {}).get("code_broad") or "DW-04"
    combined = " ".join(raw_texts(bundle).values())
    return DrugInfo(
        item_seq=bundle["item_seq"],
        item_name=bundle["item_name"],
        driving_class=driving_class,
        has_driving_warning=driving_class != "DW-04",
        has_drowsiness=driving_class == "DW-02" or bool(TAG_PATTERNS["drowsy"].search(combined)),
        has_alcohol=bool(TAG_PATTERNS["alcohol"].search(combined)),
    )


def _bigrams(text: str) -> set[str]:
    s = "".join(text.split())
    return {s[i : i + 2] for i in range(len(s) - 1)}


def _times(r: dict[str, Any]) -> str | None:
    lo, hi = r.get("times_min"), r.get("times_max")
    if lo and hi:
        return f"1일 {lo}회" if lo == hi else f"1일 {lo}~{hi}회"
    if hi:
        return f"1일 최대 {hi}회"
    return None


def _dosage_line(r: dict[str, Any]) -> str:
    interval = r.get("min_interval_hours")
    parts = [
        r.get("dose_raw"),
        _times(r),
        r.get("timing"),
        f"{interval}시간 이상 간격" if interval else None,
        r.get("daily_max_raw"),
        r.get("duration"),
    ]
    body = ", ".join(p for p in parts if p)
    target = r.get("target_text") or r.get("target_group")
    cond = f" ({r['condition_text']})" if r.get("condition_text") else ""
    return f"{target}{cond}: {body}" if target else body


def _fact(bundle: dict[str, Any], section: str, text: str, rank: int, dosage_id: int | None = None) -> Evidence:
    return Evidence(
        item_seq=bundle["item_seq"],
        item_name=bundle["item_name"],
        section=section,
        text=text,
        score=FACT_SCORE - rank * 0.01,
        dosage_id=dosage_id,
    )


def _dosage_facts(bundle: dict[str, Any], intent: Intent) -> list[Evidence]:
    rows = bundle.get("dosages", [])
    if intent == "missed_dose":
        guides = [r for r in rows if r.get("guide_text") and TAG_PATTERNS["missed"].search(r["guide_text"])]
        return [_fact(bundle, "DOSAGE_GUIDE", r["guide_text"], i, r["dosage_id"]) for i, r in enumerate(guides[:2])]
    rules = [r for r in rows if r.get("kind") == "RULE"][:MAX_DOSAGE_RULES]
    guides = [r for r in rows if r.get("kind") == "GUIDE" and r.get("guide_text")][:2]
    out = [_fact(bundle, "DOSAGE_RULE", _dosage_line(r), i, r["dosage_id"]) for i, r in enumerate(rules)]
    out += [_fact(bundle, "DOSAGE_GUIDE", r["guide_text"], len(out) + i, r["dosage_id"]) for i, r in enumerate(guides)]
    return out


def _side_effect_facts(bundle: dict[str, Any]) -> list[Evidence]:
    terms: list[str] = []
    for r in bundle.get("side_effects", []):
        effect = r.get("effect")
        if r.get("kind") != "부작용" or not effect:
            continue
        easy = r.get("easy_term")
        term = f"{effect}({easy})" if easy and easy != effect else effect
        if term not in terms:
            terms.append(term)
    if not terms:
        return []
    return [_fact(bundle, "SIDE_EFFECT_LIST", "알려진 부작용: " + ", ".join(terms[:MAX_SIDE_EFFECTS]), 0)]


def _action_facts(bundle: dict[str, Any], intent: Intent) -> list[Evidence]:
    rows = [r for r in bundle.get("actions", []) if r.get("section") == "INTERACTION" and r.get("action")]
    if intent in ("food", "alcohol"):
        tags = ["food", "alcohol"] if intent == "food" else ["alcohol"]
        rows = [r for r in rows if any(TAG_PATTERNS[t].search(r.get("target") or "") for t in tags)]
    # action_type(조치 분류)이 있으면 그것을 쓴다: 정제본의 action 칸에 대상 이름이 섞인 행이 있음
    lines = [
        f"{r.get('target') or '이 약을 쓰는 모든 사람'}: {r.get('action_type') or r['action']}"
        for r in rows[:MAX_ACTIONS]
    ]
    return [_fact(bundle, "ACTION", line, i) for i, line in enumerate(lines)]


def _symptom_facts(bundle: dict[str, Any]) -> list[Evidence]:
    terms = list(dict.fromkeys(r["easy_term"] for r in bundle.get("symptoms", []) if r.get("easy_term")))
    if not terms:
        return []
    fact = _fact(bundle, "SYMPTOMS", "이 약을 쓰는 증상: " + ", ".join(terms[:10]), 0)
    return [fact.model_copy(update={"score": 0.5})]  # 효능 원문보다 뒤


def structured_facts(bundle: dict[str, Any], intent: Intent) -> list[Evidence]:
    if intent in ("dosage", "missed_dose"):
        return _dosage_facts(bundle, intent)
    if intent == "side_effect":
        return _side_effect_facts(bundle)
    if intent in ("interaction", "food", "alcohol"):
        return _action_facts(bundle, intent)
    if intent == "general":
        return _symptom_facts(bundle)
    return []


def focus(chunk: str, tags: list[str]) -> str:
    """여러 문장이 묶인 조각에서 의도 태그가 걸린 문장만 남긴다.
    근거 원문을 바꾸지 않고 해당 문장만 골라 보여주기 위함(문장 순서·글자 그대로). 걸린 문장이 없으면 조각 그대로."""
    if not tags:
        return chunk
    hit = [s for s in split_sentences(chunk) if set(tags) & set(chunk_tags(s))]
    return " ".join(hit) if hit else chunk


def text_sentences(bundle: dict[str, Any], intent: Intent, question: str) -> list[Evidence]:
    sections, tags = INTENT_FILTER[intent]
    texts = raw_texts(bundle)
    text_ids: dict[str, int] = {sec: t["text_id"] for sec, t in bundle.get("texts", {}).items() if t.get("text_id")}
    q_grams = _bigrams(question)

    def sentences(secs: list[str]) -> list[Evidence]:
        out: list[Evidence] = []
        for sec in secs:
            for s in split_chunks(texts.get(sec) or "", max_len=SENTENCE_CHARS):
                hits = len(set(tags) & set(chunk_tags(s)))
                overlap = len(q_grams & _bigrams(s)) / len(q_grams) if q_grams else 0.0
                out.append(
                    Evidence(
                        item_seq=bundle["item_seq"],
                        item_name=bundle["item_name"],
                        section=sec,
                        text=focus(s, tags) if hits else s,
                        score=round(hits * 2 + overlap, 3),
                        text_id=text_ids.get(sec),
                    )
                )
        return out

    in_section = sentences(sections)
    tagged = [e for e in in_section if tags and e.score >= 2]
    pool = tagged or in_section
    if not pool and intent == "general":
        pool = sentences(list(texts))
    return pool


def select_evidence(bundle: dict[str, Any], intent: Intent, question: str, k: int = 4) -> list[Evidence]:
    """정형 데이터 + 원문 문장을 점수 순으로 k개.
    RAW_TEXT_INTENTS는 정형 데이터를 절반까지만 쓰고 나머지는 원문 문장(INTERACTION 우선)으로 채운다."""
    facts = sorted(structured_facts(bundle, intent), key=lambda e: e.score, reverse=True)
    raws = sorted(text_sentences(bundle, intent, question), key=lambda e: e.score, reverse=True)
    if intent not in RAW_TEXT_INTENTS:
        return sorted(facts + raws, key=lambda e: e.score, reverse=True)[:k]
    raws.sort(key=lambda e: e.section != "INTERACTION")  # 안정 정렬이라 섹션 안 점수 순서는 유지
    n_fact = min(len(facts), k // 2)
    out = facts[:n_fact] + raws[: k - n_fact]
    out += facts[n_fact : n_fact + k - len(out)]  # 원문이 모자라면 남은 정형 데이터로 채운다
    return out
