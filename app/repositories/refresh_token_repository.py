from datetime import datetime

from app.core import config
from app.models.users import RefreshToken, User


class RefreshTokenRepository:
    def __init__(self):
        self._model = RefreshToken

    async def create(self, user: User, token_hash: str, expires_at: datetime) -> RefreshToken:
        return await self._model.create(user=user, token_hash=token_hash, expires_at=expires_at)

    async def get_by_hash(self, token_hash: str) -> RefreshToken | None:
        return await self._model.get_or_none(token_hash=token_hash)

    async def revoke(self, token: RefreshToken) -> None:
        token.revoked_at = datetime.now(config.TIMEZONE)
        await token.save(update_fields=["revoked_at"])

    async def revoke_all_for_user(self, user_id: int) -> None:
        await self._model.filter(user_id=user_id, revoked_at__isnull=True).update(
            revoked_at=datetime.now(config.TIMEZONE)
        )
