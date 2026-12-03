from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        CREATE TABLE IF NOT EXISTS "documents" (
    "id" BIGSERIAL NOT NULL PRIMARY KEY,
    "upload_group_id" UUID NOT NULL,
    "doc_type" VARCHAR(20) NOT NULL,
    "file_path" VARCHAR(500) NOT NULL,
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
CREATE INDEX IF NOT EXISTS "idx_ocr_results_documen_732bf5" ON "ocr_results" ("document_id");"""


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        DROP TABLE IF EXISTS "documents";
        DROP TABLE IF EXISTS "ocr_results";"""


MODELS_STATE = (
    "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"
    "/xlZrqbt9ROpCumulKh3dDXf4Hu0EvTw=="
)
