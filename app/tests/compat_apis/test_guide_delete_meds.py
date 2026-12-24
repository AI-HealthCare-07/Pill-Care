from httpx import ASGITransport, AsyncClient
from tortoise.contrib.test import TestCase

from app.main import app
from app.models.enums import JobStatus
from app.models.guides import Guide
from app.models.medications import InputMethod, MatchStatus, Medication
from app.models.users import User

OWNER = {"X-Session-Token": "sess_guidemeds0001"}


class TestGuideDeleteMedications(TestCase):
    async def test_deletes_only_medications_not_in_other_results(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await client.get("/api/v1/guides", headers=OWNER)  # 세션 사용자 생성
            user = await User.get(email__startswith="sess_guidemeds0001")
            only, shared, unrelated, failed_too = [
                await Medication.create(
                    user=user, raw_name=name, match_status=MatchStatus.UNMATCHED, input_method=InputMethod.MANUAL
                )
                for name in ("a", "b", "c", "d")
            ]

            async def guide(*meds: Medication, status: JobStatus = JobStatus.DONE) -> Guide:
                return await Guide.create(
                    user=user,
                    input_hash="x",
                    input_snapshot={"medications": [{"medication_id": m.id} for m in meds]},
                    model="m",
                    prompt_version="v",
                    status=status,
                )

            target = await guide(only, shared, failed_too)
            await guide(shared)
            await guide(failed_too, status=JobStatus.FAILED)

            assert (await client.delete(f"/api/v1/guides/{target.id}", headers=OWNER)).status_code == 204

            left = set(await Medication.filter(user_id=user.id).values_list("id", flat=True))
            assert left == {shared.id, unrelated.id}
