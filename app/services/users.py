from fastapi import HTTPException, status
from tortoise.transactions import in_transaction

from app.dtos.users import LifeProfileRequest, UserUpdateRequest
from app.models.users import ConsentType, User, UserConsent, UserLifeProfile
from app.repositories.user_repository import UserRepository


class UserManageService:
    def __init__(self):
        self.repo = UserRepository()

    async def update_user(self, user: User, data: UserUpdateRequest) -> User:
        await self.repo.update_instance(user=user, data=data.model_dump(exclude_unset=True, exclude_none=True))
        await user.refresh_from_db()
        return user

    async def get_profile(self, user: User) -> UserLifeProfile:
        profile = await UserLifeProfile.get_or_none(user_id=user.id)
        if profile is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="등록된 생활정보가 없습니다.")
        return profile

    async def upsert_profile(self, user: User, data: LifeProfileRequest) -> UserLifeProfile:
        consented = await UserConsent.filter(
            user_id=user.id, consent_type=ConsentType.LIFE_INFO_USE, agreed=True
        ).exists()
        if not data.consent_to_use and not consented:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="생활정보 등록을 위해 활용 동의가 필요합니다."
            )
        values = data.model_dump(exclude={"consent_to_use"})
        async with in_transaction():
            if data.consent_to_use and not consented:
                await UserConsent.create(user=user, consent_type=ConsentType.LIFE_INFO_USE, agreed=True)
            profile, _ = await UserLifeProfile.update_or_create(defaults=values, user_id=user.id)
        return profile
