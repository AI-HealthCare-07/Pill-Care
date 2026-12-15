from datetime import datetime
from typing import Any

from app.core import config
from app.models.users import ConsentType, Gender, User, UserConsent

ALLOWED_UPDATE_FIELDS = frozenset({"name", "birth_year", "gender", "voice_input_enabled", "tts_enabled"})


class UserRepository:
    def __init__(self):
        self._model = User

    async def get_user(self, user_id: int) -> User | None:
        return await self._model.get_or_none(id=user_id)

    async def get_active_user(self, user_id: int) -> User | None:
        return await self._model.get_or_none(id=user_id, deleted_at__isnull=True)

    async def get_user_by_email(self, email: str) -> User | None:
        return await self._model.get_or_none(email=email)

    async def exists_by_email(self, email: str) -> bool:
        return await self._model.filter(email=email).exists()

    async def create_user(
        self,
        *,
        email: str,
        password_hash: str,
        name: str,
        birth_year: int | None = None,
        gender: Gender | None = None,
    ) -> User:
        return await self._model.create(
            email=email,
            password_hash=password_hash,
            name=name,
            birth_year=birth_year,
            gender=gender,
        )

    async def create_demo_user(self) -> User:
        return await self._model.create(name="데모 사용자", is_demo=True)

    async def create_consents(self, user: User, consents: list[tuple[ConsentType, bool]]) -> None:
        await UserConsent.bulk_create(
            [UserConsent(user=user, consent_type=consent_type, agreed=agreed) for consent_type, agreed in consents]
        )

    async def update_instance(self, user: User, data: dict[str, Any]) -> None:
        update_fields = [key for key in data if key in ALLOWED_UPDATE_FIELDS]
        if not update_fields:
            return
        for key in update_fields:
            setattr(user, key, data[key])
        await user.save(update_fields=[*update_fields, "updated_at"])

    async def soft_delete(self, user: User) -> None:
        user.deleted_at = datetime.now(config.TIMEZONE)
        await user.save(update_fields=["deleted_at", "updated_at"])
