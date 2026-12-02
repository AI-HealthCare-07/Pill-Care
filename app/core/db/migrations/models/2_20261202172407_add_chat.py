from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        CREATE TABLE IF NOT EXISTS "chat_sessions" (
    "id" UUID NOT NULL PRIMARY KEY,
    "session_token" VARCHAR(64),
    "guide_id" VARCHAR(64),
    "title" VARCHAR(200),
    "summary" TEXT,
    "state" JSONB NOT NULL,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updated_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "user_id" BIGINT REFERENCES "users" ("id") ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS "idx_chat_sessio_session_a840b9" ON "chat_sessions" ("session_token");
        CREATE TABLE IF NOT EXISTS "chat_messages" (
    "id" UUID NOT NULL PRIMARY KEY,
    "role" VARCHAR(9) NOT NULL,
    "input_type" VARCHAR(6),
    "content" TEXT NOT NULL,
    "safety_flag" VARCHAR(9),
    "is_within_scope" BOOL NOT NULL DEFAULT True,
    "extracted" JSONB,
    "engine" VARCHAR(50),
    "latency_ms" INT,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "session_id" UUID NOT NULL REFERENCES "chat_sessions" ("id") ON DELETE CASCADE
);
COMMENT ON COLUMN "chat_messages"."role" IS 'USER: USER\nASSISTANT: ASSISTANT';
COMMENT ON COLUMN "chat_messages"."input_type" IS 'TEXT: TEXT\nBUTTON: BUTTON\nVOICE: VOICE';
COMMENT ON COLUMN "chat_messages"."safety_flag" IS 'ESCALATED: ESCALATED\nREFUSED: REFUSED';
        CREATE TABLE IF NOT EXISTS "message_feedback" (
    "id" UUID NOT NULL PRIMARY KEY,
    "rating" VARCHAR(4) NOT NULL,
    "reason" VARCHAR(18),
    "comment" TEXT,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "message_id" UUID NOT NULL UNIQUE REFERENCES "chat_messages" ("id") ON DELETE CASCADE
);
COMMENT ON COLUMN "message_feedback"."rating" IS 'UP: UP\nDOWN: DOWN';
COMMENT ON COLUMN "message_feedback"."reason" IS 'HARD_TO_UNDERSTAND: HARD_TO_UNDERSTAND\nWRONG_INFO: WRONG_INFO\nNOT_HELPFUL: NOT_HELPFUL';
        CREATE TABLE IF NOT EXISTS "message_sources" (
    "id" SERIAL NOT NULL PRIMARY KEY,
    "item_seq" VARCHAR(20) NOT NULL,
    "text_id" BIGINT,
    "dosage_id" BIGINT,
    "section" VARCHAR(20),
    "item_name" VARCHAR(500) NOT NULL,
    "source_name" VARCHAR(100) NOT NULL,
    "excerpt" TEXT NOT NULL,
    "message_id" UUID NOT NULL REFERENCES "chat_messages" ("id") ON DELETE CASCADE
);"""


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        DROP TABLE IF EXISTS "message_sources";
        DROP TABLE IF EXISTS "chat_sessions";
        DROP TABLE IF EXISTS "message_feedback";
        DROP TABLE IF EXISTS "chat_messages";"""


MODELS_STATE = (
    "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"
    "6qExYc/P3zv+9BsTI="
)
