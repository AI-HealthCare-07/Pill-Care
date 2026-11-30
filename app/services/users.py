from app.dtos.users import UserUpdateRequest
from app.models.users import User
from app.repositories.user_repository import UserRepository


class UserManageService:
    def __init__(self):
        self.repo = UserRepository()

    async def update_user(self, user: User, data: UserUpdateRequest) -> User:
        await self.repo.update_instance(user=user, data=data.model_dump(exclude_unset=True, exclude_none=True))
        await user.refresh_from_db()
        return user
