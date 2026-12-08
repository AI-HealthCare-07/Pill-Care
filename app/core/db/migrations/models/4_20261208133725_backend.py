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
        CREATE TABLE IF NOT EXISTS "documents" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "upload_group_id" UUID NOT NULL,
    "doc_type" VARCHAR(20) NOT NULL,
    "mime_type" VARCHAR(50) NOT NULL,
    "file_size" INT NOT NULL,
    "institution_name" VARCHAR(100),
    "issued_date" DATE,
    "status" VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    "quality_status" VARCHAR(20),
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "deleted_at" TIMESTAMPTZ,
    "user_id" BIGINT NOT NULL REFERENCES "users" ("id") ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS "idx_documents_upload__4aaf55" ON "documents" ("upload_group_id");
CREATE INDEX IF NOT EXISTS "idx_documents_user_id_a6d509" ON "documents" ("user_id");
COMMENT ON COLUMN "documents"."doc_type" IS 'PRESCRIPTION: PRESCRIPTION\nPILL_ENVELOPE: PILL_ENVELOPE\nDRUG_PACKAGE: DRUG_PACKAGE\nOTHER: OTHER';
COMMENT ON COLUMN "documents"."status" IS 'PENDING: PENDING\nPROCESSING: PROCESSING\nDONE: DONE\nFAILED: FAILED';
COMMENT ON COLUMN "documents"."quality_status" IS 'OK: OK\nLOW_QUALITY: LOW_QUALITY';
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
        CREATE TABLE IF NOT EXISTS "health_contents" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "title" VARCHAR(200) NOT NULL,
    "body" TEXT NOT NULL,
    "source_name" VARCHAR(100) NOT NULL,
    "source_url" VARCHAR(500),
    "license" VARCHAR(30),
    "fetched_at" TIMESTAMPTZ
);
COMMENT ON TABLE "health_contents" IS '생활 가이드 근거로 쓰는 건강정보 (의약품 DB에 없는 테이블이라 가이드 쪽에 둠).';
        CREATE TABLE IF NOT EXISTS "ocr_results" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "engine" VARCHAR(30) NOT NULL,
    "raw_response" JSONB,
    "full_text" TEXT,
    "avg_confidence" DECIMAL(4,3),
    "parsed_json" JSONB,
    "parse_model" VARCHAR(50),
    "prompt_version" VARCHAR(20),
    "ocr_ms" INT,
    "parse_ms" INT,
    "error_message" TEXT,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "document_id" BIGINT NOT NULL REFERENCES "documents" ("id") ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS "idx_ocr_results_documen_732bf5" ON "ocr_results" ("document_id");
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
        CREATE TABLE IF NOT EXISTS "guide_feedback" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "rating" VARCHAR(10) NOT NULL,
    "reason" VARCHAR(30),
    "comment" TEXT,
    "model" VARCHAR(50),
    "prompt_version" VARCHAR(20),
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "guide_id" BIGINT REFERENCES "guides" ("id") ON DELETE SET NULL,
    "user_id" BIGINT REFERENCES "users" ("id") ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS "idx_guide_feedb_guide_i_b4bc80" ON "guide_feedback" ("guide_id");
COMMENT ON COLUMN "guide_feedback"."rating" IS 'UP: UP\nDOWN: DOWN';
COMMENT ON COLUMN "guide_feedback"."reason" IS 'HARD_TO_UNDERSTAND: HARD_TO_UNDERSTAND\nWRONG_INFO: WRONG_INFO\nNOT_HELPFUL: NOT_HELPFUL';
COMMENT ON TABLE "guide_feedback" IS '가이드 피드백. 탈퇴·가이드 삭제 후에도 품질 평가 근거로 보관 (논의 안건 3):';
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
COMMENT ON COLUMN "guide_sources"."source_type" IS 'DRUG: DRUG\nDOSAGE: DOSAGE\nDRIVING_WARNING: DRIVING_WARNING\nHEALTH_INFO: HEALTH_INFO\nDRUG_TEXT: DRUG_TEXT';
COMMENT ON TABLE "guide_sources" IS '가이드 근거. drug/dosage/driving_warning/health_content 중 정확히 하나만 채움 (코드에서 보장).';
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
COMMENT ON COLUMN "external_api_logs"."provider" IS 'CLOVA_OCR: CLOVA_OCR\nCLAUDE: CLAUDE\nOPENAI_EMBEDDING: OPENAI_EMBEDDING\nMFDS_API: MFDS_API';
        ALTER TABLE "users" ADD "voice_input_enabled" BOOL NOT NULL DEFAULT False;
        ALTER TABLE "users" ADD "deleted_at" TIMESTAMPTZ;
        ALTER TABLE "users" ADD "password_hash" VARCHAR(255);
        ALTER TABLE "users" ADD "is_demo" BOOL NOT NULL DEFAULT False;
        ALTER TABLE "users" ADD "birth_year" SMALLINT;
        ALTER TABLE "users" ADD "role" VARCHAR(10) NOT NULL DEFAULT 'USER';
        ALTER TABLE "users" ADD "tts_enabled" BOOL NOT NULL DEFAULT False;
        ALTER TABLE "users" DROP COLUMN "hashed_password";
        ALTER TABLE "users" DROP COLUMN "is_active";
        ALTER TABLE "users" DROP COLUMN "is_admin";
        ALTER TABLE "users" DROP COLUMN "phone_number";
        ALTER TABLE "users" DROP COLUMN "last_login";
        ALTER TABLE "users" DROP COLUMN "birthday";
        ALTER TABLE "users" ALTER COLUMN "gender" DROP NOT NULL;
        ALTER TABLE "users" ALTER COLUMN "gender" TYPE VARCHAR(10) USING "gender"::VARCHAR(10);
        ALTER TABLE "users" ALTER COLUMN "name" DROP NOT NULL;
        ALTER TABLE "users" ALTER COLUMN "name" TYPE VARCHAR(50) USING "name"::VARCHAR(50);
        ALTER TABLE "users" ALTER COLUMN "email" DROP NOT NULL;
        ALTER TABLE "users" ALTER COLUMN "email" TYPE VARCHAR(255) USING "email"::VARCHAR(255);
        ALTER TABLE "chat_sessions" ADD "guide_id" BIGINT;
        ALTER TABLE "chat_sessions" ADD "document_id" BIGINT;
        ALTER TABLE "message_feedback" ADD "model" VARCHAR(50);
        ALTER TABLE "message_feedback" ALTER COLUMN "message_id" DROP NOT NULL;
        ALTER TABLE "message_sources" ADD "health_content_id" BIGINT;
        COMMENT ON COLUMN "users"."role" IS 'USER: USER\nADMIN: ADMIN';
        CREATE UNIQUE INDEX IF NOT EXISTS "uid_users_email_133a6f" ON "users" ("email");
        ALTER TABLE "chat_sessions" ADD CONSTRAINT "fk_chat_ses_guides_68cc1481" FOREIGN KEY ("guide_id") REFERENCES "guides" ("id") ON DELETE SET NULL;
        ALTER TABLE "chat_sessions" ADD CONSTRAINT "fk_chat_ses_document_d131a6d6" FOREIGN KEY ("document_id") REFERENCES "documents" ("id") ON DELETE SET NULL;
        ALTER TABLE "message_sources" ADD CONSTRAINT "fk_message__health_c_6f4e303d" FOREIGN KEY ("health_content_id") REFERENCES "health_contents" ("id") ON DELETE SET NULL;
        -- aerich가 FK 삭제 동작 변경을 만들지 않아 직접 추가: 메시지가 지워져도 피드백은 보관 (논의 안건 3)
        ALTER TABLE "message_feedback" DROP CONSTRAINT IF EXISTS "message_feedback_message_id_fkey";
        ALTER TABLE "message_feedback" ADD CONSTRAINT "message_feedback_message_id_fkey"
            FOREIGN KEY ("message_id") REFERENCES "chat_messages" ("id") ON DELETE SET NULL;"""


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "message_sources" DROP CONSTRAINT IF EXISTS "fk_message__health_c_6f4e303d";
        ALTER TABLE "chat_sessions" DROP CONSTRAINT IF EXISTS "fk_chat_ses_document_d131a6d6";
        ALTER TABLE "chat_sessions" DROP CONSTRAINT IF EXISTS "fk_chat_ses_guides_68cc1481";
        ALTER TABLE "users" DROP CONSTRAINT IF EXISTS "users_email_key";
        DROP INDEX IF EXISTS "uid_users_email_133a6f";
        ALTER TABLE "users" ADD "hashed_password" VARCHAR(128) NOT NULL;
        ALTER TABLE "users" ADD "is_active" BOOL NOT NULL DEFAULT True;
        ALTER TABLE "users" ADD "is_admin" BOOL NOT NULL DEFAULT False;
        ALTER TABLE "users" ADD "phone_number" VARCHAR(11) NOT NULL;
        ALTER TABLE "users" ADD "last_login" TIMESTAMPTZ;
        ALTER TABLE "users" ADD "birthday" DATE NOT NULL;
        ALTER TABLE "users" DROP COLUMN "voice_input_enabled";
        ALTER TABLE "users" DROP COLUMN "deleted_at";
        ALTER TABLE "users" DROP COLUMN "password_hash";
        ALTER TABLE "users" DROP COLUMN "is_demo";
        ALTER TABLE "users" DROP COLUMN "birth_year";
        ALTER TABLE "users" DROP COLUMN "role";
        ALTER TABLE "users" DROP COLUMN "tts_enabled";
        ALTER TABLE "users" ALTER COLUMN "gender" SET NOT NULL;
        ALTER TABLE "users" ALTER COLUMN "gender" TYPE VARCHAR(6) USING "gender"::VARCHAR(6);
        ALTER TABLE "users" ALTER COLUMN "name" SET NOT NULL;
        ALTER TABLE "users" ALTER COLUMN "name" TYPE VARCHAR(20) USING "name"::VARCHAR(20);
        ALTER TABLE "users" ALTER COLUMN "email" SET NOT NULL;
        ALTER TABLE "users" ALTER COLUMN "email" TYPE VARCHAR(40) USING "email"::VARCHAR(40);
        ALTER TABLE "chat_sessions" DROP COLUMN "guide_id";
        ALTER TABLE "chat_sessions" DROP COLUMN "document_id";
        ALTER TABLE "message_sources" DROP COLUMN "health_content_id";
        ALTER TABLE "message_feedback" DROP COLUMN "model";
        ALTER TABLE "message_feedback" ALTER COLUMN "message_id" SET NOT NULL;
        DROP TABLE IF EXISTS "medications";
        DROP TABLE IF EXISTS "guide_sources";
        DROP TABLE IF EXISTS "data_sync_logs";
        DROP TABLE IF EXISTS "guides";
        DROP TABLE IF EXISTS "guide_feedback";
        DROP TABLE IF EXISTS "health_contents";
        DROP TABLE IF EXISTS "external_api_logs";
        DROP TABLE IF EXISTS "documents";
        DROP TABLE IF EXISTS "consult_questionnaires";
        DROP TABLE IF EXISTS "ocr_results";
        DROP TABLE IF EXISTS "refresh_tokens";
        DROP TABLE IF EXISTS "user_consents";
        DROP TABLE IF EXISTS "medication_corrections";
        DROP TABLE IF EXISTS "user_life_profiles";"""


MODELS_STATE = (
    "eJztXWtzm0q2/SuUPyVVmYye1qNu3SpFwrZuZMmjRzw5h1NUq2nJTKRG4ZHEZyr//VY3D/"
    "E2YCRA7i8WIHYbLZpm99p7r/7v1V6R0E77OECqDJ+u+tx/rzDYo6s+5/vmA3cFDofjcXJA"
    "B+sdPRUcz1lrugqgftXnNmCnoQ/clYQ0qMoHXVbwVZ/Dxm5HDipQ01UZb4+HDCx/N5CoK1"
    "ukPyH1qs/9+dcH7krGEvqFNHv38E3cyGgneS5Vlsj/psdF/flAj42xfkNPJP9tLUJlZ+zx"
    "8eTDs/6kYOdsGevk6BZhpAIdkeZ11SCXT67O+p32LzKv9HiKeYkuGwltgLHTXT83IQZQwQ"
    "Q/Gesa/YFb8l/+0ai3Oq1u87rV/cBd0StxjnR+mz/v+NtNQ4rAdHn1m34PdGCeQWE84vYD"
    "qRq5pAB4wyeghqPnMvFBqOmqH0IbsDgM7QNHEI8dJycU9+CXuEN4q5MO3mi3YzD7MpgP7w"
    "bzd412+z35NYoKoNnHp9ZXDfM7AuwRSPJopADROr2aANZrtQQA1mu1SADpd14AoYJ1ZD6D"
    "XhD/bzGbhoPoMvEBucKygv+UZKh/4Haypv9VTlhjUCS/mlz0XtO+79zgvbsf/NuP63Ay+0"
    "RRUDR9q9JWaAOfrn7/JkPm5pvr4ScH1gB++wlUSQx8ozSUqHODX+0be/8RgMGWYkV+Mfl9"
    "1ktkjjYq0p6WyjeEw14ynu9jXzWqeaaok1O1cr1yPsnbC3rr9BqNZrPTqDWvu+1Wp9Pu1p"
    "zXT/CruPfQp/EteRV5Ou3L7yZ6g8UnoD2lGVm9VvkMsCfH+/TvJ/TrIKtIE0HICDsCOtLl"
    "PQoH1GvpA1SyTD/aG5UbaJfje36xHNw/eEbb0WDJk28a9Oiz7+i7ax/0TiPc43h5x5Fd7o"
    "/ZlPcPys55yz+uyDUBQ1dErPwUgeT+2fZh+5DnTqroh/INSRnupNcyhztpPQbsRma6kVBF"
    "BNoMN9JrWc1H8kpFQJrh3bPVjypyZ60uH3tjDQ2pYlr3wGX0so+Q7RZW1ksI+LBerINA3y"
    "gqkrf4M3qmYI+xpgMMUQi4lvu5spopHci/7X5iHz3+CxX8dNxSd/dRsCihHdJNR2mwGA5G"
    "/NXvYtx+imuIu2/jHe3mkx/EvPtqP7dx3j3aA3mXxrF3DDL59H5X5QJc+gPQtJ+KKqWeIg"
    "UMc0H0Img8+pkCSvv8SiLYTkLjtaNZvHaAxFvLqv4kPiMQ8k5e7MFuFzl+ei0zeUAFwGmO"
    "pM1G59oZO8lO3Gi5uB9MJvbweERui7AU5smQrsdjYx/wYzzoHa2L7YhX94MJ3+fIXwHf8O"
    "ae+XmViWhOxDPH0Mz+Dqoqu4jn+2WQbdvzkfZXqwU/vwqiTA73OfJXwIPR/Xja5+hHOTD+"
    "ocgQiTI+GLqIMPn9Yb6UouwQwBEhpvAWfMCvFWV3KuTTeprJaYpPs9nEM4/9NPb5TtPV/S"
    "d+/q5OIde+72Td41K5CFJdywiwz5IB6wVW1kQJ7ZWUoLqsGKC/GdX1Jqiug5Txxnot2Y0t"
    "9MZaF3+8ryaBlOW+ei1ZkKGAIEOKkL87rOQPq/tefZb9zec52gE9PAMoIphfvic3ilb1p6"
    "RoiBi8CgxCdQ7NlqqMxRPQRQ1pJPXrlYAMn4C+MFuqMCCSAo3963vHyGqmwkhsDVlCr4Th"
    "lrRRYQz2SJIh/Y2vBOLeaajCaJBvjZ0ufjeQRv4BBiSD5JWjhtnmv9xNVgyiVIG2I5o7eY"
    "PEg6ps5DDuysZwhtFSmWGU7IU0kTfo4dhkWV2wcAxTxh/tl29EGNL1bo6PRopuf4BFJS8y"
    "KmndYhOrjDyxv42Ck7yvlvz8ftHn6IeAH+bjL4Ph1z5nbQh4wU8X4+X4Cy/e8YPJ8k4cT2"
    "9mfS70sIAHY3E6W46HfJ9zNgU8uOXFekt8mKwWfc61I+DJ+IanpuJqwfc5z66A7wfzz/xy"
    "PL0lQQNrMwuL3UzCYjejWexmgMUGWxWl5lWPRmdkAE822c2RADSByUAneAwZS1Q2+o9lur"
    "FMN5bpFuZVR3ibPsf7BY/T7fozt7Paj3ac26lAaBycaVvS5COvFUtBot/9VNRvoqYDVRdt"
    "l8CL5xTIP9Ay0uEIsY9yO6oawPC4EaEuxBHgbii+CEuvQNdtzbB1c8qq/EPGW/FJMVRNPC"
    "BVlMBziMeMoLwHu4j4W1QbfqTNRj5ajVUN6xE/HN8PJu9aH/yTD3vUaAWGBhuajYq+GwjD"
    "EGiTzfBDGyo4824+mPOTr33O/BTwYnZPpweLPudsCviR5z9PvopNa6bu2RXwaDAmTdCPLL"
    "PwRpLRvBE9mjeCs/AdVJ6U3etvWWhDBd+y6WzK9znyV8D3s+nybvJVrIuNPufacW4Z/eK4"
    "HX8ry3HzWHLIRUz7A+Gdcsz6L2dm8CqJhpcIAjsudGJ64NR34zTswKtm/CPV2IZN8+nx2L"
    "m9pBrbZNP5K8GAnXZXMGC7IwmG1Op2OcFY9yA51AAtwZDqzdpHzvxKMNYA9AQDoGZNMGCv"
    "Rv5u2i3BWLck+E7W0V7U0Pf35PQ2aXVd65G/jU3PPATpR7f30f8CKeo6BCxgfj4y/zuHNh"
    "sZAvj8gZMUDWzRB+6gIggMGnd/JxjwWqoJxnrd7JKmIUJQMNadDSTmrRpHYBd19EvXSPP1"
    "Fj3eIVeF6uRvl/5feN1AggHgmhg3UItiwciT8pIndndKQ524bSqpEZK7s0YRSVv+5jGqpp"
    "hVO5GYVTtGzKodFLNycBGxou7BTv47LJSYAFef/akgPmlfPQnCCOuH1N3VY1RJvvQk0mtr"
    "+W8Vh1S7RAN5tKgoinnXvMl4qyJJJmkfUJHSjaFB0xOBWrU30hGY1O+loGklO2oz0ePejH"
    "ncm8HH3fSdxY2i7tNg6jOrJJ75h5vgDmha6v7ptaoklCd5EyFJTj1+um0qieQJRk5NPKiu"
    "S0tdx+q3zpbNVqqAUZ7VrIRC25EgsW6EZLXHPPZ+Q9ZfTUCfAN4ikfD54ZGCCDi9ZnFhgl"
    "LCGhfeHCx5/9gItGdRM/Z7oIZEwZboVwSf5LerSJ+LC5fw/156HuWANrITLZnMprf26X7B"
    "ZJ+akrzbifKeuDiGmkqYKmhZEYjPME2n2GhPICqbPgZRx6qiaObtaVJQoLJTIlSCYqB0rB"
    "iU7mf9oMphgvMvPumOHYPTfNP+pA64SC4DRgCaIKkm0ErB6RmjR7FW73Ojx3/U6gImew1z"
    "r2HuNc29prnXMvdaWVIvkgjZRcvYBUTsbCTXqgIiaOfkt8NphN2NjHfDShaDTwh+i500JE"
    "8887d1Rkmy6WwpDqaDydc/+NFV8DY9DubT8fRWvJmtpqM+59kV8HQm2keIV0aSnzwHyBnH"
    "5snXvn9W+FTFvgMAg93z39kUUsKbYFIpBeuxa8/7g67sRR1sQx7Q6GVo/HY5rEVTqhuZ21"
    "I0HrAVQ4VIfClFMALxMOMLn/5vkA6fMo03Xks2zLBlH1hWLNPCYzc2Lt05k4QagDkIAJHs"
    "0QGsuAAQ2MlAe63iD0WCNFRhIMygeQ5AjGhDVUbCmvX8BCqWcZiHnRoSs8VHs8EKQ3PMVs"
    "kBlbHTWIUR0WQJiWizQTAPSBayhHjaWJUhMWeZecBhtlRhLGgO/+uBIDHTCqNQjOZgybTg"
    "TiXn4XLDIkp8jk5afKGP6HILX673+ZPU06CaYABJgn9xtBBFIn/JsVpt3REM2DUrWmg5Tg"
    "1AUipzLTnf1mBdMKTrJvm206uTghZSi2N+u5a6Nfdxzl00Q6p7yDas10khzHrTrluVM4Kx"
    "btIiHtr4GsIWMYSkaAeidpcjtTcNiVxJY93te74jpzd65G+v/T5YV3Thv5fUL+lA3SLdrD"
    "XipqvJxCk7Ah3SLpA2pJjKrKyCnRb9X60NuchGj+ysASDNthC5MOm6bf7Smn35AHbNeina"
    "ZmPTM0uo4quX/qR9k3xJqmD+YsVMJSlmCq1jioQ3vIIpNxmt3DkCE+JGvdVpdZvXLQdZ50"
    "gcoMFEPA05Y3CWaJrLvGiNRv7mZjyksoz2loBHs8Xglu9z5qeArUCZE1QT8HCwWo5n0z5n"
    "bQh4PF3y88HQPOraEfBiPOJF/uaGHy77nGsnS1itXk+S+luPzvyt+8NqL+g7RBDb5dFyKE"
    "0qpfmyCaIYnR94tKgIhOfODIQKluS02lweo4oAe+o8IRAxWkf3TfC6Afry+6YJkAlLit7p"
    "M6sIuKceO9EvOjlDkrjOrDPkb+OMmTnzlbXKok8YakUWYSR/icrQiJ8QfaERPyHiy9PVgO"
    "zSzyyOwHWCWxCtf3YdWDkQqfJGTr9coMuMrbzGVl67wKBkMNpMqaW003GXUcXmjMVqL9tc"
    "iRfp1NrLtjJQ+VBOKq/k6kBlEl8+hoqjyFo7jvwSV3sMXCfSZurW4VHyqNvmTLKQMIHXEv"
    "duNpxTlSRkHbFZSQC7JrnYM1nJEF4057aZflF5KT9g983E3rttUE3FnUaiQrNGTKFZI1ho"
    "RjHJqLYTZltJpZ0TIhs9w0yivepuoWiqdXE3my/F6eCe73PHbQHPhnNx+fVh1ufsLQGTJd"
    "bF4Ww+54dLUo/g3c8yYzpB8TTz8JmHf04Pv7Iv4So5+AXJp5bYv7cyICMc/GN+5Asevisj"
    "M5GHT5MJSDDfSTgwj3RgjzOzFmjcn6idwg3VD5V6LbJTq9GgfovKm65bwZyBNdy03f/g/U"
    "dqQAP/3WbPSUUAkEwE4LVEcwEaiIb/a63QOUO5r5blIZRqPEydh7DYg93uwpIRmo3OtYMs"
    "2YnDcnE/mEyCJOs3GWeus7Zti3aL3WGC29V4xPc5+pHFyc25gpqspokwJGKo6fukxzRT3y"
    "wg0JVf1zSj+1T1Os2U2GdWyQDhSRTqLGC2qmIcMgDq2FUS0ROkBGyRuJexuFew/hRCgsU/"
    "3UHrt/eAUwzAr9cg6LF+ewg6qToRo2R0ekrQsiKP9bnTVCRFo09qCEMVu5aZy+wyly+r1z"
    "60kq9fRuEAvzKhaJoxFE04DCyn8oc8RhV5yE8uhUMwUcHP1DhaNpWE8TROpbxHWvj4GP/6"
    "9hi+vTe39fPDRsREuIWOiW8JN3En78MGwoToHc3fHoYSkHfPFIS0Q6DfkI2DDp8vY1HGOl"
    "J/gJ25gG3arhnewtvrnbq8tzQREhMUjgXrjzaKqmKEKZJHg+gYVBLDZrLFRmLWGgm4iIaa"
    "elV7t00lYTwBSyb9x9D0PVnOJi1FEWJaEVDPzVFsDSI6khZfrxWDNg7alLqaXiumqplAVR"
    "MqeCNLyIozZglHelsoWPP5bnx71+fIXwHf86Px6r7PmZ8Cnswe+9xk9pglPplz2ZIlR5p2"
    "6PCZsbEjdOxgRXmsKO/SivKY+HFK8WOW48xynFkV48UlObMqxmCWs1fUNCrbOSB9+lLWc4"
    "j6arL05zWpL+zWWm4dNlO0DJJk3w4VSzPF1DqgfcwrdlTWODMB2FRH++g525MhzFG1thaV"
    "Y5NMIbia2ZyTn7yuUZW168ZRPA3CVsu+TEfvLJAVXcUfwUo2y5sdbT1Gr6qK87dRdALw4M"
    "tsPBJH8/EXKjLm2RXwaD57XIyn/GLR547bAh6N//iDbopfxguqOuY/kmUKk3+yguU1b+z+"
    "n5SN9ttVs+Q2f2a/QM6jOMfibKSHpgNVF5XNRgvTcovOdveZVcw7zk0XEmEpPXheo7cKXY"
    "YFhtnawi+mvyIdvZLC9DVRtLPA+EvGXzL+kvGXjL8sJ39Z2Vl3lehLptHgZy9diw9FMJfe"
    "5YleYC19CyMlIizrzbrNwZkKCFL7umspILyzZQyk9nXPVlizFlmAbUR2OshcS6HbowIHUh"
    "t2TeaOnt6mDRCWrtehS0bA+poQf02YjpAs5UUywrG8hOPxSaCrsqdhsEJMTzRNO7G2Wd6U"
    "oAsYeigbprZpVaiscyjG7RUDh3m6cVWKR6OLrVFsJq5RTFueWOnKxHqyzP2YxP1A2jnzyp"
    "lXzrzykPUvI7xy7wqZL3jl/sU5Myxq99KybOYiaOYyb2tgSo4R6eN1tw2dEPq6Uet6Quwh"
    "omW+/5NkAbpir41JpJVq4IvzyZlEWi4SaeFIlUQWrTSTFbZAWt5Aimugyal010NMGaj0O+"
    "T4DkmxPFpUEsKTlBsTH1kiHp+O1H0aMAOGlcQ0/7pZBLTn1GB6jCoJ5Ek6p4R0IO/SAHm0"
    "YCjaKK4V6VnUnjUdpeqTPrNK4nm+tU5fUuGsLIQn6ZJvdHnTk2CJlTC9kOjUOfv8iiDIan"
    "9Z7S/LnbtiC3KyVLDqpIKdiBRkUSdWyvpC2Ol5f9CVfWTMyfo6QcDJPDNrsEm6BjQiQ0s1"
    "PaGcNtmG9TqN22zadWcRG9jrSXQRzbqzjk6P5FhJ17Ru1FwFB7bD1sk5miYJNhV7bSzYVK"
    "rxjgWbcgo2kREyLe3ntqlm0Ok07ADQ0VYJKwiLIQdcNtWE8gT1x8Vy+4UjejHkfuFInooE"
    "jBUOjGQBXysWWAI4884+ZDN8NsNnM3w2w7/8GT4JbERN75eWxMcLc3uiBJJ1Yk9UnMhUty"
    "MJhtTqdj1TaFoY1ep2zSRN7hdHy67I1Lje7pq7Uo9IQUGar0mn0KQUiuZ2tu36qgRT+HNd"
    "xQuTdWhH48z6ajZ1L9HUHUaHV18OYLnMi1Z94G9uxsPB8Gufs7cEPJotBrd8nzM/Bfw4mE"
    "+pgJS1IeDhYLWkylDWhoDH0yU/HwzNo64dAS/GI17kb2744bLPuXayxMLq9SSeXT3as6uH"
    "ix5lvpGOdeH3Ufw6+Czyq6n4ddbn3HuZcG4kwbkRjXMjsO4G5WLSKUu5baoyEzm7rBTT7U"
    "in27FBOnzKNJXzWuYwlSsVVGWaudk/O3bqxubkFzonf2ksi76xyQcydmNPfmOti2dcC+Na"
    "GNcS4FqGT0C/R5oGaGcJ0C3ur2MZF/gEdHFvnpmMdIlGmKnFlJdxUJVd5lmqbVv0HHW14O"
    "d9jvwV8GCxGC+Wg+myzzmbmWaqucd6ZHwwdBOkjHh7Wyh4wS0yjexz5K+AP62WS8LPmJ8C"
    "/jIbD/k+Rz/KAT5UsI7ChGaiWQKXCSMJ4kiCVCv1uUzYMn0JlunTwAbpz+JmByKW6E1AJn"
    "qbKHjc4BfDwWSw5Ed9ztkU8Jy/WS3IMWsjy6hxglpluyAkTQ/3GLE+nqCPU/czvHdHLN1t"
    "G1SkGOrU+U2WY6B8QzhkMI52ln1m1Vr7PDcde8XQM8EXsHuj+O2ATpUu9mnA8xq9UeQY1X"
    "wRjGSQaj6oSEO6+N1AGkEllJ2MfDTCjd/oI6IhTYtCMI4I8toxlcbkDK+FXA4kLyEbF8fW"
    "Sgd3UqrX25fC2d6Ypz8nJB9oq/9yNVq6hz8poOEjnAfYBb/kpqvJJI5HdwffkUTOCfFAPl"
    "mmN5/naAci0qMsmC1m/MZqrVIYh2Vv7GScEyQLJyGpfH5EJCKnjrP4nsiIcEvwuX0h6uJ7"
    "OkoWfbmg0MsrnZTooIqiSkgVsRJEL74M022Xj8tyJiTzqMR03gbh6XzRbFDAsCp0/Rn09W"
    "VNBFCXf4TEnGJlWTx2Z9RlcbpnyWRZAv5ycdF926OOeN24HO4X3jOWW1uy9wuL7ucY3ddl"
    "PSq8H6F6ZxtUklk/jdQqW+b0JKsWh8nfxcSNbYMcImqZ3kxX/7MxMC2v4daGvNNlrH0k//"
    "Z/r6oTaGN884XyzSy1+SJubDC1WYHGniwdljq92WtYreDBWZymI8hbg6xSkxZhtxWDNwZe"
    "Q0NqanRdRix2kzx2Q2DLIdywspopHchJAwyu7vNyuMYeK3MAbuRqqnSPf+LKBu+7IyIsEx"
    "hBc4Dv1m6nsti53wqviGe5Cy+yx258xR7lc9wKidw4z2iYGonr+Y1RI7HOYsxZtV+kccyZ"
    "cdgpQBK3qmIcQr2X1Wo8ippSBUx9wBuGLH0kDZT5JRuGJSUgmuZ8yD3Tob/lt/+t+qpiF7"
    "d90QVGD3N+MZyPH0wVEveegB/Gk4nIT7/wk9kD3+c8uwIezVe34sNg+NkUPnHtCXi2vCN1"
    "S/TjKlPAKO989728RzE3LSIZ221UzdBb/hnZG3mHRE3+OwTJyDHaY1OxouTc8v1krOmybt"
    "B4bvql1oO2FeHfzxDHkDXNQJIohRLv0VouPrMLV3EhYQYjYqXHBJVWjvUZl4554Kej8fQ2"
    "GIawv+lz1oaAH+azIb9YmAedbaLMNaW6XFNewDeD8YRUYpmf5XgxfTfATtafxdfdnmArBd"
    "fCzT73udlnAU9mj+K/VoPJePm1z7l2ygE+ixpdRHAhGDUy2YksN9ZrySSrCpasYhQ7o9hL"
    "R7En4TkVqIoq0oyd/kqqcwbVOW2nnC+RREn7eyTJEDgp36/J2bcbKvPIe17W1wwthFC+Ts"
    "whmu+lpP7pyd4/rYLsJ6A90ZurKvuDLv5Aqp3Qada9/8VY4aJYYe8NSs5LeG5rJSmy61aS"
    "5UJb0euFtsJFCzQMDtqTEuKBRucCBi2LSgo8mQt6mvS/KBGkaKijRZCYlEkJpEwKHxbyZ8"
    "6Db72kUAYtq4lp/gyOjvYH8pMNNYz6RVDeg11EPYDX0j/TN00/Wk1UbQQY8cPx/WDyrvmh"
    "4Sv6sVFuBaBkYieZlRwYtV5Gah2pqqLaSq/BuxNd5BIwrEio7dylLow+v1D6XEUO3OJGVf"
    "apGdiIBqr1fmDZ5NWmOxjVnW82uf+hzgHA6qdFR4x0r8iQdlp8PV1ePXh9Cw/lon1EUbgU"
    "5aM8sGCSR74Qyh0CO/1paDGCIaEU7wmxIZUneqpo0YsJV/UUDFiTyNKZ13S5SwBrNbKmZq"
    "clGOuWRA9JG0i+6JA1Nbv0LNjakJ1Gr0VNyMkA1tuCAbvk7xpuWty7kKU5R5/IrlQjTbTh"
    "tdOEVG9B57+iesvZ7nQiLgqCteS0tW5d194Hlwq9rJ/GChuKdphLIwlSAjb1BLJKa0VKJQ"
    "hin18VCAtabTJtwrfPrCronkO0xlqBU00VjPJaVYTP8wekkkWk4kJSQdJfhghrqbqmy6SS"
    "ODaTwNiMRrEZLIlhC6SWnvaMzDYtif6dX6A3ZBISouEbPQ2xohfixn12knkIbHcEYy3VOs"
    "TvbWyotw2JEyy1m9B0j8mhZv0jOaFJHGfput0SjFpt3SHbXeJpX0uWQ01c6R4kO9eQfNFt"
    "dokZpF+0iZcP4Jr4+j1I3O51rQUEA6Am/QJR5xtuiPsv1WrE5V/XO9B0/GkDra45P+Ca7z"
    "/6L3gNAP1fHTJH6LRaZltkElEDkPweenXrFrn4dQO1QucubxwONt8p73yHUIQ489pZR+ui"
    "a5BXD31u9UDiyY9TEk9+nGaJH+e/sp6KgBaVp5MAX8e64FKsu8F8JC5n4mo64udk1chRnw"
    "seE/DjfDa9FcfTm1mfO24LeDpbinf85OFmNelzrp0sNyl/3wsq+3CFm7jlDx2Tijiw5560"
    "smXLXpnqxzIjLjQzwnar0zo3XrsT5UFU2MspOA3iknNMYtIgInPjMi3jk1yQ6+xdOWk03/"
    "uYJtCHO28iSXki00kTSZKkPpyBVrEi3tGkyjEk/jKl4grEM4m0Cr9zomfWVrRAf4XIl6+J"
    "oufYRJ/LVOki8+yFqdlFP4mS1/jLeHorPg7mU5rk7Tsg4Dt+MFneWXND146lAkYmFZYEmD"
    "2/KEH29y+I1EOqiaHLpCLzmHNPDCUlk/frMWMOWoz3K6nyDxlvxZ9AxeQzNdKh9gzyWMiN"
    "LDgbDNwE4Hqz4VLDHGrOAI8BvECC4pJrCbw1p7/S92SXEeu/5WcoyluyEUNRhK8BoBohMc"
    "L0+v9WM6Xrpom1/49v7AS8jumx5oTbSMmNFysMPSUdL+bzQ/MC0mz18dhodQENddQTIOt1"
    "iXIANlDbUFlMQ73FBJCGL8ubqYcuraYqi6HLTykVkftFkSEaKvs9wNJE2YZRuf5TYsncH+"
    "RkEZpniztly/jcqnvoMZlSCCpbLP+NpNRLcIeYsmT8o6QRUDUkidjYr8PiYPFrwgeMqzUx"
    "ymNleNVR9syWYmZbFx1euB8sh3dE/8XaEPB4+mUwGY9Ec+3xPufdN7PK5vxwdjsd/0EMvf"
    "vlCCGwLB6WxXP+LJ7q8jhesTukIV38biCNrloSBnX0myHUuFp456cuhjQtCsG4zuq1qxZ4"
    "byHn7JLpcia9k6/0jvUs50SDL46tlW4ASAqfd3RLQPKUN9exKAhTJzv6Xss5QflAW/2Xq9"
    "HKIhrut5SKRzsuJxHCoHnWmojmznxrWzDSrLLv6TjSDOGtjFMpAxwtqkmR5V+dRkYHFWkH"
    "JVRjIVqc3m/HFOoTKNRvjN0ugt+Nzvn0GLGsz9CsT/BjS959G1lC1tvcx4XF6awHjS9Tar"
    "31oZlYat1ivv8TWl4cPSr4zNigkGBQoJiJqQtafWYVGRgufgWLoiHNP8ZAfOlUKy4cDapF"
    "6eXGh1qPZhrM3CZvFDW2GMKJnSQWLLzQYKGkQGOfpXjBZ8iCBMmDBDZ0OVCMI1dTpQM7ef"
    "qtpyulXZb2tBXWzpKsoeXV7gVb42qrPSvEJlPMBlRaDfSInlmvRnWc66bMc9fRRLMkztod"
    "iWq2XUtUCK1H1aNhjwiiwUaPs9tZd2DPlm6zVddqLaqlZjUBaHtSfd3m3GrUltI0STLXwj"
    "Wwy3yxjIYtLw1LxoG06sFum2pSsSfRtt4DHT6Jr1utzd9G0Zl3g9VyJjrpd+49AU95frQQ"
    "h7PpzXh+3+c8uwK2NoiZsyng1dRpzNn0j2fFzJQt5KGSeqlHnyXjH01AIMCSTKYVIQ9DNA"
    "kZZsuYyGRrFG9kdZ9tiuizZUrRBShF+1MhbAxS1xSEGleEVvFHTJOFTONipoHRSVI0JB6Q"
    "Kto9OcVQH7C9zMH+OsW6vh5IxD349RpIbXsGK4XFwHKqJ99jVMkn/gRLeMt7pNEOJoGQpW"
    "fia4gCxtWi9/OoIfJAEP58p8Aw4gF/AziqiqGnm2XbBpV8kPNPdtIVHexIHwqZT7zQAz2W"
    "b6/rQQVLciZXMmhZ0c54Aj9S04Gqi2RKFD7diiib8VjFTbRKiWuclzNY8v6oMJZSA+S2uX"
    "B4ZE0EUJd/hODzSVF2COAIkttt58NorShJ/ONMFGHa9Ovk4HyazSaeufmnsT8mTgt739V9"
    "DnRwsJPxwdDFPdKflJDYQTIW1t9G0SzsbDjvc7PhXMALnoxIfc78FPD9YLoaTEhhNPnMwq"
    "Tmv7AJS1W40FQF4yBlvLFeS3ZjC72xgaW/C01BeSPrTpRUBvYisGX11ay+utT11cXkm5V2"
    "GZS4dLMovcdyqYwWBdyLIqPRSXpuOkhVEXSS4XxDpmV883mOdk5mXTicx+y7odNkOX23KI"
    "B/nyd10QVPbBKjF8Yk6Yyi72ZmyWykiX01Mr/k7PVhAdyQdWd7HciZK8MKBkRtukMzAdfd"
    "tsS9IzNSK0Fw3UMtcs61dEw9rDdoHqJEmgKwU3ufJHPxvBfDMhOL9uKiMxM3NoxJyWrHoJ"
    "o5iflHTNZoo6hI/AF2RqrIk9+Ocf5OqfJGR2p6QH1mDE9GFV4UoxSkCl0eSnoVRJ8pm56n"
    "WdDCXRDzyumSt7qmdIAnF6Lydagy1TcNFUyUjmx9KgxkFYVNEkLPi50kQNPCkYuiJsknCZ"
    "02KQjqQuI892CLVPjUYJ3U9pAKH+Kwc/Qbcta62aXbNdsDh6hDyoBaEuTe3cw9tiFW4ROD"
    "s18AmwyUdzIgyRpU9htF1VNL8ISYVsQBO3eNuUK6veiqlUyNdXQLDPJQyM1MAw2Dg/akhE"
    "AdXSgTtMyhTKY4au5sdTL26zBVVZLHiJUjJSlHIp5R5CpC0Uj77RjYCcDWwAbpz+IBaBoK"
    "80TikskCtiyhzFfNmFbc63WyXoXzkBeo61U4pvmXteyAjjB8TidU5TWqViJ8fgsevKpAv4"
    "jS/KsHfjoaT2+vghN165s+Z20I+GE+G/KLhXnQ2RbwaDbl+xz5K+CbwXhCSvDNT//ku5gO"
    "zRTEmIIY49ozpeWy9DeW/la29Ldi2PRbQ5bQDUISaS6MRveeEMufb8mp4sZ9bgLenGSvUN"
    "ktm34mSltNaO4QfaxmnShoSTXCQEt1QmVbEltBQ1gDEhXWoq1cQ0J7tyWS8dKkfLjU6poE"
    "NhH3kppErosmz7jzXGh6DORsZS4g1WpE72td70BHFwy2W116dotrvu+HcPHV/1ECprfTvC"
    "7SeekZm5qdY7TuQdperQWOameo9s7OrHtPf3KXJim1avRM0DWFzshf1DJl0dZkrw3MYIVE"
    "fme9Wedo+lHLlkgjv5Y00CTQSG36O46/k0Q2yF+zZRKc4GjfNK/cOx+iF9M6CrvRVCqp3a"
    "GHWm37ylhso/hXSlxsQwV66BrmCVfpdKyLrlJbPfS51QOZaTxOyUzjcZplZpF/PZqKQKgS"
    "ftJVUEG4IP6Z5xVXd4P5SFzOxNV0xM8Xy8F01OeCxwT8OJ9Nb8Xx9GbW547b5pKod/zk4W"
    "Y1MddDtXay3KT8c9XIUtmhVHH0xM9lwqZ8oVO+M1OXRaeoXSBzWTSkbNVjRkMkpCHM+VJa"
    "b9FtxWocS1bjeMkL9MaQPLRP5sDy3NrtlK0LJ2V53A9ngiq985Jj5V2nM4ocK3pxTtofF4"
    "qhQhTJjVlfJ2DGNHpm4oTSECroSOh8pGrx/5QUEsP5p6TKP2S8FX8CFct4+88nBHb6k50V"
    "QvM363VHcl66bpO/nS4ljNo0a7RG1exNTgfCFs0XhZQjgpt2y+atTN4J1utHKgl2QDs0Hb"
    "Vql88In6Lf3dGEj/nkmFBlDUN7myia+hnNV7d9jvwl9M9icEtDzeRTwKP5+Mt4eis+DuZT"
    "GpX2HRDwHT+YLO8sysK1Q2xXtyKZ65qNi/a0t/hpjPmsZ1BMcZkxnyxWMMUzimbQTgmzZ5"
    "BXT6PmMsAtaHp8yXF6N7xeJys1zqHmrD+Xd85c3tSIyElzuDRQyZRtipozvyxtE/S+csJt"
    "5DRWXfTcbmUiPSWPc5QXkGarj8dGqwtoqPeYAFnviyQHYO9og8Nje5XFNPQdWyqCbAR0sH"
    "jGcKJswwgy99exBBmd+WvPGIo7ZZuMIYtGmzE5RXuZLzI5aRdQ9JlVs6alnkgQph4jCFOP"
    "ENXPFB32WlYzOlyRaLD9s2PDwRsZy9pTplvpM2Wr0RV8K1XlpyYaBw2RByx4MyNfJwG7Uz"
    "EYwZtXe/WbJbd6M4rCBsi79Ngdrd4kctWr1AuPjixWQ1KG1+esDQE/DObLMVm3wdrIoyQv"
    "/8RZVpJ3gvzMAIdWzFSH/6UjFYPd4CBHzHZ8Z8ROeJB1rggOMpvzXPac56AqP2QpLNMn2b"
    "jsti96ZB5OZl8GIl1ex9kU8HAyWI14coh8Cnj2wE8HY5G//8SPzGpr/xEB39+MFuLgYdzn"
    "7K1yxKkRlg6KHMZERU9P3TZsbnp0RwwIkRammR6rr3K0OqOyysnegzkKq5gOmgiVsMBR5H"
    "jts6pWjC4315jJf2RFjjm1TGfihC7a5dZ3sAqES5WZKG/IsFyZ9L//H2nUFWQ="
)
