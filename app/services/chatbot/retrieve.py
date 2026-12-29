"""컨텍스트 빌더: 품목 묶음(get_drug_bundles) 하나에서 질문 의도에 맞는 근거만 고른다.

묶음 전체(품목당 평균 약 27KB)를 LLM에 넘기지 않는다. 의도별로
- 정형 데이터 한 줄(용법 규칙, 부작용 쉬운 표현, 상호작용 처치)을 먼저 두고
- 원문 섹션을 문장 단위로 잘라 태그·글자 겹침으로 고른 문장을 뒤에 붙인다.
DB에 의존하지 않는 순수 함수라 단위 테스트가 쉽다. 나중에 pgvector를 붙여도 이 안만 바꾸면 된다.
"""

import re
from typing import Any

from app.models.drugs import DrivingWarningType
from app.services.chatbot.population import (
    POPULATION_INTENTS,
    is_adult_only,
    is_only_from_age,
    pick_population_lines,
    pick_population_warnings,
)
from app.services.chatbot.text_utils import TAG_PATTERNS, chunk_tags, space_glued, split_chunks, split_sentences
from app.services.chatbot.types import DrivingCaution, DrugInfo, Evidence, Intent
from app.services.chatbot.validate import DRIVING_LABELS, NOT_ANALYZED, SOURCE_NAME
from app.services.driving_warning import classify_driving_sentence, is_heading, is_no_effect

SENTENCE_CHARS = 250
FACT_SCORE = 10.0  # 정형 데이터는 원문 문장보다 앞에 둔다
MAX_ACTIONS = 4
MAX_DOSAGE_RULES = 4
MAX_SIDE_EFFECTS = 15
# 정제본 처치(action) 칸에 다른 대상이 섞이는 문제가 고쳐질 때까지, 이 의도에는 원문 문장 자리를 남겨 둔다
RAW_TEXT_INTENTS: set[Intent] = {"interaction", "food", "alcohol"}

_CAUTION = ["WARNING", "CAUTION", "SIDE_EFFECT"]
INTENT_FILTER: dict[Intent, tuple[list[str], list[str]]] = {
    # 운전 위험은 대개 졸음, 어지러움 때문이라 운전 질문도 그 문장을 근거로 찾는다 (원문에 '운전' 단어가 없는 약이 많음)
    "driving": (_CAUTION, ["driving", "drowsy", "dizzy"]),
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

# 운전 질문에서는 운전 문장을 졸음·어지러움 문장보다 먼저 쓴다. 태그 두 개(졸음+어지러움)가 걸린 부작용 표보다 앞서야 한다
_DRIVING_FIRST = 4


def raw_texts(bundle: dict[str, Any]) -> dict[str, str]:
    """묶음의 texts({섹션: {"text_id", "raw_text"}}) → {섹션: 원문}."""
    return {sec: t.get("raw_text") or "" for sec, t in bundle.get("texts", {}).items()}


def drug_info(bundle: dict[str, Any]) -> DrugInfo:
    """안전 규칙용 약 요약. 운전주의 분류는 '넓게' 기준(경고를 놓치지 않는 쪽)을 쓴다.

    분류가 아직 없는 약(dw_code_broad NULL)은 DW-04(주의 없음)로 바꾸지 않고 빈 값으로 둔다.
    결과 화면도 분석 전 약에는 '주의 없음' 이름표를 숨긴다 (#34)."""
    driving_class = (bundle.get("driving") or {}).get("code_broad") or NOT_ANALYZED
    combined = " ".join(raw_texts(bundle).values())
    return DrugInfo(
        item_seq=bundle["item_seq"],
        item_name=bundle["item_name"],
        driving_class=driving_class,
        has_driving_warning=driving_class in CODE_TYPE,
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


# 정형 데이터의 '20 ~ 20 mg'처럼 앞뒤가 같은 범위 (다른 범위 '10 ~ 20 mg'은 그대로)
_SAME_RANGE = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*[~～]\s*\1(?![\d.])")


def collapse_same_range(text: str | None) -> str | None:
    return _SAME_RANGE.sub(r"\1", text) if text else text


def _dosage_line(r: dict[str, Any]) -> str:
    interval = r.get("min_interval_hours")
    parts = [
        collapse_same_range(r.get("dose_raw")),
        _times(r),
        r.get("timing"),
        f"{interval}시간 이상 간격" if interval else None,
        collapse_same_range(r.get("daily_max_raw")),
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


# 앞 문장을 이어받는 문장의 첫말 ("매일 세잔 이상 … 술을 마시는 사람이 …. 이러한 사람이 이 약을 복용하면 간손상이 …")
_FOLLOW = re.compile(r"^(?:\d+\)\s*)?(?:이러한|이런|이와\s*같은|이\s*(?:경우|때)|이는|따라서|그러므로)")
# 이어받더라도 사용자에게 줄 주의가 아닌 연구·통계 설명 ("이러한 잠재적인 영향을 평가하기 위한 특이적인 연구가 실시되지 않았다.")
_STUDY_NOTE = re.compile(
    r"연구[가는]\s*(?:실시|수행)되지|알려진\s*바[가는]?\s*없|인과관계를|투약이\s*중단되지\s*않았"
    r"|예측\s*가능한\s*부작용|이유는\s*확실하지\s*않|발생[율률]이"
)


def _has_tag(sentence: str, tags: list[str]) -> bool:
    return bool(set(tags) & set(chunk_tags(sentence)))


def _follows(sentence: str) -> bool:
    return bool(_FOLLOW.search(sentence)) and not _STUDY_NOTE.search(sentence)


def focus(chunk: str, tags: list[str]) -> str:
    """여러 문장이 묶인 조각에서 의도 태그가 걸린 문장과, 바로 뒤에서 그 문장을 이어받는 문장(_follows)만 남긴다.
    근거 원문을 바꾸지 않고 해당 문장만 골라 보여주기 위함(문장 순서·글자 그대로). 걸린 문장이 없으면 조각 그대로."""
    if not tags:
        return chunk
    hit: list[str] = []
    prev_tagged = False
    for s in split_sentences(chunk):
        tagged = _has_tag(s, tags)
        if tagged or (prev_tagged and _follows(s)):
            hit.append(s)
        prev_tagged = tagged
    return " ".join(hit) if hit else chunk


def _join_follow(chunks: list[str], tags: list[str]) -> list[str]:
    """태그 걸린 문장으로 끝난 조각의 다음 조각이 이어받는 문장으로 시작하면, 그 문장을 앞 조각으로 옮긴다.
    조각은 글자 수로 끊기 때문에 두 문장이 다른 조각으로 갈라질 수 있다."""
    if not tags:
        return chunks
    out: list[str] = []
    for chunk in chunks:
        first, *rest = split_sentences(chunk) or [chunk]
        if out and _follows(first) and not _has_tag(first, tags) and _has_tag(split_sentences(out[-1])[-1], tags):
            out[-1] = f"{out[-1]} {first}"
            if rest:
                out.append(" ".join(rest))
        else:
            out.append(chunk)
    return out


def text_sentences(bundle: dict[str, Any], intent: Intent, question: str) -> list[Evidence]:
    sections, tags = INTENT_FILTER[intent]
    texts = raw_texts(bundle)
    text_ids: dict[str, int] = {sec: t["text_id"] for sec, t in bundle.get("texts", {}).items() if t.get("text_id")}
    q_grams = _bigrams(question)

    def sentences(secs: list[str]) -> list[Evidence]:
        out: list[Evidence] = []
        for sec in secs:
            for s in _join_follow(split_chunks(texts.get(sec) or "", max_len=SENTENCE_CHARS), tags):
                hits = len(set(tags) & set(chunk_tags(s)))
                overlap = len(q_grams & _bigrams(s)) / len(q_grams) if q_grams else 0.0
                out.append(
                    Evidence(
                        item_seq=bundle["item_seq"],
                        item_name=bundle["item_name"],
                        section=sec,
                        text=space_glued(focus(s, tags) if hits else s),
                        score=round(hits * 2 + overlap, 3),
                        text_id=text_ids.get(sec),
                    )
                )
        return out

    in_section = sentences(sections)
    if tags:
        # 태그가 있는 의도는 태그 걸린 문장만 쓴다. 없으면 비워 둔다: 글자만 겹치는 관계없는 문장
        # ('주의할 사항' ↔ '보관 및 취급상의 주의사항')으로 채우면 LLM이 엉뚱한 근거로 답한다
        tagged = [e for e in in_section if e.score >= 2]
        if intent == "driving":
            for e in tagged:
                e.score += _DRIVING_FIRST if TAG_PATTERNS["driving"].search(e.text) else 0
        return tagged
    if not in_section and intent == "general":
        return sentences(list(texts))
    return in_section


def population_evidence(bundle: dict[str, Any], intent: Intent, question: str) -> list[Evidence]:
    """임신/수유, 소아, 고령 질문의 근거. 관련 문장이 없으면 다른 문장으로 채우지 않고 비워 둔다."""
    texts = bundle.get("texts", {})
    out: list[Evidence] = []
    for sec, text, score in pick_population_lines(raw_texts(bundle), intent, question):
        if all(text not in e.text for e in out):
            out.append(
                Evidence(
                    item_seq=bundle["item_seq"],
                    item_name=bundle["item_name"],
                    section=sec,
                    text=space_glued(text),
                    score=score,
                    text_id=texts[sec].get("text_id"),
                )
            )
    return out


def select_evidence(bundle: dict[str, Any], intent: Intent, question: str, k: int = 4) -> list[Evidence]:
    """정형 데이터 + 원문 문장을 점수 순으로 k개.
    RAW_TEXT_INTENTS는 정형 데이터를 절반까지만 쓰고 나머지는 원문 문장(INTERACTION 우선)으로 채운다."""
    if intent in POPULATION_INTENTS:
        found = sorted(population_evidence(bundle, intent, question), key=lambda e: e.score, reverse=True)
        if intent != "child":
            return found[:k]
        # 먹을 수 있는 나이만 적힌 줄은 남는 자리에 넣는다. 소아 주의 문장을 밀어내지 않되 한 줄은 꼭 남긴다
        ages = [e for e in found if is_only_from_age(e.section, e.text)]
        others = [e for e in found if e not in ages][:k]
        # 아이 용법이 따로 있으면 어른 용량은 아이 용량으로 읽힐 수 있어 뺀다. 없으면 어른용이라는 단서라서 남긴다
        # ("3개월 미만 젖먹이 금지"만 남으면 5살은 먹어도 되는 것처럼 읽힌다)
        adult_only = [e for e in ages if is_adult_only(e.text)]
        if any(e.section == "DOSAGE" and e not in adult_only for e in found):
            ages = [e for e in ages if e not in adult_only]
        return sorted(others + ages[: max(1, k - len(others))], key=lambda e: e.score, reverse=True)
    facts = sorted(structured_facts(bundle, intent), key=lambda e: e.score, reverse=True)
    raws = sorted(text_sentences(bundle, intent, question), key=lambda e: e.score, reverse=True)
    if intent not in RAW_TEXT_INTENTS:
        return sorted(facts + raws, key=lambda e: e.score, reverse=True)[:k]
    raws.sort(key=lambda e: e.section != "INTERACTION")  # 안정 정렬이라 섹션 안 점수 순서는 유지
    n_fact = min(len(facts), k // 2)
    out = facts[:n_fact] + raws[: k - n_fact]
    out += facts[n_fact : n_fact + k - len(out)]  # 원문이 모자라면 남은 정형 데이터로 채운다
    return out


# 필수 경고(음주·상호작용, 임신·소아·고령은 population.py): 검색 점수와 상관없이 근거 자리를 먼저 차지한다
# '영향을 미치지 않는다', '위장장애를 피할 수 있다'는 하지 말라는 말이 아니라서, 먹고 마시는 동사에 붙은 것만 본다
_FORBID = (
    r"(?:(?:투여|복용|사용|섭취|음주|병용|마시|드시)\s*(?:를|을)?\s*(?:하)?지\s*(?:말|마|않)"
    r"|금기|금지|[금피]한다|안\s*(?:된|됩|되|됨)|아니\s*(?:된|됩|되)"
    r"|피(?:해야|해\s*야|하여야|하십|하세|할\s*것)|삼[가간갈])"
)
_ADVISE = r"(?:상의|상담)(?!\S{0,3}\s*필요(?:가|는)?\s*없)"
_MANDATORY: dict[Intent, re.Pattern[str]] = {
    "alcohol": re.compile(rf"(?=.*(?:{TAG_PATTERNS['alcohol'].pattern})).*(?:{_FORBID}|{_ADVISE})"),
    "interaction": re.compile(
        rf"(?:함께|같이|병용|동시|(?:억제제|저해제|약물?)[을를]?\s*(?:복용|투여)(?:하고|\s*중)).{{0,60}}?{_FORBID}"
    ),
}
_MANDATORY_SECTIONS = ["WARNING", "INTERACTION", "CAUTION"]
MAX_MANDATORY = 2
_MAX_MANDATORY_CHARS = 500


def _with_follow(sentences: list[str], i: int) -> str:
    """i번째 문장. 바로 뒤가 이어받는 문장("이러한 사람이 … 간손상이 유발될 수 있다")이면 함께 둔다."""
    joined = " ".join(sentences[i : i + 2])
    follows = i + 1 < len(sentences) and _follows(sentences[i + 1])
    return joined if follows and len(joined) <= _MAX_MANDATORY_CHARS else sentences[i]


def _topic_warnings(texts: dict[str, str], intent: Intent) -> list[tuple[str, str]]:
    """음주·상호작용 경고 문장. 하지 말라는 문장을 상의하라는 문장보다 먼저 쓴다."""
    pattern = _MANDATORY.get(intent)
    if pattern is None:
        return []
    found = [
        (sec, _with_follow(sentences, i))
        for sec in _MANDATORY_SECTIONS
        for sentences in [split_sentences(space_glued(texts.get(sec) or ""))]
        for i, sentence in enumerate(sentences)
        if len(sentence) <= _MAX_MANDATORY_CHARS and pattern.search(sentence)
    ]
    found.sort(key=lambda f: _not_forbidding(f[1]))  # 안정 정렬: 섹션 순서는 유지
    return found


def _not_forbidding(text: str) -> bool:
    return not re.search(_FORBID, text)


def mandatory_warnings(bundle: dict[str, Any], intent: Intent, question: str = "") -> list[Evidence]:
    """질문 주제나 대상(임신/수유, 소아, 고령)의 경고 원문 문장 (약마다 최대 MAX_MANDATORY개)."""
    texts = raw_texts(bundle)
    if intent in POPULATION_INTENTS:
        picked = pick_population_warnings(texts, intent, question)
    else:
        picked = _topic_warnings(texts, intent)
    found = [(sec, s, (bundle.get("texts", {}).get(sec) or {}).get("text_id")) for sec, s in picked]
    if intent == "alcohol":
        # 허가정보에는 없고 e약은요에만 "음주하지 마십시오"가 있는 약이 있어 다른 출처도 본다
        for t in bundle.get("other_texts", []):
            found += [(sec, s, t["text_id"]) for sec, s in _topic_warnings({t["section"]: t["raw_text"]}, intent)]
        found.sort(key=lambda f: _not_forbidding(f[1]))
    out: list[Evidence] = []
    for sec, sentence, text_id in found:
        if len(out) >= MAX_MANDATORY:
            break
        if any(_same(sentence, e.text) for e in out):
            continue
        out.append(
            Evidence(
                item_seq=bundle["item_seq"],
                item_name=bundle["item_name"],
                section=sec,
                text=sentence,
                score=FACT_SCORE + 1,
                text_id=text_id,
            )
        )
    return out


# 운전주의 문구 부각
DRIVING_SECTIONS = ["WARNING", "CAUTION", "SIDE_EFFECT"]
# 화면 부각용 문장 판별: 운전·기계 조작 문장은 운전주의 API와 같은 기준(classify_driving_sentence, 12/17 회의:
# '피하라·하지 마라'만 운전 회피, '주의하라'는 졸음이면 졸음 주의, 그 밖은 집중 주의)으로 보고,
# 운전 단어가 없는 부작용 문장은 아래 단어로 본다 ('어지럼'·'졸림'·'현훈' 보완, 단독 '저혈압'·'암시야' 오탐 제외 등)
# 운전주의 API의 운전 단어에 없는 표현 ("자동차, 기계 등을 작동할 시에는 주의한다")
_DRIVE_MORE = re.compile(r"자동차|기계(?:\s*등)?[을를]\s*(?:조작|작동)|기계적인\s*(?:조작|사용)")
# 운전 문장으로 볼 단어 (실제 종류는 classify_driving_sentence가 정한다)
_DRIVING_TEXT = re.compile(r"운전|자동차|기계|중장비|위험(?:이|을)?\s*(?:수반|따르)")
_AVOID_MORE = re.compile(r"피[하해할함한합]|삼가|금지|하지\s*(?:말|마|않도록)|(?:하면|해서는)\s*안\s*(?:된다|됩니다)")
_DROWSY_WORD = re.compile(
    r"졸음|졸림|(?<![가-힣])졸(?:리|린)|(?<![가-힣])기면|몽롱|혼몽|진정\s*(?:작용|효과|감)|나른|수면\s*유도|잠이\s*오"
)
_DIZZY_WORD = re.compile(
    r"어지러|어지럼|(?<!발)현기|현훈|휘청|(?<!암)시야\s*(?:흐림|장애|이상|흐려|결손)|(?:시야|눈|시력|앞|물체)[이가은]?\s*흐려|"
    r"흐려\s*보|흐린\s*시|시력\s*(?:장애|저하)|시각\s*장애|눈의\s*조절|집중력\s*저하|실신|(?:기립성|체위성)\s*저혈압"
)
# '저혈압'은 부작용으로 나타난다는 문장일 때만 (금기 환자군·중단 조건 나열은 빼기)
_HYPOTENSION_EVENT = re.compile(r"저혈압.{0,20}?(?:나타|일어|발생|생길|유발|일으킬)")
_PATIENT_GROUP = re.compile(r"환자|병력|기왕력")
# 운전 근거로 보여 주지 않을 문장: 영향이 없다는 문장, 과량투여·쇽·금단 같은 다른 상황, 주사 공포 실신
_NOT_CAUTION = re.compile(
    r"영향(?:은|이|을)?\s*(?:전혀\s*)?(?:없|미미|관찰되지\s*않|연구되지\s*않|알려지지\s*않|알려진\s*바\s*없|평가되지\s*않)|"
    r"위약\s*(?:투여\s*)?군(?:과|에서)\s*(?:유사|차이|같거나)|차이가\s*없|(?:저하시키|손상시키)지(?:는)?\s*않|예측되지\s*않|"
    r"진정\s*(?:작용|효과)이\s*(?:요구|필요)|다음과\s*같(?:다|았다)\s*[.:]?\s*$|"
    r"무시해도|권장\s*용량에서는\s*안전|음주운전\s*판정|운전기사"
)
# 약을 먹는 사람이 아니라 신생아·태아에게 나타나는 증상 ("임신후기까지 … 투여한 임부의 신생아에서 … 지속적인 울음, 졸림")
_NEWBORN = re.compile(r"신생아에(?:서|게)|태아")
# 운전 단어가 있어도 복용자의 운전 이야기가 아닌 문장 (운반 규정의 '운전기사', 음주운전 측정)
_NOT_DRIVING_CONTEXT = re.compile(r"음주운전\s*판정|운전기사")
_OTHER_SITUATION = re.compile(
    r"과량\s*(?:투여|복용)|과다\s*(?:투여|복용)|대량\s*투여|중독\s*시|쇽|쇼크|아나필락|금단\s*증상|주사침|심리적\s*반응|"
    r"세로토닌\s*증후군|MAO\s*(?:억제제|저해제)|리네졸리드|메틸렌\s*블루|젖산\s*산증|대사성\s*산증|"
    r"권장\s*용량의\s*(?:최소\s*)?\d+\s*배|경고\s*증후|HAGMA|고음이온차"
)
# 과량투여 같은 말은 운전 관련 단어가 든 절·칸에서만 본다 ("…어지러움이 나타날 수 있으며 대량투여시 경련…"은 살림)
_CLAUSE_SPLIT = re.compile(r"(?:으며|이며|하며)\s|[|;]")
# 앞 문장 없이는 뜻이 약한 문장 ("따라서 …", "이러한 경우 …"): 다른 문장이 없을 때만 쓴다
_DANGLING = re.compile(
    r"^(?:\d+\)\s*)?(?:따라서|그러므로|그러나|그러니|이러한|이와\s*같은|이\s*(?:반응|경우)|이중|그\s*이상반응)"
)
# 짧아도 목록·표 줄("• 어지러움", "5) 중추신경계 : 드물게 현기증", "어지러움 | 흔하게")이면 소제목이 아니다
_LIST_LINE = re.compile(r"^\s*(?:[•∙·ㆍ▪\-–]|[①-⑳])|[:：|]")
_FOOTNOTE = re.compile(r"[*†‡]+|주\d+\)")
# 뒤로 미룰 문장: 통계·표 (다른 문장이 없을 때만 쓴다)
_STATS = re.compile(r"\d\s*%|\[\d+건\]|\d+\s*/\s*[\d,]+\s*명|\d+례|발현율|인과관계|재심사|시판\s*후\s*조사")
_MIN_SENTENCE_CHARS = 20  # 이보다 짧고 마침표로 끝나지 않으면 소제목("1) 운전 및 기계조작시 주의")으로 본다
_TABLE_NOISE = re.compile(r"[<>≤≥]?[\d.,%()\[\]/명건\s~-]*|흔하게|드물게|때때로|매우\s*흔하게|흔치\s*않음|빈도\s*불명")
# 화면용으로 자를 때 가운데 둘 단어
_DRIVING_WORD = re.compile(f"운전|기계\\s*조작|{_DROWSY_WORD.pattern}|{_DIZZY_WORD.pattern}")
# 원문에 섞여 들어온 편집기 데이터 (예: {"cp":"0000…","ch":[{"t":"호흡 곤란"}]})
_MARKUP = re.compile(r'[{\[]"|"[}\]]|":\s*[{\["]')
# 약 분류(dw_code_broad) → 먼저 보여 줄 문장 종류 (운전주의 API의 relevant_warnings와 같은 순서)
CODE_TYPE = {
    "DW-01": DrivingWarningType.AVOID_DRIVING,
    "DW-02": DrivingWarningType.DROWSINESS,
    "DW-03": DrivingWarningType.DIZZINESS_VISION,
}
MAX_DRIVING_SENTENCES = 2
MAX_HIGHLIGHT_CHARS = 150  # 이보다 긴 부작용 나열 문장은 운전 관련 항목 주변만 보여 준다
HIGHLIGHT_WINDOW = 2  # 쉼표로 나뉜 항목 앞뒤 몇 개까지
DRIVING_SCORE = 100.0
# 원문 중에는 마침표 뒤에 띄어쓰기가 없는 곳이 있다 ("상의하십시오.정해진 용법…")
_GLUED_END = re.compile(r"(?<=[다요오]\.)(?=\S)")
_LIST_SPLIT = re.compile(r"[,，]\s*(?![^()]*\))")  # 괄호 안 쉼표에서는 나누지 않는다


def _driving_sentences(text: str) -> list[str]:
    """원문 → 문장. 붙어 있는 문장을 더 나누고, 원문에 섞여 들어온 편집기 데이터(JSON 조각)는 그 앞까지만 쓴다."""
    parts = (part.strip() for s in split_sentences(text) for part in _GLUED_END.split(s))
    cut = (p[: m.start()].rstrip(' "') if (m := _MARKUP.search(p)) else p for p in parts)
    return [p for p in cut if p]


def _is_driving(text: str) -> bool:
    return bool(_DRIVING_TEXT.search(text))


def _word_type(text: str) -> DrivingWarningType | None:
    """단어만 보고 고른 종류 (문장 길이·문맥은 보지 않음).

    운전·기계 조작 문장은 운전주의 API 기준(회피 → 졸음 → 그 밖의 운전 주의는 집중 주의),
    그 밖의 문장은 졸음 → 어지러움·시야 단어로."""
    if _is_driving(text):
        wtype = classify_driving_sentence(text)
        if wtype is not None:
            return wtype
        if _DRIVE_MORE.search(text) and not is_heading(text) and not is_no_effect(text):
            if _AVOID_MORE.search(text):
                return DrivingWarningType.AVOID_DRIVING
            return DrivingWarningType.DROWSINESS if _DROWSY_WORD.search(text) else DrivingWarningType.DIZZINESS_VISION
    if _DROWSY_WORD.search(text):
        return DrivingWarningType.DROWSINESS
    if _DIZZY_WORD.search(text) or (_HYPOTENSION_EVENT.search(text) and not _PATIENT_GROUP.search(text)):
        return DrivingWarningType.DIZZINESS_VISION
    return None


def _not_caution(sentence: str) -> bool:
    """운전 근거로 보여 주지 않을 문장 (영향 없음·연구 안 됨 등).

    운전주의 API가 운전 문장으로 본 것은 그 판단을 따른다: "…연구되지 않았으나 어지러움이 나타날 수 있으므로
    운전 시 주의해야 한다"는 뒤쪽이 주의 문장이라 보여 준다 (classify_driving_sentence)."""
    if _NOT_DRIVING_CONTEXT.search(sentence):
        return True
    if _is_driving(sentence) and classify_driving_sentence(sentence) is not None:
        return False
    if _NEWBORN.search(sentence) and not _is_driving(sentence):
        return True
    return bool(_NOT_CAUTION.search(sentence)) or (_is_driving(sentence) and is_no_effect(sentence))


def caution_type(sentence: str) -> DrivingWarningType | None:
    """화면에 운전주의 근거로 보여 줄 만한 문장이면 그 종류, 아니면 None.

    소제목처럼 짧은 문장, 영향이 없다는 문장은 빼고, 과량투여·쇽 같은 다른 상황 문장은 운전 문장이 아니면 뺀다."""
    wtype = _word_type(sentence)
    driving = _is_driving(sentence)
    short = len(sentence) < _MIN_SENTENCE_CHARS and not sentence.endswith(".")
    heading = short and (driving or not _LIST_LINE.search(sentence))
    if heading or _not_caution(sentence):
        return None  # 소제목("1) 운전 및 기계조작시 주의")이거나 영향이 없다는 문장
    if not driving:
        related = [c for c in _CLAUSE_SPLIT.split(sentence) if _word_type(c)] or [sentence]
        if any(_OTHER_SITUATION.search(c) for c in related):
            return None
    return wtype


def _covered(sentence: str) -> list[DrivingWarningType]:
    """문장에 나온 종류 전부 (예: '졸음이 오므로 운전하지 마십시오' → 운전 회피, 졸음)."""
    found = [t for t in [_word_type(sentence)] if t]
    found += [DrivingWarningType.DROWSINESS] if _DROWSY_WORD.search(sentence) else []
    found += [DrivingWarningType.DIZZINESS_VISION] if _DIZZY_WORD.search(sentence) else []
    return found


def _is_low_rank(sentence: str) -> bool:
    return "|" in sentence or bool(_STATS.search(sentence))


def _table_row(sentence: str) -> str:
    """표 한 줄("신경계 | 두통, 어지러움 | 1.2%")에서 숫자·빈도 칸을 빼고 '첫 칸: 관련 칸'으로."""
    cells = [_FOOTNOTE.sub("", c).strip() for c in sentence.split("|")]
    words = [c for c in cells if c and not _TABLE_NOISE.fullmatch(c)]
    if not words:
        return ""
    hits = [c for c in words[1:] if _word_type(c)]
    if not hits:  # 첫 칸만 관련 단어면 그 칸 (예: "어지러움* | 15 (2.1%)" → "어지러움")
        return words[0] if _word_type(words[0]) else ""
    return f"{words[0]}: {', '.join(hits)}"


def _clip(text: str) -> str:
    """MAX_HIGHLIGHT_CHARS를 넘으면 운전 관련 단어를 가운데 두고 글자 수로 자른다."""
    if len(text) <= MAX_HIGHLIGHT_CHARS:
        return text
    m = _DRIVING_WORD.search(text)
    center = m.start() if m else 0
    lo = max(0, min(center - MAX_HIGHLIGHT_CHARS // 2, len(text) - MAX_HIGHLIGHT_CHARS))
    hi = lo + MAX_HIGHLIGHT_CHARS
    return ("…" if lo > 0 else "") + text[lo:hi].strip() + ("…" if hi < len(text) else "")


def highlight(sentence: str) -> str:
    """긴 문장에서 운전 관련 부분만 남긴다 (원문 조각 그대로, 잘린 곳은 '…').

    표 줄은 관련 칸만, 나열 문장은 운전 관련 항목 앞뒤 항목만(괄호 안 쉼표에서는 자르지 않음),
    그래도 길거나 나열이 아니면 글자 수로 자른다."""
    if "|" in sentence:
        sentence = _table_row(sentence) or sentence
    if len(sentence) <= MAX_HIGHLIGHT_CHARS:
        return sentence
    items = _LIST_SPLIT.split(sentence)
    hit = next((i for i, item in enumerate(items) if _word_type(item)), None)
    if hit is None or len(items) == 1:
        return _clip(sentence)
    lo, hi = max(0, hit - HIGHLIGHT_WINDOW), min(len(items), hit + HIGHLIGHT_WINDOW + 1)
    part = _clip(", ".join(items[lo:hi]))
    head = "…" if lo > 0 and not part.startswith("…") else ""
    tail = "…" if hi < len(items) and not part.endswith("…") else ""
    return head + part + tail


def _same(a: str, b: str) -> bool:
    """띄어쓰기만 다르거나 한쪽이 다른 쪽에 들어 있으면 같은 문장으로 본다."""
    a, b = re.sub(r"\s+", "", a), re.sub(r"\s+", "", b)
    return a in b or b in a


def _candidate_type(sentence: str, *, stored: bool) -> DrivingWarningType | None:
    """후보 문장의 종류 (보여 줄 문장이 아니면 None).

    저장된 문장(drug_driving_warnings)은 운전주의 API가 이미 고른 것이라 영향이 없다는 문장만 거른다."""
    if stored:
        if not sentence or _not_caution(sentence):
            return None
        return caution_type(sentence) or DrivingWarningType.DIZZINESS_VISION
    return caution_type(sentence)


def driving_cautions(bundle: dict[str, Any]) -> DrivingCaution | None:
    """운전주의 약의 운전 관련 원문 문장.

    대상과 이름: 운전주의 분류(dw_code_broad)가 DW-01~03인 약. 결과 화면(운전주의 API)과 같은 등급을 쓴다.
    문장: DB에 저장된 운전주의 문장(drug_driving_warnings) → WARNING·CAUTION·SIDE_EFFECT 원문 문장 중
    caution_type으로 고른 것. 결과 화면(relevant_warnings)처럼 운전·기계 조작 문장 → 약 분류와 같은 종류 순으로
    쓰고, 둘 다 없을 때만 다른 문장을 쓴다. 표·통계 문장은 뒤로 미룬다.
    두 번째 문장은 첫 문장에 없던 종류일 때만 붙인다 (최대 2개).
    근거(evidence)에는 원문 문장 전체를, 화면용 sentences에는 관련 부분만(highlight) 둔다.
    대상인데 문장을 못 찾으면 문장 없이 이름만 돌려준다."""
    code = (bundle.get("driving") or {}).get("code_broad") or "DW-04"
    code_type = CODE_TYPE.get(code)
    if code_type is None:
        return None
    label = DRIVING_LABELS.get(code, "")
    text_ids: dict[str, int] = {sec: t["text_id"] for sec, t in bundle.get("texts", {}).items() if t.get("text_id")}
    found: list[Evidence] = []

    def add(section: str, text: str) -> None:
        found.append(
            Evidence(
                item_seq=bundle["item_seq"],
                item_name=bundle["item_name"],
                section=section,
                text=text,
                score=DRIVING_SCORE,
                text_id=text_ids.get(section),
            )
        )

    stored = [
        (w.get("section") or "CAUTION", (w.get("text") or "").strip())
        for w in (bundle.get("driving") or {}).get("warnings") or []
    ]
    texts = raw_texts(bundle)
    found_in_text = [
        (sec, sentence) for sec in DRIVING_SECTIONS for sentence in _driving_sentences(texts.get(sec) or "")
    ]
    candidates = []  # (정렬 키, 섹션, 문장, 종류, 우선 문장인지): 운전 문장 → 같은 종류 → 저장된 문장 → 표·통계는 뒤로
    for i, (sec, sentence) in enumerate(stored + found_in_text):
        wtype = _candidate_type(sentence, stored=i < len(stored))
        if wtype is None:
            continue
        same, driving = wtype == code_type, _is_driving(sentence)
        low = _is_low_rank(sentence) or bool(_DANGLING.search(sentence))
        key = (not driving, not same, i >= len(stored), low, i)
        candidates.append((key, sec, sentence, wtype, same or driving))
    # 약 분류와 같은 종류나 운전 문장이 있으면 그것만 (결과 화면과 같은 근거), 없으면 다른 문장도
    if any(c[4] for c in candidates):
        candidates = [c for c in candidates if c[4]]
    shown: list[DrivingWarningType] = []  # 이미 보여 준 문장에 나온 종류
    for _, sec, sentence, wtype, _ in sorted(candidates, key=lambda c: c[0]):
        if len(found) >= MAX_DRIVING_SENTENCES:
            break
        # 두 번째 문장은 첫 문장에 없던 종류를 새로 보여 줄 때만 (같은 말 반복 방지)
        if wtype in shown or any(_same(sentence, e.text) for e in found):
            continue
        add(sec, sentence)
        shown += _covered(sentence)
    return DrivingCaution(
        item_seq=bundle["item_seq"],
        item_name=bundle["item_name"],
        driving_class=code,
        driving_label=label,
        sentences=[highlight(e.text) for e in found],
        evidence=found,
    )


def caution_card(cautions: list[DrivingCaution], guide: str) -> dict[str, Any] | None:
    """운전 질문 답변의 강조 카드 (프론트 cautionCard 형식). 원문 문장이 있는 약이 없으면 None."""
    with_text = [c for c in cautions if c.sentences]
    if not with_text:
        return None
    names = ", ".join(f"{c.item_name.split('(')[0]}({c.driving_label})" for c in with_text)
    return {
        "title": f"운전 전에 확인하세요: {names}",
        "guide": guide,
        "original": [{"item_name": c.item_name, "text": e.text} for c in with_text for e in c.evidence],
        "source_label": SOURCE_NAME,
        "original_caption": "식약처 허가정보 원문을 그대로 옮겼어요. 운전 가능 여부는 의사·약사와 확인하세요.",
    }


def driving_caution_lines(cautions: list[DrivingCaution]) -> list[str]:
    """답변의 결론·행동 안내 뒤에 둘 줄: '[운전주의] 약 이름: 원문 문장' (문장이 없으면 분류 이름)."""
    return [f"[운전주의] {c.item_name}: {' '.join(c.sentences) or c.driving_label}" for c in cautions]
