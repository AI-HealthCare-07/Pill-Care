"""챗봇 테스트용 샘플 의약품 6품목을 팀 의약품 테이블(drugs, drug_texts, ...)에 직접 넣는다."""

from datetime import date
from typing import Any

from app.models.drugs import (
    DosageKind,
    DrivingCode,
    Drug,
    DrugAction,
    DrugDosage,
    DrugSideEffect,
    DrugSymptom,
    DrugText,
    TextSection,
    TextSource,
)
from app.models.guides import Guide
from app.models.users import Gender, User
from app.services.chatbot.text_utils import normalize_db_name
from app.services.jwt import JwtService

A, B, C, D, E, F = (f"90000000{i}" for i in range(1, 7))

DRUGS: list[dict[str, Any]] = [
    {
        "item_seq": A,
        "item_name": "테스트코감정(클로르페니라민말레산염)",
        "dw": ("DW-02", "DW-02"),
        "texts": {
            "EFFICACY": "이 약은 콧물, 코막힘, 재채기의 완화에 사용합니다.",
            "DOSAGE": "성인은 1회 1정, 1일 3회 식후에 복용합니다. "
            "복용을 잊은 경우 생각난 즉시 복용하되 다음 복용 시간이 가까우면 건너뜁니다.",
            "CAUTION": "이 약은 졸음을 유발할 수 있으므로 자동차 운전 등 위험한 기계조작을 하지 마십시오."
            "\n\n음주는 피하십시오.\n\n임부 또는 임신하고 있을 가능성이 있는 여성은 의사와 상의하십시오.",
            "INTERACTION": "자몽주스와 함께 복용하지 마십시오.",
            "SIDE_EFFECT": "졸음, 입마름이 나타날 수 있습니다.",
        },
        "dosages": [
            {
                "kind": "RULE",
                "target_text": "성인",
                "dose_raw": "1회 1정",
                "times_min": 3,
                "times_max": 3,
                "timing": "식후",
            },
            {
                "kind": "GUIDE",
                "guide_text": "복용을 잊은 경우 생각난 즉시 복용하되 다음 복용 시간이 가까우면 건너뜁니다.",
            },
        ],
        "side_effects": [
            {"kind": "부작용", "effect": "졸음", "easy_term": "졸림"},
            {"kind": "부작용", "effect": "입마름", "easy_term": "입이 마름"},
        ],
        "actions": [{"section": "INTERACTION", "target": "자몽주스", "action": "함께 복용 금지"}],
        "symptoms": [{"raw_term": "콧물", "easy_term": "콧물"}],
    },
    {
        "item_seq": B,
        "item_name": "테스트소화정",
        "dw": ("DW-04", "DW-04"),
        "texts": {
            "EFFICACY": "이 약은 소화불량, 식욕부진에 사용합니다.",
            "DOSAGE": "성인은 1회 2정, 1일 3회 식후에 복용합니다.",
            "CAUTION": "만 3개월 미만의 젖먹이는 복용하지 마십시오.",
            "INTERACTION": "다른 약과 함께 복용할 때는 의사 또는 약사와 상의하십시오.",
        },
        "dosages": [
            {
                "kind": "RULE",
                "target_text": "성인",
                "dose_raw": "1회 2정",
                "times_min": 3,
                "times_max": 3,
                "timing": "식후",
            }
        ],
        "actions": [
            # 실제 정제본처럼 action 칸에 대상 이름이 섞인 행 (action_type은 깨끗함)
            {
                "section": "INTERACTION",
                "target": "다른 약",
                "action": "투여 환자, 와파린 복용 환자 의사, 약사 상의",
                "action_type": "의사·약사 상의",
            }
        ],
    },
    {
        "item_seq": C,
        "item_name": "테스트두통캡슐",
        "dw": ("DW-04", "DW-03"),
        "texts": {
            "EFFICACY": "이 약은 두통, 치통의 완화에 사용합니다.",
            "DOSAGE": "성인은 1회 1캡슐, 1일 2회 복용합니다.",
            "CAUTION": "위장장애가 나타날 수 있습니다.",
            "SIDE_EFFECT": "드물게 어지러움, 시야 흐림이 나타날 수 있습니다.",
        },
        "side_effects": [
            {"kind": "부작용", "effect": "어지러움", "easy_term": "어지러움"},
            {"kind": "부작용", "effect": "시야 흐림", "easy_term": "눈앞이 흐려 보임"},
        ],
    },
    {
        "item_seq": D,
        "item_name": "테스트무효능액",
        "dw": ("DW-04", "DW-04"),
        "texts": {"DOSAGE": "1일 1회 복용합니다.", "CAUTION": "정해진 용법과 용량을 잘 지키십시오."},
    },
    {
        "item_seq": E,
        "item_name": "테스트코감정에스(펜에프린염산염)",
        "dw": ("DW-03", "DW-03"),
        "texts": {
            "EFFICACY": "이 약은 코막힘 완화에 사용합니다.",
            "DOSAGE": "성인은 1회 1정, 1일 2회 복용합니다.",
            "CAUTION": "어지러움이 나타날 수 있습니다.",
        },
    },
    {
        "item_seq": F,
        "item_name": "검증용무용법정",
        "dw": ("DW-01", "DW-01"),
        "texts": {
            "EFFICACY": "이 약은 두통 완화에 사용합니다.",
            "WARNING": "이 약을 복용한 후에는 자동차 운전을 하지 마십시오.",
            "CAUTION": "이 약은 위장장애가 나타날 수 있습니다.",
        },
    },
]


async def seed_drugs() -> None:
    for spec in DRUGS:
        strict, broad = spec["dw"]
        drug = await Drug.create(
            item_seq=spec["item_seq"],
            item_name=spec["item_name"],
            item_name_normalized=normalize_db_name(spec["item_name"]),
            entp_name="테스트제약(주)",
            dw_code_strict=DrivingCode(strict),
            dw_code_broad=DrivingCode(broad),
        )
        for section, text in spec["texts"].items():
            await DrugText.create(
                drug=drug, section=TextSection(section), source=TextSource.E_YAK_EUN_YO, raw_text=text
            )
        for i, row in enumerate(spec.get("dosages", []), 1):
            await DrugDosage.create(drug=drug, seq=i, **{**row, "kind": DosageKind(row["kind"])})
        for i, row in enumerate(spec.get("side_effects", []), 1):
            await DrugSideEffect.create(drug=drug, seq=i, **row)
        for i, row in enumerate(spec.get("actions", []), 1):
            await DrugAction.create(drug=drug, seq=i, **{**row, "section": TextSection(row["section"])})
        for i, row in enumerate(spec.get("symptoms", []), 1):
            await DrugSymptom.create(
                drug=drug, seq=i, category="건강 문제", standard_term=row["raw_term"], confidence="높음", **row
            )


async def make_user(email: str = "chat@example.com") -> tuple[User, dict[str, str]]:
    """챗봇은 회원 전용: 테스트 회원과 Authorization 헤더."""
    user = await User.create(
        email=email,
        hashed_password="x",
        name="챗봇테스터",
        gender=Gender.FEMALE,
        birthday=date(1990, 1, 1),
        phone_number="01012345678",
    )
    token = JwtService().create_access_token(user)
    return user, {"Authorization": f"Bearer {token}"}


async def make_guide(user: User, item_seqs: list[str]) -> Guide:
    """가이드 서비스가 만드는 것과 같은 모양의 input_snapshot (약은 drug_id로 기억)."""
    drug_ids = dict(await Drug.filter(item_seq__in=item_seqs).values_list("item_seq", "id"))
    meds = [{"medication_id": i + 1, "drug_id": drug_ids[s], "raw_name": s} for i, s in enumerate(item_seqs)]
    meds.append({"medication_id": 99, "drug_id": None, "raw_name": "인식못한약"})  # 매칭 안 된 약은 건너뜀
    return await Guide.create(
        user=user,
        input_hash="test",
        input_snapshot={"medications": meds, "life_profile": None},
        model="template",
        prompt_version="test",
    )
