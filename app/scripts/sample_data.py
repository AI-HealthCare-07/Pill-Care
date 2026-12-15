"""개발·테스트용 샘플 데이터 (e약은요 엑셀이 없을 때).

주의: 아래 약 정보는 화면·흐름 확인용으로 일반적인 내용을 짧게 정리한 것이며 공식 허가 원문이 아니다.
item_seq가 SAMPLE로 시작하고, 응답의 출처도 '개발용 샘플 데이터'로 표시된다.
실제 데이터는 의약품 DB 파트의 scripts/load_e_yak.py로 적재한다.
"""

from dataclasses import dataclass
from datetime import date


@dataclass
class SampleDrug:
    item_seq: str
    item_name: str
    entp_name: str | None = None
    ingredient_name: str | None = None
    class_name: str | None = None
    dosage_form: str | None = None
    is_prescription: bool = False
    efficacy: str | None = None
    dosage: str | None = None
    warning: str | None = None
    caution: str | None = None
    interaction: str | None = None
    side_effect: str | None = None
    easy_summary: str | None = None
    source_updated_at: date | None = None
    aliases: tuple[str, ...] = ()


SAMPLE_UPDATED = date(2026, 11, 1)

SAMPLE_DRUGS = [
    SampleDrug(
        item_seq="SAMPLE0001",
        item_name="아모디핀정5밀리그램",
        entp_name="샘플제약",
        ingredient_name="암로디핀캠실산염",
        class_name="혈압강하제",
        dosage_form="정제",
        is_prescription=True,
        efficacy="고혈압, 협심증에 사용합니다.",
        dosage="성인: 1회 1정, 1일 1회 복용합니다. 증상에 따라 의사가 용량을 조절합니다.",
        caution="증상이 좋아져도 의사와 상의 없이 복용을 중단하지 마십시오.",
        interaction="자몽주스와 함께 복용하면 이 약의 혈중 농도가 높아질 수 있으므로 피하십시오.",
        side_effect="두통, 얼굴 화끈거림, 발목 부종, 어지러움이 나타날 수 있습니다.",
        easy_summary="혈압을 낮추고 협심증 증상을 완화해요.",
        source_updated_at=SAMPLE_UPDATED,
        aliases=("아모디핀정 5mg", "아모디핀"),
    ),
    SampleDrug(
        item_seq="SAMPLE0002",
        item_name="메트포르민정500밀리그램",
        entp_name="샘플제약",
        ingredient_name="메트포르민염산염",
        class_name="당뇨병용제",
        dosage_form="정제",
        is_prescription=True,
        efficacy="제2형 당뇨병의 혈당 조절에 사용합니다.",
        dosage="성인: 1회 1정, 1일 1~2회 식사 직후에 복용합니다.",
        caution="과음을 피하십시오. 조영제 검사 전에는 의사에게 이 약을 복용 중임을 알리십시오.",
        interaction="알코올과 함께 복용하면 부작용 위험이 높아질 수 있습니다.",
        side_effect="메스꺼움, 설사, 복부 불편감이 나타날 수 있습니다.",
        easy_summary="혈당을 낮추는 데 도움을 줘요.",
        source_updated_at=SAMPLE_UPDATED,
        aliases=("메트포르민정 500mg", "메트포르민"),
    ),
    SampleDrug(
        item_seq="SAMPLE0003",
        item_name="코메키나캡슐",
        entp_name="샘플제약",
        ingredient_name="메퀴타진, 슈도에페드린염산염 등",
        class_name="종합감기약",
        dosage_form="경질캡슐",
        efficacy="코감기, 알레르기성 비염으로 인한 코막힘, 콧물, 재채기 완화에 사용합니다.",
        dosage="만 15세 이상 및 성인: 1회 1캡슐, 1일 3회 식후에 복용합니다.",
        warning="이 약을 복용하는 동안 졸음이 올 수 있으므로 자동차 운전 등 위험한 기계조작을 하지 마십시오.",
        caution="다른 감기약, 해열진통제와 함께 복용하지 마십시오.",
        interaction="다른 항히스타민제, 진정제를 함께 복용하면 졸음이 심해질 수 있습니다.",
        side_effect="졸음, 입마름, 변비가 나타날 수 있습니다.",
        easy_summary="코막힘·콧물·재채기를 줄여줘요.",
        source_updated_at=SAMPLE_UPDATED,
        aliases=("코메키나",),
    ),
    SampleDrug(
        item_seq="SAMPLE0004",
        item_name="세티리진정10밀리그램",
        entp_name="샘플제약",
        ingredient_name="세티리진염산염",
        class_name="항히스타민제",
        dosage_form="정제",
        efficacy="알레르기성 비염, 두드러기, 가려움 완화에 사용합니다.",
        dosage="성인: 1회 1정, 1일 1회 복용합니다.",
        caution="졸음이 나타날 수 있습니다. 음주는 피하십시오.",
        interaction="진정제나 알코올과 함께 복용하면 졸음이 심해질 수 있습니다.",
        side_effect="졸음, 피로, 입마름이 나타날 수 있습니다.",
        easy_summary="알레르기로 인한 콧물·가려움을 줄여줘요.",
        source_updated_at=SAMPLE_UPDATED,
        aliases=("세티리진",),
    ),
    SampleDrug(
        item_seq="SAMPLE0005",
        item_name="타이레놀정500밀리그람",
        entp_name="샘플제약",
        ingredient_name="아세트아미노펜",
        class_name="해열진통제",
        dosage_form="정제",
        efficacy="두통, 치통, 근육통, 생리통 완화와 해열에 사용합니다.",
        dosage="만 12세 이상 및 성인: 1회 1~2정, 1일 3~4회 필요시 복용합니다. 1일 최대 8정을 넘기지 마십시오.",
        warning="매일 세 잔 이상 정기적으로 술을 마시는 사람은 이 약을 복용하기 전 의사 또는 약사와 상의하십시오.",
        caution="아세트아미노펜이 들어 있는 다른 약과 함께 복용하지 마십시오.",
        interaction="다른 해열진통제, 감기약과 함께 복용하면 과량 복용 위험이 있습니다.",
        side_effect="드물게 발진, 가려움이 나타날 수 있습니다.",
        easy_summary="열을 내리고 통증을 줄여줘요.",
        source_updated_at=SAMPLE_UPDATED,
        aliases=("타이레놀", "타이레놀정 500mg"),
    ),
]

SAMPLE_HEALTH_CONTENTS = [
    {
        "title": "복약 시간 지키기",
        "body": "약은 매일 같은 시간에 복용하는 습관을 들이면 잊지 않고 복용하기 쉬워요.",
        "source_name": "개발용 샘플 데이터",
        "license": "SAMPLE",
    },
    {
        "title": "약과 음주",
        "body": "약을 복용하는 동안 음주는 부작용 위험을 높일 수 있으니 피하는 것이 좋아요.",
        "source_name": "개발용 샘플 데이터",
        "license": "SAMPLE",
    },
    {
        "title": "혈압 관리와 나트륨",
        "body": "혈압약을 복용하는 동안에는 국물 요리 등 짠 음식을 줄이면 혈압 관리에 도움이 돼요.",
        "source_name": "개발용 샘플 데이터",
        "license": "SAMPLE",
    },
    {
        "title": "졸음과 운전",
        "body": "졸음이 느껴지면 운전을 미루고 충분히 쉰 뒤 이동하세요.",
        "source_name": "개발용 샘플 데이터",
        "license": "SAMPLE",
    },
]
