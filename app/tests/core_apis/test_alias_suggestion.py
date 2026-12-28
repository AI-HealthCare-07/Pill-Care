from tortoise.contrib.test import TestCase

from app.models.drugs import AliasType, Drug, DrugAlias
from app.models.medications import MatchStatus
from app.services.drug_matching import match_drug_name
from app.services.drug_text import normalize_name


class TestUserCorrectedAlias(TestCase):
    async def _drug(self, item_seq: str, item_name: str) -> Drug:
        return await Drug.create(
            item_seq=item_seq,
            item_name=item_name,
            item_name_normalized=normalize_name(item_name),
            entp_name="테스트제약",
        )

    async def _learn(self, drug: Drug, raw_name: str) -> None:
        await DrugAlias.create(
            drug=drug, alias=raw_name, alias_normalized=normalize_name(raw_name), alias_type=AliasType.USER_CORRECTED
        )

    async def test_never_auto_matches_and_is_marked(self):
        await self._learn(await self._drug("A1", "가나다정"), "가나다라마")
        result = await match_drug_name("가나다라마")
        assert result.status == MatchStatus.NEEDS_CONFIRM
        assert result.drug is None
        assert [c.get("source") for c in result.candidates] == ["user_correction"]

    async def test_does_not_replace_name_candidates(self):
        by_name = await self._drug("B1", "하늘정10밀리그램")
        await self._learn(await self._drug("B2", "하늘바다정"), "하늘정")
        result = await match_drug_name("하늘정")
        assert result.candidates[0]["drug_id"] == by_name.id
        assert len(result.candidates) > 1
