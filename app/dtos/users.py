from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field

from app.core.validators import optional_after_validator, validate_birth_year
from app.dtos.base import BaseSerializerModel
from app.models.users import Gender, UserRole


class UserUpdateRequest(BaseModel):
    name: Annotated[str | None, Field(None, min_length=1, max_length=50)]
    birth_year: Annotated[int | None, Field(None), optional_after_validator(validate_birth_year)]
    gender: Gender | None = None
    voice_input_enabled: bool | None = None
    tts_enabled: bool | None = None


class UserInfoResponse(BaseSerializerModel):
    id: int
    email: str | None
    name: str | None
    birth_year: int | None
    gender: Gender | None
    role: UserRole
    voice_input_enabled: bool
    tts_enabled: bool
    is_demo: bool
    created_at: datetime
