from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse

from app.apis.v1.auth_routers import REFRESH_COOKIE_KEY, REFRESH_COOKIE_PATH
from app.core import config
from app.dependencies.security import get_request_user
from app.dtos.users import LifeProfileRequest, LifeProfileResponse, UserInfoResponse, UserUpdateRequest
from app.models.users import User
from app.services.auth import AuthService
from app.services.users import UserManageService

user_router = APIRouter(prefix="/users", tags=["users"])


@user_router.get("/me", response_model=UserInfoResponse, status_code=status.HTTP_200_OK)
async def user_me_info(
    user: Annotated[User, Depends(get_request_user)],
) -> UserInfoResponse:
    return UserInfoResponse.model_validate(user)


@user_router.patch("/me", response_model=UserInfoResponse, status_code=status.HTTP_200_OK)
async def update_user_me_info(
    update_data: UserUpdateRequest,
    user: Annotated[User, Depends(get_request_user)],
    user_manage_service: Annotated[UserManageService, Depends(UserManageService)],
) -> UserInfoResponse:
    updated_user = await user_manage_service.update_user(user=user, data=update_data)
    return UserInfoResponse.model_validate(updated_user)


@user_router.delete("/me", status_code=status.HTTP_200_OK)
async def withdraw_user_me(
    user: Annotated[User, Depends(get_request_user)],
    auth_service: Annotated[AuthService, Depends(AuthService)],
) -> JSONResponse:
    """회원 탈퇴: deleted_at 기록 + 모든 refresh token 폐기. 실제 데이터 삭제는 삭제 배치에서 처리."""
    await auth_service.withdraw(user)
    resp = JSONResponse(content={"detail": "회원 탈퇴가 완료되었습니다."}, status_code=status.HTTP_200_OK)
    resp.delete_cookie(key=REFRESH_COOKIE_KEY, path=REFRESH_COOKIE_PATH, domain=config.COOKIE_DOMAIN or None)
    return resp


@user_router.get("/me/profile", response_model=LifeProfileResponse | None)
async def get_life_profile(
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[UserManageService, Depends(UserManageService)],
) -> LifeProfileResponse | None:
    """개인 생활정보 조회 (가이드·상담 질문지 개인화에 사용). 아직 등록 전이면 200 + null."""
    profile = await service.get_profile(user)
    return LifeProfileResponse.model_validate(profile) if profile else None


@user_router.put("/me/profile", response_model=LifeProfileResponse)
async def put_life_profile(
    body: LifeProfileRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[UserManageService, Depends(UserManageService)],
) -> LifeProfileResponse:
    """개인 생활정보 등록·수정 (FR-045, NFR-014: 최소 항목만)."""
    return LifeProfileResponse.model_validate(await service.upsert_profile(user, body))
