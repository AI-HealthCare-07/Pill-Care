from tortoise.contrib.test import TestCase

from app.models.medications import MatchStatus
from app.services.drug_matching import match_drug_name
from app.tests.helpers import seed_sample


class TestDrugMatching(TestCase):
    """멘토 피드백: 오매칭이 못 찾는 것보다 위험 → 이름+함량 정확 일치만 자동 연결."""

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        await seed_sample()

    async def test_exact_name_and_strength_auto(self):
        r = await match_drug_name("아모디핀정 5mg")
        assert r.status == MatchStatus.AUTO_MATCHED and r.drug and r.drug.item_seq == "SAMPLE0001"
        r = await match_drug_name("코메키나캡슐")
        assert r.status == MatchStatus.AUTO_MATCHED

    async def test_strength_mismatch_not_auto(self):
        r = await match_drug_name("아모디핀정 10mg")
        assert r.status == MatchStatus.NEEDS_CONFIRM and r.drug is None
        assert r.reason == "함량 불일치"
        assert r.candidates[0]["item_seq"] == "SAMPLE0001"

    async def test_missing_strength_not_auto(self):
        r = await match_drug_name("타이레놀정")
        assert r.status == MatchStatus.NEEDS_CONFIRM and r.reason == "함량 미확인"

    async def test_ingredient_only_not_auto(self):
        r = await match_drug_name("아세트아미노펜")
        assert r.status == MatchStatus.NEEDS_CONFIRM and r.drug is None
        assert r.reason == "성분명만 인식"
        assert r.candidates[0]["item_seq"] == "SAMPLE0005"

    async def test_alias_without_strength_not_auto(self):
        # 등록된 별칭이라도 함량이 없으면 자동 연결하지 않음
        r = await match_drug_name("아모디핀")
        assert r.status == MatchStatus.NEEDS_CONFIRM and r.drug is None

    async def test_prefix_and_typo(self):
        r = await match_drug_name("코메키")
        assert r.status == MatchStatus.NEEDS_CONFIRM and r.drug is None
        r = await match_drug_name("코메키나갭슐")
        assert r.status == MatchStatus.NEEDS_CONFIRM and r.reason == "유사도 후보"
        assert float(r.candidates[0]["similarity_score"]) >= 0.7

    async def test_unknown_unmatched(self):
        r = await match_drug_name("없는이름정")
        assert r.status == MatchStatus.UNMATCHED and r.drug is None

    async def test_first_char_misread_keeps_right_candidate(self):
        # 약봉투 실사진: CLOVA가 '씨프로바이정'을 '세프로바이정'으로 읽음. 앞 두 글자('세프')로만 찾으면
        # 정답이 후보에서 빠지고 '세프'로 시작하는 다른 약이 1순위가 됐다
        from app.models.drugs import Drug

        for seq, name in [
            ("TEST_CIPRO", "씨프로바이정250밀리그램(시프로플록사신염산염수화물)"),
            ("TEST_CEFRO", "세프로심정250밀리그램(세푸록심악세틸)"),
        ]:
            await Drug.create(item_seq=seq, item_name=name, item_name_normalized=name)
        r = await match_drug_name("세프로바이정250밀리그램")
        assert r.status == MatchStatus.NEEDS_CONFIRM and r.drug is None
        assert r.candidates[0]["item_seq"] == "TEST_CIPRO"
