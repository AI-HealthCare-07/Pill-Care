"""이름 엔진(ocr_yejin)이 제품을 못 찾은 포장 사진의 약 후보 찾기.

포장 사진에만 쓴다. 아래 순서로 찾고, 앞에서 찾으면 뒤는 하지 않는다.

1. 바코드: 사진 글자에 찍힌 표준코드(880으로 시작하는 13자리, GS1 '(01)0880…' 포함)를 drug_barcodes에서 찾는다.
   코드가 DB와 일치하면 제품이 정해지므로 점수 1.0·함량 일치로 넘겨 자동 확정될 수 있다.
2. 이름 복원: 제품명이 여러 줄로 나뉘었거나(예: '질 / 오엔지 / 연질캡슐') 한두 글자 깨진 경우(예: '베타버 이트 연고'),
   또는 앞부분만 읽힌 경우를 DB 제품명의 고유 부분(상표명)으로 다시 찾는다. 항상 사용자 확인.
3. 성분표 매칭: 제품명이 없는 면(원료약품·효능·용법·저장방법)의 유효성분·효능·용법 문장·함량·제형·업체명으로
   일치율이 높은 제품을 고른다. 같은 성분 복제약을 하나로 좁히지 못하는 경우가 많아 항상 사용자 확인.

데이터: drugs(제품명·업체·제형·전문/일반), drug_ingredients(성분명·함량), drug_texts(효능·용법),
drug_barcodes(표준코드). 모두 scripts/load_preprocessed.py·scripts/load_barcodes.py로 적재한 새봄 님 전처리 결과다.
"""

import asyncio
import bisect
import difflib
import os
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from app.core import default_logger
from app.models.drugs import Drug, DrugBarcode, DrugIngredient, DrugLabel, DrugText, TextSection
from app.services.ocr_engine import product_index

MODEL = "TEXT_MATCH_V2"
BARCODE_MODEL = "BARCODE_V1"
MATCH_TYPE = "text_similarity_unconfirmed"
RESCUE_TYPE = "name_rescue_unconfirmed"
BARCODE_TYPE = "barcode_exact"
MAX_SCORE = 0.95  # 바코드 외에는 자동 확정되지 않게 (engine_match는 점수 1.0 이상 + 함량 일치만 자동 연결)
MAX_CANDIDATES = 5
CAUTION_CHARS = 1500  # 주의사항은 앞부분만 색인 (전체를 담으면 메모리가 크다)
_UNIT_WORDS = {"밀리그램", "밀리그람", "마이크로그램", "그램", "밀리리터"}
# 긴 것부터 (서방정이 정보다 먼저). 이용액(귀)·점비액(코)·점안액(눈)은 같은 성분이라도 다른 제품이다
FORMS = sorted(
    (
        "구강붕해필름 구강용해필름 필름코팅정 필름 서방정 서방캡슐 장용정 구강붕해정 츄어블정 질연질캡슐 연질캡슐 "
        "경질캡슐 캡슐 시럽 현탁액 점안현탁액 점안액 점안겔 안연고 이용액 점이액 점비액 나잘스프레이 스프레이 크림 연고 "
        "로션 겔 외용액 질정 질좌제 좌제 패치 주사 산 액 정"
    ).split(),
    key=len,
    reverse=True,
)
_HEADERS = [
    ("eff", r"효\s*능\s*[·.,ㆍ\s]*\s*효\s*과"),
    ("dos", r"용\s*법\s*[·.,ㆍ\s]*\s*용\s*량"),
    ("pre", r"사용상의?\s*주의\s*사항|주의\s*사항"),
    ("store", r"저\s*장\s*방\s*법|보\s*관\s*방\s*법"),
    ("look", r"성\s*상"),
    ("ing", r"원료\s*약품|유효\s*성분"),
    ("comp", r"제조\s*의뢰\s*자|제조\s*자|제조\s*원|판매\s*원|수입\s*자|본\s*사|공\s*장"),
]
# 성분표 매칭 가중치 (실사진 검수에서 1순위 85%였던 설정). 같은 성분 복제약은 성상·제조자·총량·저장방법으로 갈린다
_WEIGHTS = {
    "form": 0.10,
    "amt": 0.20,
    "comp": 0.25,
    "app": 0.15,
    "total": 0.10,
    "sto": 0.08,
    "eff": 0.08,
    "dos": 0.08,
    "type": 0.03,
    "ingset": 0.10,
}
_EXCIPIENT = re.compile(r"첨가제[^【\[■]{0,200}?(?=유효\s*성분|【|\[|■|$)", re.S)
_EN_SUFFIX = re.compile(r"(korea|ltd|co|inc|corp|pharmaceuticals?|pharma|limited)$")
_COMPANY_SUFFIX = re.compile(
    r"(제약|약품|바이오|파마|양행|신약|팜|메디칼|헬스케어|코리아|생명과학|바이오텍|바이오파마)$"
)
# 이름 복원에서 상표명으로 보지 않을 말 (포장에 흔히 찍히는 글자)
_NOT_BRAND = {
    "제약주",
    "주식회사",
    "서방",
    "약품",
    "제약",
    "생명과학",
    "연구중심",
    "제약기업",
    "의약품",
    "사용기한",
    "제조번호",
}
_BARCODE = re.compile(r"(?<!\d)0?(880\d{10})(?!\d)")


def _nz(text: str | None) -> str:
    return re.sub(r"[^가-힣A-Za-z0-9%.]", "", text or "").lower()


def _grams(text: str, n: int = 3) -> set[str]:
    return {text[i : i + n] for i in range(len(text) - n + 1)}


def _company(name: str | None) -> str:
    return _nz(re.sub(r"\(주\)|주식회사|㈜", "", name or ""))


def ingredients_of(name: str) -> list[str]:
    """제품명 괄호 속 성분명 (예: '자이데나정200밀리그램(유데나필)' → ['유데나필']). 성분 행이 없는 제품에 쓴다."""
    out: list[str] = []
    for group in re.findall(r"\(([^()]*(?:\([^()]*\))?[^()]*)\)", name):
        group = re.sub(r"\(.*?\)", "", group)
        if "수출명" in group or "1회용" in group:
            continue
        for part in re.split(r"[·,/+]", group):
            word = re.sub(r"[\s\d.%]", "", part)
            if re.fullmatch(r"[가-힣]{3,}", word) and word not in _UNIT_WORDS:
                out.append(word)
    return out


def form_of(name: str) -> str:
    base = re.sub(r"\(.*", "", name.replace(" ", ""))
    base = re.sub(r"[\d.,/]+(밀리그램|밀리그람|mg|그램|g|%|마이크로그램|mcg)?", "", base)
    return next((f for f in FORMS if f in base), "")


def observed_forms(text: str) -> set[str]:
    """사진 글자에 나온 제형 단어. 긴 것을 먼저 잡고 그 자리는 지워서 '서방정' 안의 '정'은 따로 세지 않는다."""
    compact = re.sub(r"\s", "", text)
    found: set[str] = set()
    for f in FORMS:
        if len(f) >= 2 and f in compact:
            found.add(f)
            compact = compact.replace(f, "|")
    if re.search(r"\d+정|정제|[가-힣a-zA-Z]정(?![가-힣])", compact):  # 28정, 정제, 야즈 정
        found.add("정")
    return found


def form_score(form: str, seen: set[str]) -> float | None:
    """제품 제형이 사진 제형과 맞으면 1, 사진에 더 구체적인 제형(서방정·이용액 등)이 따로 있으면 0."""
    if not form or not seen:
        return None
    if form in seen:
        return 1.0
    return 0.0


def ean13_ok(code: str) -> bool:
    """EAN-13 체크 숫자 검사. OCR이 숫자 하나를 잘못 읽으면 대부분 여기서 걸러진다."""
    if len(code) != 13 or not code.isdigit():
        return False
    total = sum(int(c) * (3 if i % 2 else 1) for i, c in enumerate(code[:12]))
    return (10 - total % 10) % 10 == int(code[12])


def barcodes_in(text: str) -> list[str]:
    """사진 글자 속 13자리 표준코드 (공백·하이픈 무시, GS1 14자리 '0880…'은 앞 0을 뗀다). 체크 숫자가 맞는 것만."""
    compact = re.sub(r"[\s\-]", "", text)
    return list(dict.fromkeys(m.group(1) for m in _BARCODE.finditer(compact) if ean13_ok(m.group(1))))


def sections(text: str) -> dict[str, str]:
    """사진 글자를 머리말(효능·효과, 용법·용량, 저장방법, 원료약품 등) 기준으로 나눈다."""
    marks = sorted((m.start(), m.end(), key) for key, pattern in _HEADERS for m in re.finditer(pattern, text))
    out: dict[str, str] = defaultdict(str)
    for i, (_, end, key) in enumerate(marks):
        nxt = marks[i + 1][0] if i + 1 < len(marks) else len(text)
        out[key] += " " + re.sub(r"^[\s:：\-·】\]【\[■]+|[\s:：\-·】\]【\[■]+$", "", text[end:nxt])
    return dict(out)


def _strength_of(amount: Decimal | None, unit: str | None) -> str | None:
    if amount is None or not unit:
        return None
    u = unit.lower().replace("밀리그램", "mg").replace("그램", "g")
    v = Decimal(amount)
    if u == "g":
        v, u = v * 1000, "mg"
    elif u in ("mcg", "μg", "ug"):
        v, u = v / 1000, "mg"
    if u not in ("mg", "%"):
        return None
    return f"{v.normalize():f}{u}"


def _prefix_len(brand: str, lines: list[str]) -> int:
    """줄 속 단어 시작 위치에서 상표명 앞부분과 같은 글자 수 (4글자 이상, 또는 마지막 한 글자만 빠진 3글자)."""
    best = 0
    for line in lines:
        for k in range(len(line)):
            if line[k] == brand[0] and (k == 0 or not re.match("[가-힣]", line[k - 1])):
                p = len(os.path.commonprefix([brand, line[k:]]))
                if p >= 4 or (p == 3 and p == len(brand) - 1):
                    best = max(best, p)
    return best


def _near(brand: str, tokens: set[str], form_seen: bool) -> float:
    """한두 글자 깨진 상표명의 유사도 (없으면 0). 두 글자 상표명은 첫 글자와 제형이 맞아야 한다."""
    for t in tokens:
        if abs(len(t) - len(brand)) > 1:
            continue
        r = difflib.SequenceMatcher(None, brand, t).ratio()
        if (len(brand) >= 3 and r >= 0.66) or (len(brand) == 2 and r >= 0.5 and t[0] == brand[0] and form_seen):
            return r
    return 0.0


@dataclass
class _Doc:
    item_seq: str
    name: str
    prescription: bool | None
    permit_status: str
    company: str  # 허가 업체 (정규화)
    form: str
    ingredients: list[str]
    strengths: set[str]  # 제품명 함량 (없으면 성분이 하나일 때 그 함량)
    efficacy: str
    dosage: str
    caution: str = ""  # 사용상의 주의사항 앞부분 (성분·효능 면이 없고 주의사항만 찍힌 사진용)
    amounts: set[str] = field(default_factory=set)  # 성분별 함량 전체
    companies: set[str] = field(default_factory=set)  # 허가 업체 + 위탁 제조자
    company_en: str = ""
    english: str = ""  # 영문 제품명 첫 단어
    total: set[str] = field(default_factory=set)  # 총량
    appearance: str = ""
    storage: str = ""


def _brand(doc: _Doc, company_stems: set[str], ingredient_words: list[str]) -> list[str]:
    """이름 복원용 상표명: 괄호·함량·제형·성분명·업체명을 뺀 제품명 앞부분 (예: 오엔지질연질캡슐 → 오엔지질, 오엔지)."""
    b = re.sub(r"\(.*", "", doc.name).replace(" ", "")
    b = re.sub(r"[\d.,/]+(밀리그램|밀리그람|mg|그램|g|%|마이크로그램|mcg)?", "", b)
    if doc.form and doc.form in b:
        b = b[: b.index(doc.form)]
    for g in sorted({_nz(x) for x in doc.ingredients}, key=len, reverse=True):
        if len(g) >= 3:
            b = b.replace(g, "")
    b = _nz(b)
    stem = _COMPANY_SUFFIX.sub("", doc.company)
    if len(stem) >= 2 and b.startswith(stem):
        b = b[len(stem) :]
    if not re.fullmatch(r"[가-힣]{2,}", b):
        return []
    out = [b]
    if b.endswith("질") and len(b) >= 4:  # 질정·질연질캡슐
        out.append(b[:-1])

    def generic(c: str) -> bool:  # 업체명·성분명 조각이면 상표명이 아님
        if c in _NOT_BRAND:
            return True
        if any(
            c.startswith(s)
            or s.startswith(c)
            or (len(s) >= 3 and s in c)
            or (len(c) >= 3 and c in s)
            or len(os.path.commonprefix([c, s])) >= 3  # 테라젠이텍스 → 테라젠주
            for s in company_stems
        ):
            return True
        return any(g in c or (len(c) >= 3 and c in g) for g in ingredient_words)

    return [c for c in out if not generic(c)]


def _cover(ref: str, src: str) -> float | None:
    """DB 값(성상·저장방법) 글자 3개 단위 중 사진 글자에 있는 비율. 너무 짧은 값은 None."""
    g = _grams(ref)
    return len(g & _grams(src)) / len(g) if len(g) >= 4 else None


def _contain(src: set[str], ref: str) -> float:
    """사진 문장(글자 3개 단위) 중 DB 원문에 있는 비율."""
    return len(src & _grams(ref)) / len(src) if src else 0.0


def _label_parts(doc: _Doc, nt: str, strengths: set[str], storage: str) -> dict[str, float]:
    """표기 정보 일치율: 성상(글자), 총량(함량 표기), 저장방법(사진의 저장방법 구간)."""
    parts: dict[str, float] = {}
    if doc.appearance:
        v = _cover(doc.appearance, nt)
        if v is not None:
            parts["app"] = v
    if doc.total:
        parts["total"] = 1.0 if doc.total & strengths else 0.0
    if storage and doc.storage:
        v = _cover(doc.storage, storage)
        if v is not None:
            parts["sto"] = v
    return parts


def _index_names(
    i: int,
    doc: _Doc,
    by_ing: dict[str, list[int]],
    by_eng: dict[str, list[int]],
    comp_words: set[str],
    en_comp: dict[str, set[str]],
) -> None:
    """제품 하나의 성분명·영문 제품명·업체명을 색인에 넣는다."""
    for word in {_nz(w) for w in doc.ingredients}:
        if len(word) >= 3 and re.search("[가-힣]", word):
            by_ing[word].append(i)
    if len(doc.english) >= 5:
        by_eng[doc.english].append(i)
    comp_words |= doc.companies
    if len(doc.company_en) >= 8:
        comp_words.add(doc.company_en)
    e = doc.company_en
    for _ in range(3):
        e = _EN_SUFFIX.sub("", e)
    if 3 <= len(e) < 8 and e.isascii() and doc.company:
        en_comp[e] |= doc.companies | {doc.company}


@dataclass
class TextIndex:
    docs: list[_Doc]
    by_ingredient: dict[str, list[int]] = field(default_factory=dict)
    vocab: list[str] = field(default_factory=list)
    related: dict[str, tuple[str, ...]] = field(default_factory=dict)
    by_english: dict[str, list[int]] = field(default_factory=dict)
    companies: list[str] = field(default_factory=list)
    english_companies: dict[str, set[str]] = field(default_factory=dict)
    by_brand: dict[str, list[int]] = field(default_factory=dict)
    brands: list[str] = field(default_factory=list)
    brand_of: list[list[str]] = field(default_factory=list)
    ingredient_re: re.Pattern[str] | None = None
    big: str = ""
    starts: list[int] = field(default_factory=list)
    owner: list[int] = field(default_factory=list)

    def __post_init__(self) -> None:
        by_ing: dict[str, list[int]] = defaultdict(list)
        by_eng: dict[str, list[int]] = defaultdict(list)
        comp_words: set[str] = set()
        en_comp: dict[str, set[str]] = defaultdict(set)
        parts: list[str] = []
        pos = 0
        for i, doc in enumerate(self.docs):
            _index_names(i, doc, by_ing, by_eng, comp_words, en_comp)
            for text in (doc.efficacy, doc.dosage, doc.caution):
                t = _nz(text)
                if t:
                    self.starts.append(pos)
                    self.owner.append(i)
                    parts.append(t)
                    pos += len(t) + 1
        self.by_ingredient = dict(by_ing)
        self.vocab = sorted(by_ing, key=len, reverse=True)
        # 같은 성분의 염 차이(메트포르민 ↔ 메트포르민염산염)는 함께 후보로
        self.related = {
            g: tuple([h for h in self.vocab if len(h) >= 4 and (g in h or h in g)][:30]) if len(g) >= 4 else (g,)
            for g in self.vocab
        }
        self.by_english = dict(by_eng)
        self.companies = sorted(
            (c for c in comp_words if (re.search("[가-힣]", c) and len(c) >= 3) or len(c) >= 8), key=len, reverse=True
        )
        self.english_companies = dict(en_comp)
        stems = {_COMPANY_SUFFIX.sub("", d.company) for d in self.docs if d.company}
        stems = {x for x in stems if len(x) >= 2}
        by_brand: dict[str, list[int]] = defaultdict(list)
        for i, doc in enumerate(self.docs):
            names = _brand(doc, stems, self.vocab)
            self.brand_of.append(names)
            for b in names:
                by_brand[b].append(i)
        self.by_brand = dict(by_brand)
        self.brands = sorted(by_brand, key=len, reverse=True)
        if self.vocab:
            self.ingredient_re = re.compile("|".join(map(re.escape, self.vocab)))
        self.big = "\x00".join(parts)

    # ------------------------------------------------------------------ 공통
    def _companies_in(self, text: str) -> list[str]:
        """사진에 찍힌 업체명 (한글 업체·제조자명, 긴 영문 업체명). 긴 것부터 최대 5개."""
        nt = _nz(text)
        return [c for c in self.companies if c in nt][:5]

    def _company_set(self, text: str) -> set[str]:
        """이름 복원용: 한글 업체명 + 짧은 영문 업체명(BAYER·MSD 등)이 가리키는 한글 업체명."""
        found = set(self._companies_in(text))
        low = text.lower()
        for e, names in self.english_companies.items():
            if re.search(r"(?<![a-z])" + re.escape(e) + r"(?![a-z])", low):
                found |= names
        return found

    def _hit(self, i: int, score: float, match_type: str, strengths: set[str], strength_ok: bool) -> dict[str, Any]:
        doc = self.docs[i]
        return {
            "item_seq": doc.item_seq,
            "name": doc.name,
            "score": round(min(score, MAX_SCORE), 4),
            "match_type": match_type,
            "strength_status": "matched" if strength_ok else "unverified",
            "observed_strengths": sorted(strengths)[:5],
            "selection_blocked": False,
            "permit_status": doc.permit_status,
        }

    def _refine(self, i: int, strengths: set[str], forms: set[str]) -> tuple[float, bool]:
        """함량·제형으로 같은 상표의 제품(예: 자이데나 50/75/100mg, 베타베이트 연고/크림) 순위를 조정."""
        doc = self.docs[i]
        bonus, ok = 0.0, False
        if doc.strengths and strengths:
            if doc.strengths <= strengths:
                bonus, ok = 0.15, True
            elif not doc.strengths & strengths:
                bonus = -0.1
        fs = form_score(doc.form, forms)
        if fs is not None:
            bonus += 0.08 if fs else -0.08
        return bonus, ok

    # ------------------------------------------------------------------ 이름 복원
    def rescue(self, text: str, panel: bool = False) -> list[dict[str, Any]]:
        comps = self._company_set(text)
        text = "\n".join(
            self.ingredient_re.sub(" ", _nz(line)) if self.ingredient_re else line for line in text.split("\n")
        )
        nt = _nz(text)
        words = "|".join(_nz(w) for w in re.split(r"\s+", text))
        strengths = set(product_index.strength(nt))
        forms = observed_forms(text)
        hits: dict[int, float] = {}
        # 1) 줄을 이어 붙인 글자에 상표명이 그대로 있는 경우 (단어 시작 위치에서만)
        for b in self.brands:
            if b not in nt or not re.search(r"(^|\||[^가-힣])" + re.escape(b), words):
                continue
            m2 = None
            if len(b) == 2:  # 두 글자는 바로 뒤에 제형이 붙어야 (예: 톨론 점안액)
                m2 = re.search(r"(^|\|)" + re.escape(b) + r"\|?(" + "|".join(FORMS) + ")", words)
                if not m2:
                    continue
            for i in self.by_brand[b]:
                if m2 and self.docs[i].form != m2.group(2):
                    continue
                same = bool(comps) and self.docs[i].company in comps
                hits[i] = max(hits.get(i, 0), 0.55 + 0.05 * min(len(b), 6) + (0.2 if same else 0))
        # 2) 사진의 업체 제품 중 앞부분만 읽혔거나 한두 글자 깨진 상표명
        if comps and not panel:
            self._rescue_same_company(text, comps, forms, hits)
        ranked = []
        for i, sc in hits.items():
            bonus, ok = self._refine(i, strengths, forms)
            ranked.append((sc + bonus - (0.02 if self.docs[i].permit_status != "정상" else 0), ok, i))
        ranked.sort(key=lambda x: -x[0])
        return [self._hit(i, sc, RESCUE_TYPE, strengths, ok) for sc, ok, i in ranked[:MAX_CANDIDATES]]

    def _rescue_same_company(self, text: str, comps: set[str], forms: set[str], hits: dict[int, float]) -> None:
        """사진의 업체 제품 중 앞부분만 읽혔거나(더모타손 → 더모타손엠엘이) 한두 글자 깨진(야르 → 야즈) 상표명."""
        lines = [_nz(line) for line in text.split("\n")]
        tokens = {t for line in lines for t in re.findall(r"[가-힣]{2,6}", line)}
        for i, doc in enumerate(self.docs):
            if i in hits or doc.company not in comps or not self.brand_of[i]:
                continue
            b = self.brand_of[i][0]
            pre = _prefix_len(b, lines)
            if pre and pre < len(b) and pre >= len(b) * 0.5:
                hits[i] = 0.6 + 0.03 * pre
            elif len(b) <= 5:
                r = _near(b, tokens, doc.form in forms)
                if r:
                    hits[i] = max(hits.get(i, 0), 0.45 + 0.2 * r)

    # ------------------------------------------------------------------ 성분표 매칭
    def _retrieve(self, segment: str, limit: int = 60, size: int = 8, step: int = 4) -> list[int]:
        """효능·용법·주의사항 문장 조각(8글자)이 허가 원문에 나오는 제품. 너무 흔한 조각(300개 제품 이상)은 무시."""
        s = _nz(segment)
        chunks = list(dict.fromkeys(s[i : i + size] for i in range(0, max(0, len(s) - size + 1), step)))[:150]
        votes: Counter[int] = Counter()
        for chunk in chunks:
            if re.fullmatch(r"[\d.%a-z]+", chunk):
                continue
            found: set[int] = set()
            pos = self.big.find(chunk)
            while pos != -1 and len(found) < 300:
                found.add(self.owner[bisect.bisect_right(self.starts, pos) - 1])
                pos = self.big.find(chunk, pos + 1)
            if len(found) < 300:
                votes.update(found)
        need = max(2, len(chunks) // 15)
        return [i for i, v in votes.most_common(limit) if v >= need]

    def _active_ingredients(self, text: str) -> list[str]:
        """사진 글자 속 유효성분 (첨가제 목록 구간은 빼고, 긴 이름부터 최대 4개)."""
        active = _nz(text)
        for zone in sorted({m.group(0) for m in _EXCIPIENT.finditer(text)}, key=len, reverse=True):
            active = active.replace(_nz(zone), "")
        found: list[str] = []
        for word in self.vocab:
            if word in active and not any(word in f for f in found):
                found.append(word)
                if len(found) >= 4:
                    break
        return found

    def _candidates(self, text: str, secs: dict[str, str]) -> tuple[set[int], list[str], str]:
        """유효성분 → 영문 제품명 → 효능·용법·주의사항 문장 순서로 후보 제품을 모은다."""
        found = self._active_ingredients(text)
        cands: set[int] = set()
        for word in found:
            for g in self.related.get(word, (word,)):
                cands |= set(self.by_ingredient[g])
        if cands:
            return cands, found, "ingredient"
        for w in {w.lower() for w in re.findall(r"[A-Za-z]{5,}", text)}:
            cands |= set(self.by_english.get(w, []))
        if cands:
            return cands, found, "english"
        body = " ".join(secs.get(k, "") for k in ("eff", "dos", "pre"))
        if len(_nz(body)) >= 20:
            cands = set(self._retrieve(body))
        return cands, found, "text" if cands else "none"

    def _score(self, i: int, ctx: dict[str, Any]) -> float:
        doc, nt, strengths = self.docs[i], ctx["nt"], ctx["strengths"]
        parts: dict[str, float] = {}
        if doc.form:
            tablet = doc.form == "정" and re.search(r"\d+정|정제|1정", nt)
            parts["form"] = 1.0 if (doc.form in nt or tablet) else 0.0
        if doc.amounts:
            parts["amt"] = len(doc.amounts & strengths) / len(doc.amounts)
        if ctx["comps"]:
            comps = set(ctx["comps"])
            own = doc.company in comps or bool(doc.company_en and doc.company_en in comps)
            parts["comp"] = 1.0 if own else 0.5 if doc.companies & comps else 0.0
        parts.update(_label_parts(doc, nt, strengths, ctx["storage"]))
        for key, ref in (("eff", doc.efficacy), ("dos", doc.dosage)):
            if len(ctx[key]) >= 8:
                parts[key] = _contain(ctx[key], _nz(ref))
        if ctx["rx"] is not None:
            parts["type"] = 1.0 if doc.prescription is ctx["rx"] else 0.0
        if ctx["found"]:
            mine = [_nz(x) for x in doc.ingredients]
            hit = sum(1 for x in mine if any(f in x or x in f for f in ctx["found"]))
            parts["ingset"] = (
                hit / max(len(mine), 1) * (hit / max(1, min(len(ctx["found"]), len(mine)))) if mine else 0.0
            )
        used = [k for k in _WEIGHTS if k in parts]
        score = sum(_WEIGHTS[k] * parts[k] for k in used) / sum(_WEIGHTS[k] for k in used) if used else 0.0
        return score - (0.02 if doc.permit_status != "정상" else 0)

    def match(self, text: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """사진 글자 → (후보 목록, 근거 요약). 후보는 ocr_yejin.brief()와 같은 모양."""
        secs = sections(text)
        nt = _nz(text)
        cands, found, via = self._candidates(text, secs)
        strengths = set(product_index.strength(nt.replace("밀리그램", "mg")))
        ctx: dict[str, Any] = {
            "nt": nt,
            "found": found,
            "comps": self._companies_in(text),
            "strengths": strengths,
            "storage": _nz(secs.get("store")),
            "eff": _grams(_nz(secs.get("eff"))),
            "dos": _grams(_nz(secs.get("dos"))),
            "rx": True if "전문의약품" in text else False if "일반의약품" in text else None,
        }
        scored = sorted(((self._score(i, ctx), i) for i in cands), key=lambda x: -x[0])
        hits = []
        for sc, i in scored[:MAX_CANDIDATES]:
            doc = self.docs[i]
            ok = bool(doc.amounts) and doc.amounts <= strengths
            hits.append(self._hit(i, sc, MATCH_TYPE, strengths, ok))
        summary = {
            "ingredients": found,
            "companies": ctx["comps"],
            "via": via,
            "candidate_count": len(cands),
            "sections": sorted(secs),
        }
        return hits, summary


def is_panel(text: str) -> bool:
    """성분표·설명 면인지 (머리말이 있고 글자가 충분히 많음)."""
    return (
        bool(re.search(r"원료약품|유효성분|성상|효능|용법|제조의뢰자|제조자|소비자|저장방법", text))
        and len(text.replace("\n", " ")) > 120
    )


@dataclass
class _Cache:
    key: tuple[int, str] | None = None
    index: TextIndex | None = None


_cache = _Cache()
_lock = asyncio.Lock()


def _strengths(text: str | None) -> set[str]:
    return set(product_index.strength(_nz(text).replace("밀리그램", "mg").replace("밀리그람", "mg")))


def make_doc(
    drug: dict[str, Any],
    ingredients: list[tuple[str, str | None]],
    texts: dict[str, str],
    label: dict[str, Any] | None,
) -> _Doc:
    """DB 행(drugs 값, 성분명·함량, 섹션별 원문, drug_labels 값) → 색인용 제품."""
    name = drug["item_name"]
    label = label or {}
    status = drug.get("cancel_status")
    names = [n for n, _ in ingredients] or ingredients_of(name)
    amounts = {s for _, s in ingredients if s}
    from_name = set(product_index.strength(re.sub(r"\(.*", "", name)))
    company = _company(drug.get("entp_name"))
    makers = {_company(m) for m in (label.get("manufacturer") or "").split(",")}
    english = (label.get("english_name") or "").strip()
    return _Doc(
        item_seq=str(drug["item_seq"]),
        name=name,
        prescription=drug.get("is_prescription"),
        permit_status=status if status and "정상" not in status else "정상",
        company=company,
        form=form_of(name),
        ingredients=names,
        strengths=from_name or (amounts if len(amounts) == 1 else set()),
        efficacy=texts.get(TextSection.EFFICACY, ""),
        dosage=texts.get(TextSection.DOSAGE, ""),
        caution=texts.get(TextSection.CAUTION, "")[:CAUTION_CHARS],
        amounts=amounts,
        companies={c for c in {company, *makers} if len(c) >= 2},
        company_en=_company(label.get("company_english"))[:12],
        english=_nz(re.split(r"[\s(]", english)[0]) if english else "",
        total=_strengths(label.get("total_content")),
        appearance=_nz(label.get("appearance")),
        storage=_nz(label.get("storage")),
    )


async def get_index() -> TextIndex:
    """drugs가 바뀌면(개수·최종 수정 시각) 다시 만든다. 원문 전체를 읽으므로 처음 한 번은 수 초 걸린다."""
    count = await Drug.all().count()
    latest = await Drug.all().order_by("-updated_at").limit(1).values_list("updated_at", flat=True)
    labels_n = await DrugLabel.all().count()
    key = (count, f"{latest[0] if latest else None}/{labels_n}")
    async with _lock:
        if _cache.index is not None and _cache.key == key:
            return _cache.index
        drugs = await Drug.all().values("id", "item_seq", "item_name", "is_prescription", "cancel_status", "entp_name")
        texts: dict[int, dict[str, str]] = defaultdict(dict)
        sections_ = [TextSection.EFFICACY, TextSection.DOSAGE, TextSection.CAUTION]
        rows = await DrugText.filter(section__in=sections_).order_by("id").values("drug_id", "section", "raw_text")
        for row in rows:
            texts[row["drug_id"]].setdefault(str(row["section"]), row["raw_text"])
        ings: dict[int, list[tuple[str, str | None]]] = defaultdict(list)
        for row in await DrugIngredient.all().values("drug_id", "ingredient_name", "amount", "unit"):
            ings[row["drug_id"]].append((row["ingredient_name"], _strength_of(row["amount"], row["unit"])))
        labels = {row["item_seq"]: row for row in await DrugLabel.all().values()}

        def build() -> TextIndex:
            docs = [
                make_doc(d, ings.get(d["id"], []), texts.get(d["id"], {}), labels.get(d["item_seq"]))
                for d in drugs
                if d["item_name"]
            ]
            return TextIndex(docs)

        _cache.index = await asyncio.to_thread(build)
        _cache.key = key
        default_logger.info("OCR 텍스트 매칭 색인 준비: 제품 %s개 (표기 정보 %s개)", len(_cache.index.docs), labels_n)
        return _cache.index


def page_text(pages: list[dict[str, Any]]) -> str:
    return "\n".join(p.get("reconstructed_text") or p.get("native_text") or "" for p in pages)


async def barcode_candidates(pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """사진 속 표준코드(체크 숫자 통과)와 일치하는 제품.

    코드가 가리키는 품목이 하나일 때만 점수 1.0·함량 일치(자동 확정 가능)로 돌려준다.
    한 코드에 품목이 여러 개면(drugs에 없는 품목 포함) 모두 1.0 미만으로 낮춰 사용자 확인을 받는다.
    """
    try:
        codes = barcodes_in(page_text(pages))
        if not codes:
            return []
        rows = await DrugBarcode.filter(barcode__in=codes).values("item_seq", "barcode")
        seqs = list(dict.fromkeys(r["item_seq"] for r in rows))
        drugs = {
            d["item_seq"]: d
            for d in await Drug.filter(item_seq__in=seqs).values("item_seq", "item_name", "cancel_status")
        }
        sole = len(seqs) == 1
        hits = []
        for seq in seqs:
            if seq not in drugs:
                continue
            status = drugs[seq]["cancel_status"]
            hits.append(
                {
                    "item_seq": seq,
                    "name": drugs[seq]["item_name"],
                    "score": 1.0 if sole else MAX_SCORE,
                    "match_type": BARCODE_TYPE,
                    "strength_status": "matched" if sole else "unverified",
                    "observed_strengths": [],
                    "selection_blocked": False,
                    "permit_status": status if status and "정상" not in status else "정상",
                    "barcodes": [r["barcode"] for r in rows if r["item_seq"] == seq],
                }
            )
        return hits
    except Exception:
        default_logger.exception("OCR 바코드 조회 실패")
        return []


async def rescue_candidates(pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """줄이 나뉘거나 글자가 깨진 제품명을 상표명으로 다시 찾는다. 실패하면 빈 목록."""
    try:
        text = page_text(pages)
        index = await get_index()
        # 4만여 제품을 훑는 CPU 작업이라 이벤트 루프를 막지 않게 스레드에서
        return await asyncio.to_thread(index.rescue, text, is_panel(text))
    except Exception:
        default_logger.exception("OCR 이름 복원 실패")
        return []


async def text_candidates(pages: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """ocr_yejin.pages_from_payload 결과(복원 글자)로 성분표 매칭 후보 찾기. 실패하면 빈 목록."""
    try:
        index = await get_index()
        return await asyncio.to_thread(index.match, page_text(pages))
    except Exception:
        default_logger.exception("OCR 텍스트 매칭 실패")
        return [], {}
