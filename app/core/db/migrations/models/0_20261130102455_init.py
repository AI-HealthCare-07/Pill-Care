from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        CREATE TABLE IF NOT EXISTS "aerich" (
    "id" SERIAL NOT NULL PRIMARY KEY,
    "version" VARCHAR(255) NOT NULL,
    "app" VARCHAR(100) NOT NULL,
    "content" JSONB NOT NULL
);
CREATE TABLE IF NOT EXISTS "users" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "email" VARCHAR(40) NOT NULL,
    "hashed_password" VARCHAR(128) NOT NULL,
    "name" VARCHAR(20) NOT NULL,
    "gender" VARCHAR(6) NOT NULL,
    "birthday" DATE NOT NULL,
    "phone_number" VARCHAR(11) NOT NULL,
    "is_active" BOOL NOT NULL DEFAULT True,
    "is_admin" BOOL NOT NULL DEFAULT False,
    "last_login" TIMESTAMPTZ,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updated_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
COMMENT ON COLUMN "users"."gender" IS 'MALE: MALE\nFEMALE: FEMALE';"""


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        """


MODELS_STATE = (
    "eJztmFtv2jAUgP9KlKdOYhMJ1/EGLV2ZCkwt3aZ2VWQSN1h17NR22qKK/z7ZAXJPoeoGTH"
    "sh5FyScz6fnOPkRfeoAzH/1IUM2TO9o73oBHhQ72gpTUXTge9HcikQYIqVKYhsplwwYAu9"
    "o90BzGFF0x3IbYZ8gSjROxoJMJZCanPBEHEjUUDQQwAtQV0oZpDpHe3mtqLpiDjwGfLVqX"
    "9v3SGInUSoyJH3VnJLzH0lGxBxqgzl3aaWTXHgkcjYn4sZJWtrRISUupBABgSUlxcskOHL"
    "6JZ5rjIKI41MwhBjPg68AwEWsXQ3ZGBTIvkhIrhK0JV3+Wga9Va9XWvW2xVNV5GsJa1FmF"
    "6Ue+ioCIwm+kLpgQChhcIYcXuEjMuQMvCOZ4Dl04u5pBBywdIIV8DKGK4EEcSocN6Jogee"
    "LQyJK2SBm41GCbPv3Yvjs+7FkdlofJDZUAbssMZHS5UZ6iTYCKR8NLaAuDQ/TIBGtboBQK"
    "NaLQSodEmANiUChs9gEuLXy/EoH2LMJQXyiiBKbhxki4qGERe3+4m1hKLMWgbtcf6A4/CO"
    "ht2faa7H5+OeokC5cJm6irpAT18sZMu8u489/FIwBfb9E2COldFQkxbZZlWe6aUlgABXsZ"
    "IZy/yWQ+SKq4aeGS5KXjpaAg4Z36/J0kPuPzRcPptmrdYyq7Vmu1FvtRrt6nrKZFVl46Y3"
    "+CInTqI2Xx9B0AMIb9M71w6H2T3rmzTPenHvrGda5wzwGXQsH3D+RFlOvRazzHE9TKqG2d"
    "5kJpnt4pkkdUmw6rgFzZX9YSI0NylMs7gwzUxhupA4YXvPEuyTwFMUB4QLQGyYoRl575in"
    "Puye9zua/P1FTvvhWXjU38C5uQHmZiHlZhryFDExc8A8i/kECJhfqHGfFFwHCCiQBz/JP/"
    "tZtiX8TrqTfoqPP6MEWiTwpkWlmM8o7XeYD7VhbNIWjeKuaKTrDXEL2AI95nTGHqUYAlKw"
    "MYr7pWBOKcV/iuZ60/TetdYbj88TW/TeILX5GV0Ne/2Lo5Auf8BIJPZESaaOh3Lew19Fun"
    "L7i0S33X3vBCkGXFiYunlQT5Y9Lp9q0rOsPco/G0BeVuB+dMjJYNi/nHSH3xKcZd+UGlNJ"
    "5ylpZhytL6L9GEzONHmqXY9H/fRL6Npucq3LmEAgqEXokwWceNor8UqU/DDAoERrgZxvA+"
    "ULmfR8h4XcRTdnEDhjgufLOjqQlV2WfOnCBr7zxoVNev5f2J0urAp+p1+ZFr8BJxvmAA=="
)
