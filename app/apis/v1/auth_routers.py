from datetime import UTC
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, HTTPException, status
from fastapi.responses import JSONResponse

from app.core import config
from app.core.config import Env
from app.dtos.auth import DemoRequest, LoginRequest, SignUpRequest, SignUpResponse, TokenResponse
from app.services.auth import AuthService, TokenPair

auth_router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE_KEY = "refresh_token"
# refresh token 쿠키는 인증 API에만 전송되도록 경로를 제한
REFRESH_COOKIE_PATH = "/api/v1/auth"


def _token_response(tokens: TokenPair, *, is_demo: bool, status_code: int) -> JSONResponse:
    resp = JSONResponse(
        content=TokenResponse(access_token=tokens.access_token, is_demo=is_demo).model_dump(),
        status_code=status_code,
    )
    resp.set_cookie(
        key=REFRESH_COOKIE_KEY,
        value=tokens.refresh_token,
        httponly=True,
        secure=config.ENV == Env.PROD,
        samesite="lax",
        domain=config.COOKIE_DOMAIN or None,
        path=REFRESH_COOKIE_PATH,
        expires=tokens.refresh_expires_at.astimezone(UTC),
    )
    return resp


@auth_router.post("/signup", response_model=SignUpResponse, status_code=status.HTTP_201_CREATED)
async def signup(
    request: SignUpRequest,
    auth_service: Annotated[AuthService, Depends(AuthService)],
) -> SignUpResponse:
    user = await auth_service.signup(request)
    return SignUpResponse(user_id=user.id, detail="회원가입이 완료되었습니다.")


@auth_router.post("/login", response_model=TokenResponse, status_code=status.HTTP_200_OK)
async def login(
    request: LoginRequest,
    auth_service: Annotated[AuthService, Depends(AuthService)],
) -> JSONResponse:
    user = await auth_service.authenticate(request)
    tokens = await auth_service.issue_tokens(user)
    return _token_response(tokens, is_demo=False, status_code=status.HTTP_200_OK)


@auth_router.post("/demo", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def demo_login(
    auth_service: Annotated[AuthService, Depends(AuthService)],
    request: DemoRequest | None = None,
) -> JSONResponse:
    """'데모 계정으로 둘러보기': 임시 사용자(is_demo=True)를 만들고 토큰을 발급한다."""
    user = await auth_service.create_demo_user(request.consents if request else [])
    tokens = await auth_service.issue_tokens(user)
    return _token_response(tokens, is_demo=True, status_code=status.HTTP_201_CREATED)


@auth_router.post("/token/refresh", response_model=TokenResponse, status_code=status.HTTP_200_OK)
async def token_refresh(
    auth_service: Annotated[AuthService, Depends(AuthService)],
    refresh_token: Annotated[str | None, Cookie()] = None,
) -> JSONResponse:
    if not refresh_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="refresh token이 없습니다.")
    user, tokens = await auth_service.rotate_refresh_token(refresh_token)
    return _token_response(tokens, is_demo=user.is_demo, status_code=status.HTTP_200_OK)


@auth_router.post("/logout", status_code=status.HTTP_200_OK)
async def logout(
    auth_service: Annotated[AuthService, Depends(AuthService)],
    refresh_token: Annotated[str | None, Cookie()] = None,
) -> JSONResponse:
    await auth_service.logout(refresh_token)
    resp = JSONResponse(content={"detail": "로그아웃되었습니다."}, status_code=status.HTTP_200_OK)
    resp.delete_cookie(key=REFRESH_COOKIE_KEY, path=REFRESH_COOKIE_PATH, domain=config.COOKIE_DOMAIN or None)
    return resp
