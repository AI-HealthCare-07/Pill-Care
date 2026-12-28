from typing import Annotated

from pydantic import AfterValidator, BaseModel, EmailStr, Field

from app.core.validators import optional_after_validator, validate_birth_year, validate_password
from app.models.users import REQUIRED_CONSENTS, ConsentType, Gender


class ConsentItem(BaseModel):
    consent_type: ConsentType
    agreed: bool


def check_required_consents(consents: list[ConsentItem]) -> list[ConsentItem]:
    types = [c.consent_type for c in consents]
    if len(types) != len(set(types)):
        raise ValueError("같은 동의 항목이 중복되었습니다.")
    agreed = {c.consent_type for c in consents if c.agreed}
    missing = sorted(REQUIRED_CONSENTS - agreed)
    if missing:
        raise ValueError(f"필수 동의 항목에 동의해야 합니다: {', '.join(missing)}")
    return consents


# 회원가입과 비회원 시작이 같은 기준으로 필수 동의를 확인한다
RequiredConsents = Annotated[list[ConsentItem], Field(min_length=1), AfterValidator(check_required_consents)]


class SignUpRequest(BaseModel):
    email: Annotated[EmailStr, Field(max_length=255)]
    password: Annotated[str, Field(min_length=8, max_length=64), AfterValidator(validate_password)]
    name: Annotated[str, Field(min_length=1, max_length=50)]
    birth_year: Annotated[int | None, Field(None), optional_after_validator(validate_birth_year)]
    gender: Gender | None = None
    consents: RequiredConsents


class DemoRequest(BaseModel):
    consents: RequiredConsents


class SignUpResponse(BaseModel):
    user_id: int
    detail: str


class LoginRequest(BaseModel):
    email: EmailStr
    password: Annotated[str, Field(min_length=1)]


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "Bearer"
    is_demo: bool = False
