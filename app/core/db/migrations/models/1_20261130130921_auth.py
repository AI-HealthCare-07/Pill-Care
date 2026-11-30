from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        CREATE TABLE IF NOT EXISTS "refresh_tokens" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "token_hash" VARCHAR(255) NOT NULL UNIQUE,
    "expires_at" TIMESTAMPTZ NOT NULL,
    "revoked_at" TIMESTAMPTZ,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "user_id" BIGINT NOT NULL REFERENCES "users" ("id") ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS "idx_refresh_tok_user_id_9ddaa8" ON "refresh_tokens" ("user_id");
        CREATE TABLE IF NOT EXISTS "user_consents" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "consent_type" VARCHAR(30) NOT NULL,
    "agreed" BOOL NOT NULL,
    "agreed_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "user_id" BIGINT NOT NULL REFERENCES "users" ("id") ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS "idx_user_consen_user_id_ef35ba" ON "user_consents" ("user_id");
COMMENT ON COLUMN "user_consents"."consent_type" IS 'TERMS: TERMS\nPRIVACY: PRIVACY\nSENSITIVE_HEALTH_INFO: SENSITIVE_HEALTH_INFO\nAI_NOTICE: AI_NOTICE\nAGE_14_PLUS: AGE_14_PLUS\nLIFE_INFO_USE: LIFE_INFO_USE\nMARKETING: MARKETING';
        ALTER TABLE "users" ADD "is_demo" BOOL NOT NULL DEFAULT False;
        ALTER TABLE "users" ADD "deleted_at" TIMESTAMPTZ;
        ALTER TABLE "users" ADD "tts_enabled" BOOL NOT NULL DEFAULT False;
        ALTER TABLE "users" ADD "password_hash" VARCHAR(255);
        ALTER TABLE "users" ADD "role" VARCHAR(10) NOT NULL DEFAULT 'USER';
        ALTER TABLE "users" ADD "voice_input_enabled" BOOL NOT NULL DEFAULT False;
        ALTER TABLE "users" ADD "birth_year" SMALLINT;
        ALTER TABLE "users" DROP COLUMN "is_active";
        ALTER TABLE "users" DROP COLUMN "last_login";
        ALTER TABLE "users" DROP COLUMN "is_admin";
        ALTER TABLE "users" DROP COLUMN "birthday";
        ALTER TABLE "users" DROP COLUMN "phone_number";
        ALTER TABLE "users" DROP COLUMN "hashed_password";
        ALTER TABLE "users" ALTER COLUMN "email" DROP NOT NULL;
        ALTER TABLE "users" ALTER COLUMN "email" TYPE VARCHAR(255) USING "email"::VARCHAR(255);
        ALTER TABLE "users" ALTER COLUMN "gender" DROP NOT NULL;
        ALTER TABLE "users" ALTER COLUMN "gender" TYPE VARCHAR(10) USING "gender"::VARCHAR(10);
        ALTER TABLE "users" ALTER COLUMN "name" DROP NOT NULL;
        ALTER TABLE "users" ALTER COLUMN "name" TYPE VARCHAR(50) USING "name"::VARCHAR(50);
        COMMENT ON COLUMN "users"."role" IS 'USER: USER\nADMIN: ADMIN';
        CREATE UNIQUE INDEX IF NOT EXISTS "uid_users_email_133a6f" ON "users" ("email");"""


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "users" DROP CONSTRAINT IF EXISTS "users_email_key";
        DROP INDEX IF EXISTS "uid_users_email_133a6f";
        ALTER TABLE "users" ADD "is_active" BOOL NOT NULL DEFAULT True;
        ALTER TABLE "users" ADD "last_login" TIMESTAMPTZ;
        ALTER TABLE "users" ADD "is_admin" BOOL NOT NULL DEFAULT False;
        ALTER TABLE "users" ADD "birthday" DATE NOT NULL;
        ALTER TABLE "users" ADD "phone_number" VARCHAR(11) NOT NULL;
        ALTER TABLE "users" ADD "hashed_password" VARCHAR(128) NOT NULL;
        ALTER TABLE "users" DROP COLUMN "is_demo";
        ALTER TABLE "users" DROP COLUMN "deleted_at";
        ALTER TABLE "users" DROP COLUMN "tts_enabled";
        ALTER TABLE "users" DROP COLUMN "password_hash";
        ALTER TABLE "users" DROP COLUMN "role";
        ALTER TABLE "users" DROP COLUMN "voice_input_enabled";
        ALTER TABLE "users" DROP COLUMN "birth_year";
        ALTER TABLE "users" ALTER COLUMN "email" SET NOT NULL;
        ALTER TABLE "users" ALTER COLUMN "email" TYPE VARCHAR(40) USING "email"::VARCHAR(40);
        ALTER TABLE "users" ALTER COLUMN "gender" SET NOT NULL;
        ALTER TABLE "users" ALTER COLUMN "gender" TYPE VARCHAR(6) USING "gender"::VARCHAR(6);
        ALTER TABLE "users" ALTER COLUMN "name" SET NOT NULL;
        ALTER TABLE "users" ALTER COLUMN "name" TYPE VARCHAR(20) USING "name"::VARCHAR(20);
        DROP TABLE IF EXISTS "user_consents";
        DROP TABLE IF EXISTS "refresh_tokens";"""


MODELS_STATE = (
    "eJztmltv4jgUgP9KlKeu1B1RKKWTt0BDmy2XioTu7gwjyyQuRE1sapu2aMR/XzkXciFQyL"
    "YDdHjJ5djHsb/jy/FxfsoesZHLvqiIOtZYVqSfMoYekhUpk3IqyXAyieVCwOHQ9bPCOM+Q"
    "cQotLivSA3QZOpVkGzGLOhPuECwrEp66rhASi3Hq4FEsmmLnaYoAJyPEx4jKivT9x6kkO9"
    "hGr4hFr5NH8OAg105V1bHFt3054LOJL9Mxb/oZxdeGwCLu1MNx5smMjwle5HYwF9IRwohC"
    "jkTxnE5F9UXtwnZGLQpqGmcJqpjQsdEDnLo80dwNGVgEC34O5sxv4Eh85c/y2Xnt/LJycX"
    "55Ksl+TRaS2jxoXtz2QNEn0DHluZ8OOQxy+Bhjbs+IMlGlJXiNMaT59BIqGYSM0yzCCNg6"
    "hpEghhh3nHei6MFX4CI84qKDl6vVNczu1V7jRu2dlKvVP0RrCIVW0Mc7YVI5SBNgY5BiaG"
    "wBMcx+mADPSqUNAJ6VSisB+mlpgBbBHAVjMA3xL6PbyYeYUMmA7GOH4O+2Y/FTyXUY/7Gf"
    "WNdQFK0WlfYYe3KT8E7a6j9Zro1Wt+5TIIyPqF+KX0Bdns/FlPnwmBj8QjCE1uMLpDZYSi"
    "FlsirvcpJX9rISiOHIZyVaLNoXLiI99EARG5vkEeG8RSaVvnapoUFOwEVWtl9LTt0ZfaJV"
    "52u5XKnUyqXKxWX1vFarXpYWy89y0rp1qK5fi6Uo1WnfXpt8A4MxZONtZta01vtMsB/O++"
    "PXJ/Q6cShiAObMsFeQI+54KB9oWjMD1A5Vv0QPBzfRmnpbM0y1fZeaba9UUxMpZV86y0hP"
    "LjLoF4VIf+vmjSRepW/djpadlBf5zG+yqBOccgIweQHQTjY7EkeilCUpeiaPyC5gybTmO1"
    "gyHAZHQxYypEWRQFvAkGnNwxySMkXQ7mJ3FvajA7Fs2OXXGnbKEAXbugcJpbd9hGImPFgv"
    "YcmHTbNeBt0kFDkjfItmPmwdMw6xhXLghu5nPyxm7yDPo34SSeNPUPiycEuT3YdgYCMX8c"
    "BRUo2GeqXJ8924/T7XHHc/4r3azRcNOnr3hz1u13n3yIOOu41jv1Ao5NNnXZVP4NJPIGMv"
    "hNpbb5GWFN+F6KcI4/n3LVBG+Q+SYHWTMF51dRSvuhTEGzqUj8EMwZw12fCg666cP9OahT"
    "ygHeAMZtJKuXaxmDvFy7rZ0mirrVY0PcbkRgjbeZ6M6HoannpLfkyKXqy9244ot9WWpkji"
    "OsBNLXgL7nKhQPNGceY1YeZsB6XEXTG+34Yc6f66oL3cN7SevExZiBVJXAdYvWrrHUXyb/"
    "vB+Jk4FgIOnkw5QFi0P8+XIsRFEK84YsovIQN+SIj7UeS39TQ3D1PUu91Wah9b1zO+U6ff"
    "rmu9kzMfOXtyHZ5yqRIBUs4KAs5oHsGmwToM2MgjW0JNaB2Bzo+hrt8i1DWxCxo2rXk07E"
    "4NG1Y+tmsQQCpi17Tm8ZBhB4cMWxz5J4+VssfqmaUv1G/e9pALef4fQCsO8/dv5K4Kq2Z/"
    "SWFIKPwvGCLU2QhKOjAWHx0YjqisiA8noK0PE4OkoY7h4k8ZLg5NHLAquIHPlrHjv+9kU+"
    "u1DUXybwN819Pv1ca/ihQ+DLChdQzd1O81cKOpLfMG6J1mV5FyxQOs6qDTNfWGpkiLxwFW"
    "rzVwdg7uWn1DkRIvA9zSm5qvCvqGpkip1wFuq71bzdQ71yKaEz4WCS9UNgkvVFaHFypL4Q"
    "U4omjrDW+s9Au3Zh/mhbzjziwAU8DPSyke3fd925cdf0E4/oLwO/+CMP8Pfsw6IQ=="
)
