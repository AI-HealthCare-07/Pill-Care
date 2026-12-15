from tortoise.contrib.test import TestCase

from app.services.chatbot.drug_lookup import find_candidates, guess_mentions
from app.tests.chatbot.seed import A, C, E, seed_drugs


class TestDrugLookup(TestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        await seed_drugs()

    async def test_exact_name_returns_single(self):
        c = await find_candidates("테스트코감정(클로르페니라민말레산염)")
        assert [x.item_seq for x in c] == [A]

    async def test_ignores_parenthesized_ingredient_and_spaces(self):
        c = await find_candidates("테스트 코감정")
        assert [x.item_seq for x in c] == [A]

    async def test_prefix_returns_multiple_shorter_first(self):
        c = await find_candidates("테스트코감")
        assert [x.item_seq for x in c] == [A, E]

    async def test_shorter_name_first(self):
        c = await find_candidates("테스트")
        assert len(c[0].item_name) <= len(c[-1].item_name)

    async def test_typo_uses_fuzzy(self):
        assert (await find_candidates("테스트코감점"))[0].item_seq == A

    async def test_unknown_returns_empty(self):
        assert await find_candidates("존재하지않는약정") == []

    async def test_limit(self):
        assert len(await find_candidates("테스트", limit=2)) == 2

    async def test_candidate_carries_driving_class(self):
        c = await find_candidates("테스트두통캡슐")
        assert c[0].item_seq == C and c[0].driving_class == "DW-03"


class TestGuessMentions(TestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        await seed_drugs()

    async def test_brand_name_without_form_suffix(self):
        assert await guess_mentions("테스트소화 하루에 몇 번 먹어요?") == ["테스트소화"]

    async def test_strips_particles(self):
        assert await guess_mentions("테스트두통이랑 술 마셔도 돼요?") == ["테스트두통"]

    async def test_common_words_are_not_drugs(self):
        assert await guess_mentions("오늘 하루 아이가 콧물이 나요") == []

    async def test_skips_given_symptoms(self):
        assert await guess_mentions("테스트소화 먹어요", skip=["테스트소화"]) == []
