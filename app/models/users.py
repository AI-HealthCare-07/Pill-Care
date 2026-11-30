from enum import StrEnum

from tortoise import fields, models


class Gender(StrEnum):
    MALE = "MALE"
    FEMALE = "FEMALE"


class UserRole(StrEnum):
    USER = "USER"
    ADMIN = "ADMIN"


class ConsentType(StrEnum):
    TERMS = "TERMS"
    PRIVACY = "PRIVACY"
    SENSITIVE_HEALTH_INFO = "SENSITIVE_HEALTH_INFO"
    AI_NOTICE = "AI_NOTICE"
    AGE_14_PLUS = "AGE_14_PLUS"
    LIFE_INFO_USE = "LIFE_INFO_USE"
    MARKETING = "MARKETING"


# 회원가입 시 반드시 동의해야 하는 항목 (나머지는 선택)
REQUIRED_CONSENTS: frozenset[ConsentType] = frozenset(
    {
        ConsentType.TERMS,
        ConsentType.PRIVACY,
        ConsentType.SENSITIVE_HEALTH_INFO,
        ConsentType.AI_NOTICE,
        ConsentType.AGE_14_PLUS,
    }
)


class User(models.Model):
    id = fields.BigIntField(primary_key=True)
    # 데모 사용자는 이메일·비밀번호 없이 생성되므로 nullable
    email = fields.CharField(max_length=255, null=True, unique=True)
    password_hash = fields.CharField(max_length=255, null=True)
    name = fields.CharField(max_length=50, null=True)
    birth_year = fields.SmallIntField(null=True)
    gender = fields.CharEnumField(enum_type=Gender, max_length=10, null=True)
    role = fields.CharEnumField(enum_type=UserRole, max_length=10, default=UserRole.USER)
    voice_input_enabled = fields.BooleanField(default=False)
    tts_enabled = fields.BooleanField(default=False)
    is_demo = fields.BooleanField(default=False)
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)
    # 탈퇴 시 즉시 삭제하지 않고 시각만 기록 (삭제 배치에서 정리)
    deleted_at = fields.DatetimeField(null=True)

    refresh_tokens: fields.ReverseRelation["RefreshToken"]
    consents: fields.ReverseRelation["UserConsent"]

    class Meta:
        table = "users"

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None


class RefreshToken(models.Model):
    id = fields.BigIntField(primary_key=True)
    user: fields.ForeignKeyRelation[User] = fields.ForeignKeyField(
        "models.User", related_name="refresh_tokens", on_delete=fields.CASCADE, db_index=True
    )
    # 토큰 원문은 저장하지 않고 SHA-256 해시만 저장 (DB 유출 대비)
    token_hash = fields.CharField(max_length=255, unique=True)
    expires_at = fields.DatetimeField()
    revoked_at = fields.DatetimeField(null=True)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "refresh_tokens"


class UserConsent(models.Model):
    id = fields.BigIntField(primary_key=True)
    user: fields.ForeignKeyRelation[User] = fields.ForeignKeyField(
        "models.User", related_name="consents", on_delete=fields.CASCADE, db_index=True
    )
    consent_type = fields.CharEnumField(enum_type=ConsentType, max_length=30)
    agreed = fields.BooleanField()
    agreed_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "user_consents"
