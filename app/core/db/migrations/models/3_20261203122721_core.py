from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        CREATE TABLE IF NOT EXISTS "user_life_profiles" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "occupation" VARCHAR(50),
    "work_start_time" TIME,
    "work_end_time" TIME,
    "driving_hours_per_day" DECIMAL(4,1),
    "driving_frequency" VARCHAR(20),
    "alcohol_frequency" VARCHAR(20),
    "updated_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "user_id" BIGINT NOT NULL UNIQUE REFERENCES "users" ("id") ON DELETE CASCADE
);
COMMENT ON COLUMN "user_life_profiles"."driving_frequency" IS 'RARELY: RARELY\nSOMETIMES: SOMETIMES\nWEEKLY_3_PLUS: WEEKLY_3_PLUS\nDAILY: DAILY';
COMMENT ON COLUMN "user_life_profiles"."alcohol_frequency" IS 'NONE: NONE\nMONTHLY_1_2: MONTHLY_1_2\nWEEKLY_1_2: WEEKLY_1_2\nWEEKLY_3_PLUS: WEEKLY_3_PLUS';
        CREATE TABLE IF NOT EXISTS "drugs" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "item_seq" VARCHAR(20) NOT NULL UNIQUE,
    "product_name" VARCHAR(200) NOT NULL,
    "company" VARCHAR(100),
    "ingredient_code" VARCHAR(20),
    "ingredient_name" VARCHAR(300),
    "dosage_form" VARCHAR(30),
    "class_name" VARCHAR(100),
    "edi_code" VARCHAR(20),
    "is_prescription" BOOL NOT NULL DEFAULT False,
    "efficacy" TEXT,
    "dosage" TEXT,
    "precautions" TEXT,
    "easy_summary" TEXT,
    "pill_image_url" VARCHAR(500),
    "pill_shape" VARCHAR(30),
    "pill_color" VARCHAR(30),
    "pill_imprint" VARCHAR(50),
    "driving_check_status" VARCHAR(20) NOT NULL DEFAULT 'NOT_ANALYZED',
    "driving_analyzed_at" TIMESTAMPTZ,
    "source_updated_at" DATE,
    "fetched_at" TIMESTAMPTZ,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updated_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS "idx_drugs_product_8d2b3a" ON "drugs" ("product_name");
CREATE INDEX IF NOT EXISTS "idx_drugs_ingredi_199e59" ON "drugs" ("ingredient_code");
COMMENT ON COLUMN "drugs"."driving_check_status" IS 'WARNING_FOUND: WARNING_FOUND\nNO_WARNING_TEXT: NO_WARNING_TEXT\nNOT_ANALYZED: NOT_ANALYZED';
        CREATE TABLE IF NOT EXISTS "drug_aliases" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "alias" VARCHAR(200) NOT NULL,
    "alias_normalized" VARCHAR(200) NOT NULL,
    "alias_type" VARCHAR(20) NOT NULL,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "drug_id" BIGINT NOT NULL REFERENCES "drugs" ("id") ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS "idx_drug_aliase_alias_n_426a4d" ON "drug_aliases" ("alias_normalized");
CREATE INDEX IF NOT EXISTS "idx_drug_aliase_drug_id_0bb7dc" ON "drug_aliases" ("drug_id");
COMMENT ON COLUMN "drug_aliases"."alias_type" IS 'SHORT_NAME: SHORT_NAME\nOCR_TYPO: OCR_TYPO\nUSER_CORRECTED: USER_CORRECTED';
        CREATE TABLE IF NOT EXISTS "drug_dosages" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "target_text" VARCHAR(100),
    "dose_min" DECIMAL(8,2),
    "dose_max" DECIMAL(8,2),
    "dose_unit" VARCHAR(20),
    "times_min" SMALLINT,
    "times_max" SMALLINT,
    "route" VARCHAR(30),
    "condition_text" VARCHAR(300),
    "source_text" TEXT NOT NULL,
    "extracted_by" VARCHAR(10) NOT NULL,
    "verified" BOOL NOT NULL DEFAULT False,
    "source_updated_at" DATE,
    "drug_id" BIGINT NOT NULL REFERENCES "drugs" ("id") ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS "idx_drug_dosage_drug_id_b4cd82" ON "drug_dosages" ("drug_id");
COMMENT ON COLUMN "drug_dosages"."extracted_by" IS 'RULE: RULE\nLLM: LLM\nMANUAL: MANUAL';
COMMENT ON TABLE "drug_dosages" IS '허가 용법·용량을 구조화한 값 (개인 처방 용량은 medications).';
        CREATE TABLE IF NOT EXISTS "drug_driving_warnings" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "warning_type" VARCHAR(20) NOT NULL,
    "source_field" VARCHAR(30) NOT NULL,
    "source_text" TEXT NOT NULL,
    "start_offset" INT NOT NULL,
    "end_offset" INT NOT NULL,
    "summary" TEXT,
    "detected_by" VARCHAR(10) NOT NULL,
    "verified" BOOL NOT NULL DEFAULT False,
    "source_updated_at" DATE,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "drug_id" BIGINT NOT NULL REFERENCES "drugs" ("id") ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS "idx_drug_drivin_drug_id_0a55a0" ON "drug_driving_warnings" ("drug_id");
COMMENT ON COLUMN "drug_driving_warnings"."warning_type" IS 'AVOID_DRIVING: AVOID_DRIVING\nDROWSINESS: DROWSINESS\nDIZZINESS_VISION: DIZZINESS_VISION';
COMMENT ON COLUMN "drug_driving_warnings"."detected_by" IS 'RULE: RULE\nLLM: LLM\nMANUAL: MANUAL';
        CREATE TABLE IF NOT EXISTS "drug_ingredients" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "ingredient_code" VARCHAR(20),
    "ingredient_name" VARCHAR(200) NOT NULL,
    "amount" DECIMAL(10,3),
    "unit" VARCHAR(10),
    "drug_id" BIGINT NOT NULL REFERENCES "drugs" ("id") ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS "idx_drug_ingred_ingredi_77d396" ON "drug_ingredients" ("ingredient_code");
CREATE INDEX IF NOT EXISTS "idx_drug_ingred_drug_id_63036c" ON "drug_ingredients" ("drug_id");
        CREATE TABLE IF NOT EXISTS "health_contents" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "title" VARCHAR(200) NOT NULL,
    "body" TEXT NOT NULL,
    "source_name" VARCHAR(100) NOT NULL,
    "source_url" VARCHAR(500),
    "license" VARCHAR(30),
    "fetched_at" TIMESTAMPTZ
);
        CREATE TABLE IF NOT EXISTS "medications" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "raw_name" VARCHAR(200) NOT NULL,
    "match_status" VARCHAR(20) NOT NULL,
    "match_score" DECIMAL(4,3),
    "match_candidates" JSONB,
    "confirmed_at" TIMESTAMPTZ,
    "prescription_text" VARCHAR(300),
    "dose_per_time" DECIMAL(6,2),
    "dose_per_time_max" DECIMAL(6,2),
    "dose_unit" VARCHAR(20),
    "times_per_day" SMALLINT,
    "times_per_day_max" SMALLINT,
    "route" VARCHAR(30),
    "total_days" SMALLINT,
    "condition_text" VARCHAR(300),
    "start_date" DATE,
    "end_date" DATE,
    "is_active" BOOL NOT NULL DEFAULT False,
    "input_method" VARCHAR(10) NOT NULL,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updated_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "document_id" BIGINT REFERENCES "documents" ("id") ON DELETE SET NULL,
    "drug_id" BIGINT REFERENCES "drugs" ("id") ON DELETE SET NULL,
    "user_id" BIGINT NOT NULL REFERENCES "users" ("id") ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS "idx_medications_documen_9d4719" ON "medications" ("document_id");
CREATE INDEX IF NOT EXISTS "idx_medications_drug_id_2eb8ba" ON "medications" ("drug_id");
CREATE INDEX IF NOT EXISTS "idx_medications_user_id_4b4ec3" ON "medications" ("user_id");
COMMENT ON COLUMN "medications"."match_status" IS 'AUTO_MATCHED: AUTO_MATCHED\nNEEDS_CONFIRM: NEEDS_CONFIRM\nCONFIRMED: CONFIRMED\nUNMATCHED: UNMATCHED';
COMMENT ON COLUMN "medications"."input_method" IS 'OCR: OCR\nSEARCH: SEARCH\nMANUAL: MANUAL';
COMMENT ON TABLE "medications" IS '사용자 개인의 복약 항목 (처방 용량·기간). 약 공통 정보는 drugs.';
        CREATE TABLE IF NOT EXISTS "medication_corrections" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "field" VARCHAR(30) NOT NULL,
    "before_value" VARCHAR(300),
    "after_value" VARCHAR(300),
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "medication_id" BIGINT NOT NULL REFERENCES "medications" ("id") ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS "idx_medication__medicat_907664" ON "medication_corrections" ("medication_id");
COMMENT ON TABLE "medication_corrections" IS '사용자가 OCR 결과를 고친 기록 (OCR·매칭 개선 근거).';
        CREATE TABLE IF NOT EXISTS "consult_questionnaires" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "discomfort_text" TEXT,
    "other_medications_text" TEXT,
    "input_snapshot" JSONB NOT NULL,
    "questions" JSONB,
    "card_content" JSONB,
    "safety_passed" BOOL NOT NULL DEFAULT False,
    "model" VARCHAR(50) NOT NULL,
    "prompt_version" VARCHAR(20) NOT NULL,
    "latency_ms" INT,
    "status" VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    "error_message" TEXT,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "user_id" BIGINT NOT NULL REFERENCES "users" ("id") ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS "idx_consult_que_user_id_ef0026" ON "consult_questionnaires" ("user_id");
COMMENT ON COLUMN "consult_questionnaires"."status" IS 'PENDING: PENDING\nPROCESSING: PROCESSING\nDONE: DONE\nFAILED: FAILED';
COMMENT ON TABLE "consult_questionnaires" IS '의료진 상담용 질문지·카드 (FR 상담 질문지).';
        CREATE TABLE IF NOT EXISTS "guides" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "input_hash" VARCHAR(64) NOT NULL,
    "input_snapshot" JSONB NOT NULL,
    "content" JSONB,
    "model" VARCHAR(50) NOT NULL,
    "prompt_version" VARCHAR(20) NOT NULL,
    "temperature" DECIMAL(3,2),
    "latency_ms" INT,
    "status" VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    "error_message" TEXT,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "regenerated_from_id" BIGINT REFERENCES "guides" ("id") ON DELETE SET NULL,
    "user_id" BIGINT NOT NULL REFERENCES "users" ("id") ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS "idx_guides_user_id_0c721d" ON "guides" ("user_id");
CREATE INDEX IF NOT EXISTS "idx_guides_input_h_990bad" ON "guides" ("input_hash", "prompt_version", "model");
COMMENT ON COLUMN "guides"."status" IS 'PENDING: PENDING\nPROCESSING: PROCESSING\nDONE: DONE\nFAILED: FAILED';
        CREATE TABLE IF NOT EXISTS "guide_feedback" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "rating" VARCHAR(10) NOT NULL,
    "reason" VARCHAR(30),
    "comment" TEXT,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "guide_id" BIGINT NOT NULL REFERENCES "guides" ("id") ON DELETE CASCADE,
    "user_id" BIGINT REFERENCES "users" ("id") ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS "idx_guide_feedb_guide_i_b4bc80" ON "guide_feedback" ("guide_id");
COMMENT ON COLUMN "guide_feedback"."rating" IS 'UP: UP\nDOWN: DOWN';
COMMENT ON COLUMN "guide_feedback"."reason" IS 'HARD_TO_UNDERSTAND: HARD_TO_UNDERSTAND\nWRONG_INFO: WRONG_INFO\nNOT_HELPFUL: NOT_HELPFUL';
        CREATE TABLE IF NOT EXISTS "guide_sources" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "source_type" VARCHAR(20) NOT NULL,
    "dosage_id" BIGINT REFERENCES "drug_dosages" ("id") ON DELETE SET NULL,
    "driving_warning_id" BIGINT REFERENCES "drug_driving_warnings" ("id") ON DELETE SET NULL,
    "drug_id" BIGINT REFERENCES "drugs" ("id") ON DELETE SET NULL,
    "guide_id" BIGINT NOT NULL REFERENCES "guides" ("id") ON DELETE CASCADE,
    "health_content_id" BIGINT REFERENCES "health_contents" ("id") ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS "idx_guide_sourc_guide_i_5de3e4" ON "guide_sources" ("guide_id");
COMMENT ON COLUMN "guide_sources"."source_type" IS 'DRUG: DRUG\nDOSAGE: DOSAGE\nDRIVING_WARNING: DRIVING_WARNING\nHEALTH_INFO: HEALTH_INFO';
COMMENT ON TABLE "guide_sources" IS '가이드 근거. drug/dosage/driving_warning/health_content 중 정확히 하나만 채움 (코드에서 보장).';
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
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updated_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "document_id" BIGINT REFERENCES "documents" ("id") ON DELETE SET NULL,
    "guide_id" BIGINT REFERENCES "guides" ("id") ON DELETE SET NULL,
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
    "dosage_id" BIGINT REFERENCES "drug_dosages" ("id") ON DELETE SET NULL,
    "driving_warning_id" BIGINT REFERENCES "drug_driving_warnings" ("id") ON DELETE SET NULL,
    "drug_id" BIGINT REFERENCES "drugs" ("id") ON DELETE SET NULL,
    "health_content_id" BIGINT REFERENCES "health_contents" ("id") ON DELETE SET NULL,
    "message_id" BIGINT NOT NULL REFERENCES "chat_messages" ("id") ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS "idx_message_sou_message_235e78" ON "message_sources" ("message_id");
COMMENT ON COLUMN "message_sources"."source_type" IS 'DRUG: DRUG\nDOSAGE: DOSAGE\nDRIVING_WARNING: DRIVING_WARNING\nHEALTH_INFO: HEALTH_INFO';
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
COMMENT ON COLUMN "voice_command_logs"."result" IS 'MATCHED: MATCHED\nINVALID_NUMBER: INVALID_NUMBER\nNOT_RECOGNIZED: NOT_RECOGNIZED';
        CREATE TABLE IF NOT EXISTS "data_sync_logs" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "source_name" VARCHAR(100) NOT NULL,
    "started_at" TIMESTAMPTZ NOT NULL,
    "finished_at" TIMESTAMPTZ,
    "rows_upserted" INT NOT NULL DEFAULT 0,
    "rows_failed" INT NOT NULL DEFAULT 0,
    "status" VARCHAR(10) NOT NULL,
    "error_message" TEXT
);
COMMENT ON COLUMN "data_sync_logs"."status" IS 'SUCCESS: SUCCESS\nPARTIAL: PARTIAL\nFAILED: FAILED';
        CREATE TABLE IF NOT EXISTS "external_api_logs" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "provider" VARCHAR(20) NOT NULL,
    "endpoint" VARCHAR(100) NOT NULL,
    "success" BOOL NOT NULL,
    "status_code" INT,
    "latency_ms" INT,
    "error_message" TEXT,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "user_id" BIGINT REFERENCES "users" ("id") ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS "idx_external_ap_created_b91116" ON "external_api_logs" ("created_at");
COMMENT ON COLUMN "external_api_logs"."provider" IS 'CLOVA_OCR: CLOVA_OCR\nCLAUDE: CLAUDE\nOPENAI_EMBEDDING: OPENAI_EMBEDDING\nMFDS_API: MFDS_API';"""


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        DROP TABLE IF EXISTS "drug_ingredients";
        DROP TABLE IF EXISTS "drug_driving_warnings";
        DROP TABLE IF EXISTS "drugs";
        DROP TABLE IF EXISTS "guide_feedback";
        DROP TABLE IF EXISTS "drug_aliases";
        DROP TABLE IF EXISTS "medication_corrections";
        DROP TABLE IF EXISTS "guides";
        DROP TABLE IF EXISTS "message_feedback";
        DROP TABLE IF EXISTS "message_sources";
        DROP TABLE IF EXISTS "data_sync_logs";
        DROP TABLE IF EXISTS "chat_preset_questions";
        DROP TABLE IF EXISTS "health_contents";
        DROP TABLE IF EXISTS "chat_messages";
        DROP TABLE IF EXISTS "chat_sessions";
        DROP TABLE IF EXISTS "drug_dosages";
        DROP TABLE IF EXISTS "voice_command_logs";
        DROP TABLE IF EXISTS "consult_questionnaires";
        DROP TABLE IF EXISTS "guide_sources";
        DROP TABLE IF EXISTS "external_api_logs";
        DROP TABLE IF EXISTS "user_life_profiles";
        DROP TABLE IF EXISTS "medications";"""


MODELS_STATE = (
    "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"
)
