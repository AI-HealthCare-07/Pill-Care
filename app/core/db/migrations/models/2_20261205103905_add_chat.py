from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        CREATE TABLE IF NOT EXISTS "chat_preset_questions" (
    "id" SERIAL NOT NULL PRIMARY KEY,
    "order_no" SMALLINT NOT NULL UNIQUE,
    "question_text" VARCHAR(200) NOT NULL,
    "is_active" BOOL NOT NULL DEFAULT True
);
        CREATE TABLE IF NOT EXISTS "chat_sessions" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "title" VARCHAR(100),
    "summary" TEXT,
    "state" JSONB NOT NULL,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updated_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "user_id" BIGINT NOT NULL REFERENCES "users" ("id") ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS "idx_chat_sessio_user_id_c5155e" ON "chat_sessions" ("user_id");
        CREATE TABLE IF NOT EXISTS "chat_messages" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "role" VARCHAR(10) NOT NULL,
    "input_type" VARCHAR(10),
    "content" TEXT NOT NULL,
    "sources" JSONB,
    "safety_flag" VARCHAR(20),
    "extracted" JSONB,
    "model" VARCHAR(50),
    "input_tokens" INT,
    "output_tokens" INT,
    "latency_ms" INT,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "preset_question_id" INT REFERENCES "chat_preset_questions" ("id") ON DELETE SET NULL,
    "session_id" BIGINT NOT NULL REFERENCES "chat_sessions" ("id") ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS "idx_chat_messag_session_f7a29e" ON "chat_messages" ("session_id");
COMMENT ON COLUMN "chat_messages"."role" IS 'USER: USER\nASSISTANT: ASSISTANT';
COMMENT ON COLUMN "chat_messages"."input_type" IS 'TEXT: TEXT\nBUTTON: BUTTON\nVOICE: VOICE';
COMMENT ON COLUMN "chat_messages"."safety_flag" IS 'ESCALATED: ESCALATED\nREFUSED: REFUSED';
        CREATE TABLE IF NOT EXISTS "message_feedback" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "rating" VARCHAR(10) NOT NULL,
    "reason" VARCHAR(30),
    "comment" TEXT,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "message_id" BIGINT NOT NULL REFERENCES "chat_messages" ("id") ON DELETE CASCADE,
    "user_id" BIGINT REFERENCES "users" ("id") ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS "idx_message_fee_message_5d7575" ON "message_feedback" ("message_id");
COMMENT ON COLUMN "message_feedback"."rating" IS 'UP: UP\nDOWN: DOWN';
COMMENT ON COLUMN "message_feedback"."reason" IS 'HARD_TO_UNDERSTAND: HARD_TO_UNDERSTAND\nWRONG_INFO: WRONG_INFO\nNOT_HELPFUL: NOT_HELPFUL';
        CREATE TABLE IF NOT EXISTS "message_sources" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "source_type" VARCHAR(20) NOT NULL,
    "excerpt" TEXT,
    "dosage_id" BIGINT REFERENCES "drug_dosages" ("id") ON DELETE SET NULL,
    "driving_warning_id" BIGINT REFERENCES "drug_driving_warnings" ("id") ON DELETE SET NULL,
    "drug_id" BIGINT REFERENCES "drugs" ("id") ON DELETE SET NULL,
    "message_id" BIGINT NOT NULL REFERENCES "chat_messages" ("id") ON DELETE CASCADE,
    "text_id" BIGINT REFERENCES "drug_texts" ("id") ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS "idx_message_sou_message_235e78" ON "message_sources" ("message_id");
COMMENT ON COLUMN "message_sources"."source_type" IS 'DRUG: DRUG\nDOSAGE: DOSAGE\nDRIVING_WARNING: DRIVING_WARNING\nHEALTH_INFO: HEALTH_INFO\nDRUG_TEXT: DRUG_TEXT';
        CREATE TABLE IF NOT EXISTS "voice_command_logs" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "recognized_text" VARCHAR(100) NOT NULL,
    "parsed_number" SMALLINT,
    "result" VARCHAR(20) NOT NULL,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "message_id" BIGINT REFERENCES "chat_messages" ("id") ON DELETE SET NULL,
    "preset_question_id" INT REFERENCES "chat_preset_questions" ("id") ON DELETE SET NULL,
    "session_id" BIGINT REFERENCES "chat_sessions" ("id") ON DELETE SET NULL,
    "user_id" BIGINT NOT NULL REFERENCES "users" ("id") ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS "idx_voice_comma_user_id_c4dda5" ON "voice_command_logs" ("user_id");
COMMENT ON COLUMN "voice_command_logs"."result" IS 'MATCHED: MATCHED\nINVALID_NUMBER: INVALID_NUMBER\nNOT_RECOGNIZED: NOT_RECOGNIZED';"""


async def downgrade(db: BaseDBAsyncClient) -> str:
    # 외래키 때문에 참조하는 테이블부터 지운다
    return """
        DROP TABLE IF EXISTS "voice_command_logs";
        DROP TABLE IF EXISTS "message_sources";
        DROP TABLE IF EXISTS "message_feedback";
        DROP TABLE IF EXISTS "chat_messages";
        DROP TABLE IF EXISTS "chat_sessions";
        DROP TABLE IF EXISTS "chat_preset_questions";"""


MODELS_STATE = (
    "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"
    "jyYF0mD1b6erSf/wViQ0Wy"
)
