"""app/scripts/seed.py: 실제 의약품이 있으면 샘플 의약품(샘플제약)을 넣지 않는다."""

from tortoise.contrib.test import TestCase

from app.models.drugs import Drug
from app.models.guides import HealthContent
from app.scripts.sample_data import SAMPLE_DRUGS, SAMPLE_HEALTH_CONTENTS
from app.scripts.seed import seed


class TestSeed(TestCase):
    async def test_empty_db_gets_sample_drugs_and_health_contents(self) -> None:
        added = await seed()

        assert added is True
        assert await Drug.filter(item_seq__startswith="SAMPLE").count() == len(SAMPLE_DRUGS)
        assert await HealthContent.all().count() == len(SAMPLE_HEALTH_CONTENTS)

    async def test_real_drugs_skip_sample_drugs_but_keep_health_contents(self) -> None:
        await Drug.create(item_seq="201706199", item_name="코메키나캡슐", item_name_normalized="코메키나캡슐")

        added = await seed()

        assert added is False
        assert await Drug.filter(item_seq__startswith="SAMPLE").count() == 0
        assert await Drug.all().count() == 1
        assert await HealthContent.all().count() == len(SAMPLE_HEALTH_CONTENTS)

    async def test_running_twice_on_sample_only_db_still_updates_samples(self) -> None:
        await seed()

        added = await seed()

        assert added is True
        assert await Drug.filter(item_seq__startswith="SAMPLE").count() == len(SAMPLE_DRUGS)
