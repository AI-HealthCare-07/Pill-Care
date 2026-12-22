"""운전주의 문구 부각: 운전주의 분류(DW-01~03) 약은 원문에서 운전 관련 문장을 찾아 맨 앞에 보여 준다."""

from tortoise.contrib.test import TestCase

from app.repositories.drug_repository import get_drug_bundles
from app.services.chatbot.retrieve import driving_cautions
from app.tests.chatbot.seed import A, B, C, E, F, seed_drugs


class TestDrivingCautions(TestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        await seed_drugs()
        self.b = {x["item_seq"]: x for x in await get_drug_bundles([A, B, C, E, F])}

    async def test_drowsy_drug_prefers_driving_sentence(self):
        c = driving_cautions(self.b[A])
        assert c is not None
        assert c.driving_class == "DW-02" and c.driving_label == "졸음 주의"
        # 원문 그대로, 운전 단어가 있는 문장이 먼저
        assert c.sentences[0] == "이 약은 졸음을 유발할 수 있으므로 자동차 운전 등 위험한 기계조작을 하지 마십시오."
        assert c.evidence[0].section == "CAUTION" and c.evidence[0].text_id

    async def test_warning_section_for_avoid_driving(self):
        c = driving_cautions(self.b[F])
        assert c is not None and c.driving_class == "DW-01" and c.driving_label == "운전 삼가"
        assert c.sentences == ["이 약을 복용한 후에는 자동차 운전을 하지 마십시오."]
        assert c.evidence[0].section == "WARNING"

    async def test_broad_class_uses_side_effect_sentence(self):
        c = driving_cautions(self.b[C])  # 엄격 DW-04, 넓게 DW-03
        assert c is not None and c.driving_class == "DW-03"
        assert c.sentences == ["드물게 어지러움, 시야 흐림이 나타날 수 있습니다."]

    async def test_dizzy_caution(self):
        c = driving_cautions(self.b[E])
        assert c is not None and c.sentences == ["어지러움이 나타날 수 있습니다."]

    async def test_no_caution_for_unconfirmed(self):
        assert driving_cautions(self.b[B]) is None

    async def test_stored_warning_sentence_first(self):
        bundle = {
            **self.b[C],
            "driving": {
                **self.b[C]["driving"],
                "warnings": [{"section": "CAUTION", "text": "저장된 운전 경고 문장입니다.", "warning_type": "X"}],
            },
        }
        c = driving_cautions(bundle)
        assert c is not None and c.sentences[0] == "저장된 운전 경고 문장입니다."

    async def test_flagged_without_sentence_still_listed(self):
        bundle = {**self.b[F], "texts": {}}
        c = driving_cautions(bundle)
        assert c is not None and c.sentences == [] and c.driving_label == "운전 삼가"

    async def test_long_list_sentence_is_trimmed_around_driving_item(self):
        side = (
            "드물게 변비, 설사, 복명, 구역, 구토, 소화장애, 구갈, 구내마비감, 심계항진, 피로감, 졸음, 현기, 권태감, "
            "두통, 발진, 가려움, 부종, 탈모, 발열, 근육통, 관절통, 요통, 흉통, 복통, 식욕부진, 체중 증가, 체중 감소, "
            "안면 홍조, 땀 증가가 나타날 수 있습니다."
        )
        bundle = {**self.b[C], "texts": {"SIDE_EFFECT": {"text_id": 1, "raw_text": side}}}
        c = driving_cautions(bundle)
        assert c is not None and c.evidence[0].text == side  # 근거는 원문 문장 전체
        assert c.sentences == ["…심계항진, 피로감, 졸음, 현기, 권태감…"]

    async def test_team_keywords_like_low_blood_pressure(self):
        bundle = {
            **self.b[C],
            "texts": {"SIDE_EFFECT": {"text_id": 1, "raw_text": "드물게 저혈압이 나타날 수 있습니다."}},
        }
        c = driving_cautions(bundle)
        assert c is not None and c.sentences == ["드물게 저혈압이 나타날 수 있습니다."]

    async def test_glued_sentences_are_split(self):
        caution = (
            "정해진 용법과 용량을 잘 지키십시오.복용 후 졸음이 나타날 수 있으므로 운전 또는 기계조작을 하지 마십시오."
        )
        bundle = {**self.b[C], "texts": {"CAUTION": {"text_id": 1, "raw_text": caution}}}
        c = driving_cautions(bundle)
        assert c is not None and c.sentences == [
            "복용 후 졸음이 나타날 수 있으므로 운전 또는 기계조작을 하지 마십시오."
        ]


def _with(bundle: dict, code: str, **texts: str) -> dict:
    """시드 약 묶음의 운전주의 분류(dw_code_broad)와 원문을 바꾼 것. texts: 섹션=원문."""
    out = {**bundle, "driving": {**bundle["driving"], "code_broad": code, "warnings": []}}
    if texts:
        out["texts"] = {sec: {"text_id": 1, "raw_text": raw} for sec, raw in texts.items()}
    return out


class TestCodeBasis(TestCase):
    """부각 대상·이름은 운전주의 분류(dw_code_broad)로 정한다 (결과 화면과 같은 등급, 전처리 플래그는 안 봄)."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        await seed_drugs()
        self.c = (await get_drug_bundles([C]))[0]

    async def test_unconfirmed_class_has_no_caution(self):
        assert driving_cautions(_with(self.c, "DW-04")) is None

    async def test_label_follows_class(self):
        c = driving_cautions(_with(self.c, "DW-02", CAUTION="졸음이 올 수 있습니다."))
        assert c is not None and c.driving_class == "DW-02" and c.driving_label == "졸음 주의"
        assert c.sentences == ["졸음이 올 수 있습니다."]

    async def test_same_type_sentence_when_no_driving_sentence(self):
        caution = "복용 후 졸음이 올 수 있습니다. 어지러움이 나타날 수 있습니다."
        c = driving_cautions(_with(self.c, "DW-03", CAUTION=caution))
        assert c is not None and c.sentences == ["어지러움이 나타날 수 있습니다."]

    async def test_driving_sentence_first_and_other_types_dropped(self):
        caution = "졸음이 나타날 수 있습니다. 이 약을 복용한 후 운전 및 기계조작 시 주의하십시오."
        c = driving_cautions(_with(self.c, "DW-03", CAUTION=caution))
        assert c is not None and c.sentences == ["이 약을 복용한 후 운전 및 기계조작 시 주의하십시오."]

    async def test_other_sentence_only_when_nothing_else(self):
        c = driving_cautions(_with(self.c, "DW-02", CAUTION="드물게 실신이 나타날 수 있습니다."))
        assert c is not None and c.sentences == ["드물게 실신이 나타날 수 있습니다."]


class TestHighlightLength(TestCase):
    """화면용 문장은 나열이 아니어도 150자 안팎으로 자르고, 원문에 섞인 편집기 데이터는 쓰지 않는다."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        await seed_drugs()
        self.c = (await get_drug_bundles([C]))[0]

    async def test_long_plain_sentence_is_clipped_around_keyword(self):
        long = "가" * 200 + " 복용 후 어지러움이 나타날 수 있으므로 주의한다 " + "나" * 200 + "."
        bundle = {**self.c, "texts": {"CAUTION": {"text_id": 1, "raw_text": long}}}
        c = driving_cautions(bundle)
        assert c is not None and c.evidence[0].text == long
        shown = c.sentences[0]
        assert "어지러움" in shown and shown.startswith("…") and shown.endswith("…") and len(shown) <= 152

    async def test_markup_sentence_is_skipped(self):
        text = '정신 신경계: 어지러움. "}]},{"cp":"0001","ch":[{"t":"졸음"}]}'
        bundle = {**self.c, "texts": {"SIDE_EFFECT": {"text_id": 1, "raw_text": text}}}
        c = driving_cautions(bundle)
        assert c is not None and c.sentences == ["정신 신경계: 어지러움."]


class TestCautionType:
    """전처리 데이터 감사에서 찾은 놓침·오탐을 챗봇 쪽 문장 판별(caution_type)에서 보완한다."""

    def test_missed_words(self):
        from app.models.drugs import DrivingWarningType as T
        from app.services.chatbot.retrieve import caution_type

        assert caution_type("위장장애(속쓰림), 어지럼, 두통이 나타날 수 있다.") == T.DIZZINESS_VISION
        assert caution_type("정신신경계: 때때로 졸림, 두통이 나타날 수 있다.") == T.DROWSINESS
        assert caution_type("드물게 전신권태감, 현훈이 나타날 수 있다.") == T.DIZZINESS_VISION
        assert caution_type("이 약은 운전 또는 중장비 조작을 피해야 한다.") == T.AVOID_DRIVING
        # 12/17 회의: 운전 문장이라도 '피하라·하지 마라'가 없으면 운전 회피가 아니다
        assert caution_type("이 약은 운전능력, 기계조작능력 등에 영향을 줄 수 있다.") == T.DIZZINESS_VISION

    def test_false_hits_are_dropped(self):
        from app.services.chatbot.retrieve import caution_type

        assert caution_type("1) 혈액량 부족으로 인한 저혈압 환자에는 투여하지 않는다.") is None
        assert caution_type("과량투여시 졸음, 구역이 나타날 수 있으며 약용탄을 투여한다.") is None
        assert caution_type("1) 쇽 : 쇽, 어지러움 등이 나타날 수 있으므로 충분히 관찰한다.") is None
        assert caution_type("이 약이 운전 및 기계조작 능력에 미치는 영향은 연구되지 않았다.") is None
        assert caution_type("졸음현상의 발현율은 위약군과 유사하였다.") is None
        assert caution_type("암시야 검사에서 이상이 관찰되었다는 보고가 있다.") is None
        assert caution_type("1) 운전 및 기계조작시 주의") is None  # 소제목

    def test_hypotension_as_side_effect_is_kept(self):
        from app.models.drugs import DrivingWarningType as T
        from app.services.chatbot.retrieve import caution_type

        assert caution_type("드물게 저혈압이 나타날 수 있습니다.") == T.DIZZINESS_VISION

    def test_table_row_shows_only_related_cells(self):
        from app.services.chatbot.retrieve import highlight

        row = "중추 및 말초신경계 | 두통 | 7.6(0.3) | 6.2(0.2) | 어지러움 | 1.2% | 흔하게 | " + "가" * 120
        assert highlight(row).startswith("중추 및 말초신경계: 어지러움")

    def test_list_split_keeps_parentheses(self):
        from app.services.chatbot.retrieve import highlight

        side = (
            "드물게 "
            + ", ".join(f"증상{i}(빈도 {i}%, {i}건)" for i in range(12))
            + ", 어지러움, 피로가 나타날 수 있다."
        )
        shown = highlight(side)
        assert "어지러움" in shown and "(빈도 11%, 11건)" in shown


class TestSecondSentence(TestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        await seed_drugs()
        self.c = (await get_drug_bundles([C]))[0]

    async def test_second_sentence_only_for_new_type(self):
        caution = (
            "이 약은 졸음을 유발할 수 있으므로 운전을 하지 마십시오. 졸음이 나타날 수 있습니다. "
            "드물게 어지러움이 나타날 수 있으므로 운전 시 주의한다."
        )
        c = driving_cautions(_with(self.c, "DW-01", CAUTION=caution))
        assert c is not None and c.sentences == [
            "이 약은 졸음을 유발할 수 있으므로 운전을 하지 마십시오.",
            "드물게 어지러움이 나타날 수 있으므로 운전 시 주의한다.",
        ]

    async def test_avoid_class_skips_unrelated_side_effects(self):
        caution = "이 약을 복용한 후에는 운전을 하지 마십시오. 드물게 실신이 나타날 수 있습니다."
        c = driving_cautions(_with(self.c, "DW-01", CAUTION=caution))
        assert c is not None and c.sentences == ["이 약을 복용한 후에는 운전을 하지 마십시오."]


class TestReauditFixes:
    """두 번째 감사에서 나온 결함: 짧은 목록 줄, 약 이름 속 '졸린', 다른 상황 문장, 표 첫 칸."""

    def test_short_list_lines_are_not_headings(self):
        from app.models.drugs import DrivingWarningType as T
        from app.services.chatbot.retrieve import caution_type

        assert caution_type("• 어지러움") == T.DIZZINESS_VISION
        assert caution_type("5) 중추신경계 : 드물게 현기증") == T.DIZZINESS_VISION

    def test_drug_name_is_not_drowsy(self):
        from app.services.chatbot.retrieve import caution_type

        assert caution_type("세파졸린나트륨을 투여한 환자에서 발진이 보고되었다.") is None

    def test_other_conditions_and_clause_scope(self):
        from app.models.drugs import DrivingWarningType as T
        from app.services.chatbot.retrieve import caution_type

        assert caution_type("세로토닌 증후군의 증상으로 초조, 어지러움, 발한이 나타날 수 있다.") is None
        assert (
            caution_type("드물게 어지러움이 나타날 수 있으며 대량투여시 드물게 경련이 나타날 수 있다.")
            == T.DIZZINESS_VISION
        )

    def test_table_first_cell_with_footnote(self):
        from app.services.chatbot.retrieve import highlight

        assert highlight("어지러움* | 15 (2.1%) | 8 (0.5%) | " + "1" * 150) == "어지러움"


class TestMixedSentence(TestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        await seed_drugs()
        self.c = (await get_drug_bundles([C]))[0]

    async def test_mixed_list_counts_for_dizziness_flag(self):
        side = "신경계: 어지러움, 감각 저하, 감각 이상, 졸림이 나타날 수 있다."
        bundle = {**self.c, "texts": {"SIDE_EFFECT": {"text_id": 1, "raw_text": side}}}
        c = driving_cautions(bundle)
        assert c is not None and c.sentences == [side]


def test_indirect_driving_sentences():
    from app.models.drugs import DrivingWarningType as T
    from app.services.chatbot.retrieve import caution_type

    # '운전'이라는 말 없이 자동차·기계 작동을 말하는 문장도 운전 문장 ('주의'라서 증상 주의)
    assert (
        caution_type("이 약은 어지러움과 같은 이상반응을 일으킬 수 있으므로, 자동차, 기계 등을 작동할 시에는 주의한다.")
        == T.DIZZINESS_VISION
    )
    assert caution_type("어지러움이 나타나면 자동차, 기계 등을 작동하는 것을 피하십시오.") == T.AVOID_DRIVING
    assert caution_type("어지러움이 나타나면 자동차, 기계 등을 작동하는 것을 피한다.") == T.AVOID_DRIVING
    assert (
        caution_type("치매 환자의 운전이나 기계 조작 능력은 담당의사에 의해 규칙적으로 평가되어야 한다.")
        == T.DIZZINESS_VISION
    )


def test_meeting_rule_avoid_only_when_explicit():
    """12/17 회의: 운전 회피는 '피하라·하지 마라'가 있을 때만, '주의하라'는 졸음이면 졸음 주의."""
    from app.models.drugs import DrivingWarningType as T
    from app.services.chatbot.retrieve import caution_type

    assert caution_type("복용 후 졸음이 나타날 수 있으므로 운전 및 기계조작 시 주의하십시오.") == T.DROWSINESS
    assert caution_type("복용 후 졸음이 나타날 수 있으므로 운전 및 기계조작을 피하십시오.") == T.AVOID_DRIVING
    assert caution_type("이 약은 운전 및 기계 사용 능력에 영향을 미치지 않거나 거의 미치지 않는다.") is None
    # 운전주의 API와 같이: '연구되지 않았으나' 뒤에 회피·주의가 이어지면 근거 문장
    assert (
        caution_type("운전 능력에 대한 영향은 연구되지 않았으나, 어지러움을 경험하는 환자는 운전을 피해야 한다.")
        == T.AVOID_DRIVING
    )
    assert (
        caution_type(
            "운전 능력에 대한 연구는 실시되지 않았으나, 때때로 실신, 현훈이 나타날 수 있으므로 운전 시 주의해야 한다."
        )
        == T.DIZZINESS_VISION
    )
    assert caution_type("이 약은 운반 시 운전기사가 응급조치 요령을 숙지해야 한다.") is None


def test_words_inside_other_words_are_not_highlighted():
    from app.services.chatbot.retrieve import caution_type

    assert caution_type("혈전이 생기면 이 약의 투여를 즉시 중지하고 의사와 상의한다.") is None
    assert caution_type("자기면역성 질환이 있는 환자에서 이상반응 발현기간이 길어질 수 있다.") is None


def test_newborn_and_fetus_sentences_are_not_driving_cautions():
    from app.services.chatbot.retrieve import caution_type

    newborn = "임부의 신생아에서 다음과 같은 증상이 나타날 수 있다: 초조, 과민성, 지속적인 울음, 졸림, 수면곤란."
    assert caution_type(newborn) is None
    assert caution_type("태반을 통과해 태아의 반사저하, 저혈압을 유발할 수 있다.") is None
    # 약을 먹는 사람의 증상과 운전 문장은 그대로 쓴다
    assert caution_type("정신신경계 : 졸림, 불면증, 식욕부진이 나타날 수 있다.") is not None
    assert caution_type("태아에 대한 위험을 알리고, 졸음이 올 수 있으므로 운전하지 않도록 한다.") is not None


def test_newborn_sentence_gives_place_to_patient_symptom():
    newborn = "임부의 신생아에서 다음과 같은 증상이 나타날 수 있다: 초조, 지속적인 울음, 졸림, 수면곤란."
    patient = "정신신경계 : 졸림, 불면증, 식욕부진이 나타날 수 있다."
    bundle = {
        "item_seq": "1",
        "item_name": "가상정",
        "driving": {"code_broad": "DW-02", "warnings": []},
        "texts": {"CAUTION": {"text_id": 1, "raw_text": f"{newborn}\n{patient}"}},
    }
    caution = driving_cautions(bundle)
    assert caution is not None
    assert [e.text for e in caution.evidence] == [patient]
