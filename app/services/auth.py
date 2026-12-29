import asyncio
from dataclasses import dataclass
from datetime import datetime

from fastapi.exceptions import HTTPException
from starlette import status
from tortoise.transactions import in_transaction

from app.core import config
from app.core.utils.security import hash_password, hash_token, verify_password
from app.dtos.auth import ConsentItem, LoginRequest, SignUpRequest
from app.models.users import User
from app.repositories.refresh_token_repository import RefreshTokenRepository
from app.repositories.user_repository import UserRepository
from app.services.jwt import JwtService

INVALID_CREDENTIALS = "이메일 또는 비밀번호가 올바르지 않습니다."
INVALID_REFRESH_TOKEN = "유효하지 않은 refresh token입니다. 다시 로그인해 주세요."


@dataclass(frozen=True)
class TokenPair:
    access_token: str
    refresh_token: str
    refresh_expires_at: datetime


class AuthService:
    def __init__(self):
        self.user_repo = UserRepository()
        self.token_repo = RefreshTokenRepository()
        self.jwt_service = JwtService()

    async def signup(self, data: SignUpRequest) -> User:
        email = str(data.email).lower()
        if await self.user_repo.exists_by_email(email):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="이미 사용 중인 이메일입니다.")

        password_hash = await asyncio.to_thread(hash_password, data.password)  # 로그인과 같은 이유
        async with in_transaction():
            user = await self.user_repo.create_user(
                email=email,
                password_hash=password_hash,
                name=data.name,
                birth_year=data.birth_year,
                gender=data.gender,
            )
            await self.user_repo.create_consents(user, [(c.consent_type, c.agreed) for c in data.consents])
        return user

    async def authenticate(self, data: LoginRequest) -> User:
        user = await self.user_repo.get_user_by_email(str(data.email).lower())
        # 존재 여부를 노출하지 않도록 모든 실패를 같은 메시지로 응답
        # bcrypt 확인은 0.2~0.3초 걸리는 CPU 작업이라 이벤트 루프를 막지 않게 스레드에서 실행
        # (그대로 두면 동시 로그인 10건이 한 줄로 서서 3초를 넘김)
        if (
            user is None
            or user.is_deleted
            or user.password_hash is None
            or not await asyncio.to_thread(verify_password, data.password, user.password_hash)
        ):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=INVALID_CREDENTIALS)
        return user

    async def create_demo_user(self, consents: list[ConsentItem]) -> User:
        async with in_transaction():  # 동의 기록이 없는 계정이 남지 않게 함께 저장한다
            user = await self.user_repo.create_demo_user()
            await self.user_repo.create_consents(user, [(c.consent_type, c.agreed) for c in consents])
        return user

    async def issue_tokens(self, user: User) -> TokenPair:
        pair = self.jwt_service.issue_jwt_pair(user)
        refresh = pair["refresh_token"]
        refresh_str = str(refresh)
        expires_at = datetime.fromtimestamp(refresh["exp"], tz=config.TIMEZONE)
        await self.token_repo.create(user=user, token_hash=hash_token(refresh_str), expires_at=expires_at)
        return TokenPair(
            access_token=str(pair["access_token"]),
            refresh_token=refresh_str,
            refresh_expires_at=expires_at,
        )

    async def rotate_refresh_token(self, raw_token: str) -> tuple[User, TokenPair]:
        """refresh token을 검증하고 폐기한 뒤 새 토큰 쌍을 발급한다 (refresh token rotation)."""
        self.jwt_service.verify_jwt(token=raw_token, token_type="refresh")

        stored = await self.token_repo.get_by_hash(hash_token(raw_token))
        if stored is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=INVALID_REFRESH_TOKEN)

        if stored.revoked_at is not None:
            # 이미 폐기된 토큰이 다시 쓰였다 = 탈취 가능성 → 해당 사용자의 모든 토큰 폐기
            await self.token_repo.revoke_all_for_user(stored.user_id)
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=INVALID_REFRESH_TOKEN)

        user = await self.user_repo.get_active_user(stored.user_id)
        if user is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=INVALID_REFRESH_TOKEN)

        async with in_transaction():
            await self.token_repo.revoke(stored)
            tokens = await self.issue_tokens(user)
        return user, tokens

    async def logout(self, raw_token: str | None) -> None:
        if not raw_token:
            return
        stored = await self.token_repo.get_by_hash(hash_token(raw_token))
        if stored is not None and stored.revoked_at is None:
            await self.token_repo.revoke(stored)

    async def withdraw(self, user: User) -> None:
        async with in_transaction():
            await self.user_repo.soft_delete(user)
            await self.token_repo.revoke_all_for_user(user.id)
