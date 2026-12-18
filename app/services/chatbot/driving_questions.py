"""AI 상담 화면의 '운전 관련 질문' 버튼 5문항.

1번(감기약 질문)은 고른 약에 졸음을 일으키는 1세대 항히스타민제(클로르페니라민 등)가 들어 있을 때만 보여 준다.
성분은 drug_ingredients(허가정보) → drugs.ingredient_name → 품목명 괄호 순으로 찾는다.
답변 자체는 일반 질문과 같은 챗봇 경로(운전주의 원문 우선)로 만든다.
"""

from typing import Any

from app.models.drugs import Drug, DrugIngredient

# 졸음·집중력 저하로 운전주의 문구가 붙는 1세대(진정성) 항히스타민제. 세티리진·로라타딘 같은 2세대는 넣지 않는다.
# 허가정보 표기가 제각각이라 같은 성분의 다른 철자도 함께 둔다 (예: 독시라민/독실아민, 클로로페니라민).
# 덱스클로르페니라민은 '클로르페니라민'으로, 브롬페니라민 등은 앞의 이름으로 먼저 잡히고 '페니라민'은 마지막에 본다.
SEDATING_ANTIHISTAMINES: tuple[str, ...] = (
    "클로르페니라민",
    "클로로페니라민",
    "디펜히드라민",
    "독시라민",
    "독실아민",
    "브롬페니라민",
    "트리프롤리딘",
    "카르비녹사민",
    "시프로헵타딘",
    "히드록시진",
    "메퀴타진",
    "클레마스틴",
    "디멘히드리네이트",
    "메클리진",
    "케토티펜",
    "옥사토마이드",
    "피릴라민",
    "페니라민",
)

# 먹는 약이 아닌 제형(눈·코·피부에 쓰는 약, 주사 등)은 몸 전체 졸음이 거의 없어 감기약 질문을 붙이지 않는다.
# 제형(dosage_form)이 비어 있는 약도 있어 품목명에서도 같은 말을 찾는다.
NON_ORAL_WORDS: tuple[str, ...] = (
    "점안",
    "점비",
    "점이",
    "크림",
    "연고",
    "겔",
    "로션",
    "패치",
    "패취",
    "에어로솔",
    "스프레이",
    "분무",
    "외용",
    "좌제",
    "좌약",
    "주사",
    "가스",
    "흡입",
)

DRIVING_QUESTIONS: list[dict[str, Any]] = [
    {"question_id": "DQ1", "question_text": "이 감기약 먹고 운전해도 돼요?", "needs_antihistamine": True},
    {"question_id": "DQ2", "question_text": "오늘 처방받은 약 중에 운전하면 안 되는 약 있어요?"},
    {"question_id": "DQ3", "question_text": "이 약 먹고 30분 뒤에 장거리 운전 예정인데 괜찮을까요?"},
    {"question_id": "DQ4", "question_text": "혈압약 먹으면 어지럽다던데 출퇴근 운전 괜찮나요?"},
    {"question_id": "DQ5", "question_text": "코감기약이랑 수면유도제를 같이 먹었는데 내일 아침에 운전해도 돼요?"},
]


def sedating_antihistamine(text: str | None) -> str | None:
    """성분 글자에 1세대 항히스타민제가 있으면 그 성분 이름을 돌려준다."""
    if not text:
        return None
    return next((name for name in SEDATING_ANTIHISTAMINES if name in text), None)


def is_non_oral(dosage_form: str | None, item_name: str) -> bool:
    text = f"{dosage_form or ''} {item_name}"
    return any(word in text for word in NON_ORAL_WORDS)


def _short_name(item_name: str) -> str:
    return item_name.split("(", 1)[0].strip() or item_name


async def find_antihistamine(item_seqs: list[str]) -> tuple[str, str] | None:
    """고른 약 중 첫 번째로 항히스타민제가 든 약의 (짧은 약 이름, 성분 이름)."""
    if not item_seqs:
        return None
    drugs = await Drug.filter(item_seq__in=item_seqs).values(
        "id", "item_seq", "item_name", "ingredient_name", "dosage_form"
    )
    rows = await DrugIngredient.filter(drug_id__in=[d["id"] for d in drugs]).values("drug_id", "ingredient_name")
    ingredients: dict[int, list[str]] = {}
    for row in rows:
        ingredients.setdefault(row["drug_id"], []).append(row["ingredient_name"])
    by_seq = {d["item_seq"]: d for d in drugs}
    for seq in dict.fromkeys(item_seqs):  # 고른 순서대로
        drug = by_seq.get(seq)
        if drug is None or is_non_oral(drug["dosage_form"], drug["item_name"]):
            continue
        texts = [*ingredients.get(drug["id"], []), drug["ingredient_name"], drug["item_name"]]
        for text in texts:
            if found := sedating_antihistamine(text):
                return _short_name(drug["item_name"]), found
    return None


async def driving_question_buttons(item_seqs: list[str]) -> list[dict[str, Any]]:
    hit = await find_antihistamine(item_seqs)
    out = []
    for q in DRIVING_QUESTIONS:
        reason = matched_drug = matched_ingredient = None
        if q.get("needs_antihistamine"):
            if hit is None:
                continue
            # 고른 약에 졸음 오는 항히스타민제가 있을 때만 나오는 예시라는 안내 (약·성분 이름은 넣지 않음)
            reason = "[운전삼가] 성분이 있어 보여드려요"
            matched_drug, matched_ingredient = hit
        out.append(
            {
                "question_id": q["question_id"],
                "question_text": q["question_text"],
                "reason": reason,
                "matched_drug": matched_drug,
                "matched_ingredient": matched_ingredient,
            }
        )
    return out
