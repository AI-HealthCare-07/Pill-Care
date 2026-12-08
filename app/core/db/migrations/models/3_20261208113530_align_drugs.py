from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        UPDATE "drugs" SET "driving_check_status" = 'NOT_ANALYZED' WHERE "driving_check_status" IS NULL;
        ALTER TABLE "drugs" ALTER COLUMN "driving_check_status" SET DEFAULT 'NOT_ANALYZED';
        ALTER TABLE "drugs" ALTER COLUMN "driving_check_status" SET NOT NULL;
        ALTER TABLE "drugs" ALTER COLUMN "driving_check_status" TYPE VARCHAR(20) USING "driving_check_status"::VARCHAR(20);
        COMMENT ON COLUMN "drugs"."driving_check_status" IS 'WARNING_FOUND: WARNING_FOUND
NO_WARNING_TEXT: NO_WARNING_TEXT
NOT_ANALYZED: NOT_ANALYZED';
        ALTER TABLE "drugs" ALTER COLUMN "ingredient_name" TYPE VARCHAR(300) USING "ingredient_name"::VARCHAR(300);
        ALTER TABLE "drugs" ALTER COLUMN "pill_image_url" TYPE VARCHAR(500) USING "pill_image_url"::VARCHAR(500);
        ALTER TABLE "drug_aliases" ALTER COLUMN "alias_type" TYPE VARCHAR(20) USING "alias_type"::VARCHAR(20);
        COMMENT ON COLUMN "drug_aliases"."alias_type" IS 'SHORT_NAME: SHORT_NAME
OCR_TYPO: OCR_TYPO
USER_CORRECTED: USER_CORRECTED';
        ALTER TABLE "drug_driving_warnings" ALTER COLUMN "warning_type" TYPE VARCHAR(20) USING "warning_type"::VARCHAR(20);
        COMMENT ON COLUMN "drug_driving_warnings"."warning_type" IS 'AVOID_DRIVING: AVOID_DRIVING
DROWSINESS: DROWSINESS
DIZZINESS_VISION: DIZZINESS_VISION';
        ALTER TABLE "drug_ingredients" ALTER COLUMN "unit" DROP NOT NULL;
        ALTER TABLE "drug_ingredients" ALTER COLUMN "amount" DROP NOT NULL;
        ALTER TABLE "drug_ingredients" ALTER COLUMN "ingredient_code" DROP NOT NULL;
        CREATE INDEX IF NOT EXISTS "idx_drugs_ingredi_199e59" ON "drugs" ("ingredient_code");
        CREATE INDEX IF NOT EXISTS "idx_drug_aliase_drug_id_0bb7dc" ON "drug_aliases" ("drug_id");
        CREATE INDEX IF NOT EXISTS "idx_drug_drivin_drug_id_0a55a0" ON "drug_driving_warnings" ("drug_id");
        CREATE INDEX IF NOT EXISTS "idx_drug_ingred_drug_id_63036c" ON "drug_ingredients" ("drug_id");
        CREATE INDEX IF NOT EXISTS "idx_drug_ingred_ingredi_77d396" ON "drug_ingredients" ("ingredient_code");"""


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        DROP INDEX IF EXISTS "idx_drug_drivin_drug_id_0a55a0";
        DROP INDEX IF EXISTS "idx_drug_ingred_ingredi_77d396";
        DROP INDEX IF EXISTS "idx_drug_ingred_drug_id_63036c";
        DROP INDEX IF EXISTS "idx_drug_aliase_drug_id_0bb7dc";
        DROP INDEX IF EXISTS "idx_drugs_ingredi_199e59";
        ALTER TABLE "drugs" ALTER COLUMN "driving_check_status" TYPE VARCHAR(20) USING "driving_check_status"::VARCHAR(20);
        ALTER TABLE "drugs" ALTER COLUMN "driving_check_status" DROP NOT NULL;
        ALTER TABLE "drugs" ALTER COLUMN "driving_check_status" DROP DEFAULT;
        COMMENT ON COLUMN "drugs"."driving_check_status" IS NULL;
        ALTER TABLE "drugs" ALTER COLUMN "ingredient_name" TYPE VARCHAR(200) USING "ingredient_name"::VARCHAR(200);
        ALTER TABLE "drugs" ALTER COLUMN "pill_image_url" TYPE VARCHAR(255) USING "pill_image_url"::VARCHAR(255);
        ALTER TABLE "drug_aliases" ALTER COLUMN "alias_type" TYPE VARCHAR(20) USING "alias_type"::VARCHAR(20);
        COMMENT ON COLUMN "drug_aliases"."alias_type" IS NULL;
        ALTER TABLE "drug_ingredients" ALTER COLUMN "unit" SET NOT NULL;
        ALTER TABLE "drug_ingredients" ALTER COLUMN "amount" SET NOT NULL;
        ALTER TABLE "drug_ingredients" ALTER COLUMN "ingredient_code" SET NOT NULL;
        ALTER TABLE "drug_driving_warnings" ALTER COLUMN "warning_type" TYPE VARCHAR(30) USING "warning_type"::VARCHAR(30);
        COMMENT ON COLUMN "drug_driving_warnings"."warning_type" IS NULL;"""


MODELS_STATE = (
    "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"
    "3sWFMETtTYeQ5cG6TB6s9PVo//w/2Iea7Q=="
)
