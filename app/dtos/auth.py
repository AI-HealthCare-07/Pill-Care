from typing import Annotated

from pydantic import AfterValidator, BaseModel, EmailStr, Field, field_validator

from app.core.validators import optional_after_validator, validate_birth_year, validate_password
from app.models.users import REQUIRED_CONSENTS, ConsentType, Gender


class ConsentItem(BaseModel):
    consent_type: ConsentType
    agreed: bool


class SignUpRequest(BaseModel):
    email: Annotated[EmailStr, Field(max_length=255)]
    password: Annotated[str, Field(min_length=8, max_length=64), AfterValidator(validate_password)]
    name: Annotated[str, Field(min_length=1, max_length=50)]
    birth_year: Annotated[int | None, Field(None), optional_after_validator(validate_birth_year)]
    gender: Gender | None = None
    consents: Annotated[list[ConsentItem], Field(min_length=1)]

    @field_validator("consents")
    @classmethod
    def check_required_consents(cls, consents: list[ConsentItem]) -> list[ConsentItem]:
        types = [c.consent_type for c in consents]
        if len(types) != len(set(types)):
            raise ValueError("같은 동의 항목이 중복되었습니다.")
        agreed = {c.consent_type for c in consents if c.agreed}
        missing = sorted(REQUIRED_CONSENTS - agreed)
        if missing:
            raise ValueError(f"필수 동의 항목에 동의해야 합니다: {', '.join(missing)}")
        return consents


class DemoRequest(BaseModel):
    consents: list[ConsentItem] = []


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
