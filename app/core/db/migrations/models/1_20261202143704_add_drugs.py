from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        CREATE TABLE IF NOT EXISTS "drugs" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "item_seq" VARCHAR(20) NOT NULL UNIQUE,
    "item_name" VARCHAR(500) NOT NULL,
    "item_name_normalized" VARCHAR(500) NOT NULL,
    "entp_name" VARCHAR(100),
    "bizrno" VARCHAR(10),
    "ingredient_code" VARCHAR(20),
    "ingredient_name" VARCHAR(200),
    "dosage_form" VARCHAR(50),
    "class_name" VARCHAR(100),
    "edi_code" VARCHAR(20),
    "is_prescription" BOOL,
    "cancel_status" VARCHAR(20),
    "change_date" DATE,
    "easy_summary" TEXT,
    "pill_image_url" VARCHAR(255),
    "pill_shape" VARCHAR(50),
    "pill_color" VARCHAR(50),
    "pill_imprint" VARCHAR(50),
    "dw_code_strict" VARCHAR(5),
    "dw_code_broad" VARCHAR(5),
    "driving_check_status" VARCHAR(20),
    "driving_analyzed_at" TIMESTAMPTZ,
    "symptom_tags" JSONB,
    "source_updated_at" DATE,
    "fetched_at" TIMESTAMPTZ,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updated_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS "idx_drugs_item_na_373f86" ON "drugs" ("item_name_normalized");
COMMENT ON COLUMN "drugs"."dw_code_strict" IS 'DW_01: DW-01\nDW_02: DW-02\nDW_03: DW-03\nDW_04: DW-04';
COMMENT ON COLUMN "drugs"."dw_code_broad" IS 'DW_01: DW-01\nDW_02: DW-02\nDW_03: DW-03\nDW_04: DW-04';
COMMENT ON TABLE "drugs" IS '의약품 마스터. 품목기준코드(item_seq) 하나당 한 행.';
        CREATE TABLE IF NOT EXISTS "drug_actions" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "seq" INT NOT NULL,
    "section" VARCHAR(11) NOT NULL,
    "frequency" VARCHAR(20),
    "target" TEXT,
    "condition" VARCHAR(50),
    "action" TEXT,
    "action_type" VARCHAR(20),
    "extracted_by" VARCHAR(6) NOT NULL DEFAULT 'RULE',
    "verified" BOOL NOT NULL DEFAULT False,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "drug_id" BIGINT NOT NULL REFERENCES "drugs" ("id") ON DELETE CASCADE,
    CONSTRAINT "uid_drug_action_drug_id_534511" UNIQUE ("drug_id", "seq")
);
COMMENT ON COLUMN "drug_actions"."section" IS 'EFFICACY: EFFICACY\nDOSAGE: DOSAGE\nWARNING: WARNING\nCAUTION: CAUTION\nINTERACTION: INTERACTION\nSIDE_EFFECT: SIDE_EFFECT';
COMMENT ON COLUMN "drug_actions"."extracted_by" IS 'RULE: RULE\nMODEL: MODEL\nMANUAL: MANUAL';
COMMENT ON TABLE "drug_actions" IS '[신규] 경고·주의사항·상호작용·부작용 원문에서 뽑은 대상별 처치 (시트: 처치방법).';
        CREATE TABLE IF NOT EXISTS "drug_aliases" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "alias" VARCHAR(200) NOT NULL,
    "alias_normalized" VARCHAR(200) NOT NULL,
    "alias_type" VARCHAR(20) NOT NULL,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "drug_id" BIGINT NOT NULL REFERENCES "drugs" ("id") ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS "idx_drug_aliase_alias_n_426a4d" ON "drug_aliases" ("alias_normalized");
COMMENT ON TABLE "drug_aliases" IS '제품명 별칭 (OCR 매칭·검색용).';
        CREATE TABLE IF NOT EXISTS "drug_dosages" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "seq" SMALLINT NOT NULL,
    "kind" VARCHAR(5) NOT NULL,
    "sentence_no" SMALLINT,
    "target_text" VARCHAR(100),
    "target_group" VARCHAR(50),
    "age_min_months" SMALLINT,
    "age_max_months" SMALLINT,
    "condition_text" TEXT,
    "dose_min" DECIMAL(10,4),
    "dose_max" DECIMAL(10,4),
    "dose_unit" VARCHAR(20),
    "dose_raw" VARCHAR(100),
    "times_min" SMALLINT,
    "times_max" SMALLINT,
    "times_max_limit" SMALLINT,
    "daily_max_raw" VARCHAR(100),
    "min_interval_hours" SMALLINT,
    "timing" VARCHAR(100),
    "route" VARCHAR(30),
    "duration" VARCHAR(50),
    "adjustment_text" TEXT,
    "guide_text" TEXT,
    "guide_tags" JSONB,
    "confidence" VARCHAR(6),
    "source_text" TEXT,
    "extracted_by" VARCHAR(6) NOT NULL DEFAULT 'RULE',
    "verified" BOOL NOT NULL DEFAULT False,
    "source_updated_at" DATE,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "drug_id" BIGINT NOT NULL REFERENCES "drugs" ("id") ON DELETE CASCADE,
    CONSTRAINT "uid_drug_dosage_drug_id_039e0e" UNIQUE ("drug_id", "seq")
);
COMMENT ON COLUMN "drug_dosages"."kind" IS 'RULE: RULE\nGUIDE: GUIDE';
COMMENT ON COLUMN "drug_dosages"."confidence" IS 'HIGH: HIGH\nMEDIUM: MEDIUM\nLOW: LOW';
COMMENT ON COLUMN "drug_dosages"."extracted_by" IS 'RULE: RULE\nMODEL: MODEL\nMANUAL: MANUAL';
COMMENT ON TABLE "drug_dosages" IS '용법·용량 규칙과 추가 안내 (시트: 복용법). 연령은 개월 단위.';
        CREATE TABLE IF NOT EXISTS "drug_driving_warnings" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "warning_type" VARCHAR(30) NOT NULL,
    "source_field" VARCHAR(30) NOT NULL,
    "source_text" TEXT NOT NULL,
    "start_offset" INT NOT NULL,
    "end_offset" INT NOT NULL,
    "summary" TEXT,
    "detected_by" VARCHAR(6) NOT NULL,
    "verified" BOOL NOT NULL DEFAULT False,
    "source_updated_at" DATE,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "drug_id" BIGINT NOT NULL REFERENCES "drugs" ("id") ON DELETE CASCADE
);
COMMENT ON COLUMN "drug_driving_warnings"."detected_by" IS 'RULE: RULE\nMODEL: MODEL\nMANUAL: MANUAL';
COMMENT ON TABLE "drug_driving_warnings" IS '운전주의 근거 문장과 원문 위치. 문장 단위 분석 결과가 나오면 채운다.';
        CREATE TABLE IF NOT EXISTS "drug_ingredients" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "ingredient_code" VARCHAR(20) NOT NULL,
    "ingredient_name" VARCHAR(200) NOT NULL,
    "amount" DECIMAL(10,3) NOT NULL,
    "unit" VARCHAR(10) NOT NULL,
    "drug_id" BIGINT NOT NULL REFERENCES "drugs" ("id") ON DELETE CASCADE
);
COMMENT ON TABLE "drug_ingredients" IS '성분·함량 (복합제는 여러 행). 허가정보를 받으면 채운다.';
        CREATE TABLE IF NOT EXISTS "drug_side_effects" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "seq" SMALLINT NOT NULL,
    "kind" VARCHAR(20) NOT NULL,
    "frequency" VARCHAR(20),
    "frequency_basis" VARCHAR(20),
    "effect" VARCHAR(100),
    "standard_term" VARCHAR(50),
    "easy_term" VARCHAR(100),
    "detail" VARCHAR(100),
    "body_system" VARCHAR(20),
    "target" VARCHAR(100),
    "condition" VARCHAR(100),
    "note" TEXT,
    "extracted_by" VARCHAR(6) NOT NULL DEFAULT 'RULE',
    "verified" BOOL NOT NULL DEFAULT False,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "drug_id" BIGINT NOT NULL REFERENCES "drugs" ("id") ON DELETE CASCADE,
    CONSTRAINT "uid_drug_side_e_drug_id_57e0a7" UNIQUE ("drug_id", "seq")
);
COMMENT ON COLUMN "drug_side_effects"."extracted_by" IS 'RULE: RULE\nMODEL: MODEL\nMANUAL: MANUAL';
COMMENT ON TABLE "drug_side_effects" IS '[신규] 부작용 원문을 항목별로 나눈 결과 (시트: 부작용).';
        CREATE TABLE IF NOT EXISTS "drug_symptoms" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "seq" SMALLINT NOT NULL,
    "raw_term" VARCHAR(100) NOT NULL,
    "category" VARCHAR(20) NOT NULL,
    "standard_term" VARCHAR(50) NOT NULL,
    "easy_term" VARCHAR(100) NOT NULL,
    "confidence" VARCHAR(10) NOT NULL,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "drug_id" BIGINT NOT NULL REFERENCES "drugs" ("id") ON DELETE CASCADE,
    CONSTRAINT "uid_drug_sympto_drug_id_456d52" UNIQUE ("drug_id", "seq")
);
COMMENT ON TABLE "drug_symptoms" IS '[신규] 효능 원문에서 뽑은 증상·질환 용어 (시트: 증상).';
        CREATE TABLE IF NOT EXISTS "drug_texts" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "section" VARCHAR(11) NOT NULL,
    "source" VARCHAR(12) NOT NULL,
    "raw_text" TEXT NOT NULL,
    "source_updated_at" DATE,
    "fetched_at" TIMESTAMPTZ,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updated_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "drug_id" BIGINT NOT NULL REFERENCES "drugs" ("id") ON DELETE CASCADE,
    CONSTRAINT "uid_drug_texts_drug_id_ffd158" UNIQUE ("drug_id", "section", "source")
);
COMMENT ON COLUMN "drug_texts"."section" IS 'EFFICACY: EFFICACY\nDOSAGE: DOSAGE\nWARNING: WARNING\nCAUTION: CAUTION\nINTERACTION: INTERACTION\nSIDE_EFFECT: SIDE_EFFECT';
COMMENT ON COLUMN "drug_texts"."source" IS 'E_YAK_EUN_YO: E_YAK_EUN_YO';
COMMENT ON TABLE "drug_texts" IS '[신규] 의약품 원문. 품목 x 섹션 x 출처마다 한 행.';"""


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        DROP TABLE IF EXISTS "drug_symptoms";
        DROP TABLE IF EXISTS "drug_dosages";
        DROP TABLE IF EXISTS "drug_texts";
        DROP TABLE IF EXISTS "drug_side_effects";
        DROP TABLE IF EXISTS "drug_driving_warnings";
        DROP TABLE IF EXISTS "drug_ingredients";
        DROP TABLE IF EXISTS "drug_aliases";
        DROP TABLE IF EXISTS "drug_actions";
        DROP TABLE IF EXISTS "drugs";"""


MODELS_STATE = (
    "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"
)
