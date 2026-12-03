from enum import StrEnum

from tortoise import fields, models


class DrivingCheckStatus(StrEnum):
    WARNING_FOUND = "WARNING_FOUND"  # 운전 관련 문구 있음 (DW-01~03)
    NO_WARNING_TEXT = "NO_WARNING_TEXT"  # 분석했지만 문구 없음 → "확인 필요" (DW-04)
    NOT_ANALYZED = "NOT_ANALYZED"  # 원문 없음·미분석 (DW-04)


class DrivingWarningType(StrEnum):
    AVOID_DRIVING = "AVOID_DRIVING"  # DW-01 운전·기계조작 회피 명시
    DROWSINESS = "DROWSINESS"  # DW-02 졸음·진정
    DIZZINESS_VISION = "DIZZINESS_VISION"  # DW-03 어지러움·시야


class ExtractedBy(StrEnum):
    RULE = "RULE"
    LLM = "LLM"
    MANUAL = "MANUAL"


class AliasType(StrEnum):
    SHORT_NAME = "SHORT_NAME"
    OCR_TYPO = "OCR_TYPO"
    USER_CORRECTED = "USER_CORRECTED"


class Drug(models.Model):
    id = fields.BigIntField(primary_key=True)
    item_seq = fields.CharField(max_length=20, unique=True)  # 식약처 품목기준코드
    product_name = fields.CharField(max_length=200, db_index=True)
    company = fields.CharField(max_length=100, null=True)
    ingredient_code = fields.CharField(max_length=20, null=True, db_index=True)
    ingredient_name = fields.CharField(max_length=300, null=True)
    dosage_form = fields.CharField(max_length=30, null=True)
    class_name = fields.CharField(max_length=100, null=True)
    edi_code = fields.CharField(max_length=20, null=True)
    is_prescription = fields.BooleanField(default=False)
    efficacy = fields.TextField(null=True)
    dosage = fields.TextField(null=True)
    # 경고·주의사항·상호작용·부작용을 [섹션명] 머리말로 구분해 저장 (app/services/drug_text.py)
    precautions = fields.TextField(null=True)
    easy_summary = fields.TextField(null=True)
    pill_image_url = fields.CharField(max_length=500, null=True)
    pill_shape = fields.CharField(max_length=30, null=True)
    pill_color = fields.CharField(max_length=30, null=True)
    pill_imprint = fields.CharField(max_length=50, null=True)
    driving_check_status = fields.CharEnumField(
        enum_type=DrivingCheckStatus, max_length=20, default=DrivingCheckStatus.NOT_ANALYZED
    )
    driving_analyzed_at = fields.DatetimeField(null=True)
    source_updated_at = fields.DateField(null=True)
    fetched_at = fields.DatetimeField(null=True)
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    ingredients: fields.ReverseRelation["DrugIngredient"]
    dosages: fields.ReverseRelation["DrugDosage"]
    driving_warnings: fields.ReverseRelation["DrugDrivingWarning"]
    aliases: fields.ReverseRelation["DrugAlias"]

    class Meta:
        table = "drugs"


class DrugIngredient(models.Model):
    id = fields.BigIntField(primary_key=True)
    drug: fields.ForeignKeyRelation[Drug] = fields.ForeignKeyField(
        "models.Drug", related_name="ingredients", on_delete=fields.CASCADE, db_index=True
    )
    ingredient_code = fields.CharField(max_length=20, null=True, db_index=True)
    ingredient_name = fields.CharField(max_length=200)
    amount = fields.DecimalField(max_digits=10, decimal_places=3, null=True)
    unit = fields.CharField(max_length=10, null=True)

    class Meta:
        table = "drug_ingredients"


class DrugDosage(models.Model):
    """허가 용법·용량을 구조화한 값 (개인 처방 용량은 medications)."""

    id = fields.BigIntField(primary_key=True)
    drug: fields.ForeignKeyRelation[Drug] = fields.ForeignKeyField(
        "models.Drug", related_name="dosages", on_delete=fields.CASCADE, db_index=True
    )
    target_text = fields.CharField(max_length=100, null=True)
    dose_min = fields.DecimalField(max_digits=8, decimal_places=2, null=True)
    dose_max = fields.DecimalField(max_digits=8, decimal_places=2, null=True)
    dose_unit = fields.CharField(max_length=20, null=True)
    times_min = fields.SmallIntField(null=True)
    times_max = fields.SmallIntField(null=True)
    route = fields.CharField(max_length=30, null=True)
    condition_text = fields.CharField(max_length=300, null=True)
    source_text = fields.TextField()
    extracted_by = fields.CharEnumField(enum_type=ExtractedBy, max_length=10)
    verified = fields.BooleanField(default=False)
    source_updated_at = fields.DateField(null=True)

    class Meta:
        table = "drug_dosages"


class DrugDrivingWarning(models.Model):
    id = fields.BigIntField(primary_key=True)
    drug: fields.ForeignKeyRelation[Drug] = fields.ForeignKeyField(
        "models.Drug", related_name="driving_warnings", on_delete=fields.CASCADE, db_index=True
    )
    warning_type = fields.CharEnumField(enum_type=DrivingWarningType, max_length=20)
    source_field = fields.CharField(max_length=30)
    source_text = fields.TextField()
    start_offset = fields.IntField()
    end_offset = fields.IntField()
    summary = fields.TextField(null=True)
    detected_by = fields.CharEnumField(enum_type=ExtractedBy, max_length=10)
    verified = fields.BooleanField(default=False)
    source_updated_at = fields.DateField(null=True)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "drug_driving_warnings"


class DrugAlias(models.Model):
    id = fields.BigIntField(primary_key=True)
    drug: fields.ForeignKeyRelation[Drug] = fields.ForeignKeyField(
        "models.Drug", related_name="aliases", on_delete=fields.CASCADE, db_index=True
    )
    alias = fields.CharField(max_length=200)
    alias_normalized = fields.CharField(max_length=200, db_index=True)
    alias_type = fields.CharEnumField(enum_type=AliasType, max_length=20)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "drug_aliases"


class HealthContent(models.Model):
    id = fields.BigIntField(primary_key=True)
    title = fields.CharField(max_length=200)
    body = fields.TextField()
    source_name = fields.CharField(max_length=100)
    source_url = fields.CharField(max_length=500, null=True)
    license = fields.CharField(max_length=30, null=True)
    fetched_at = fields.DatetimeField(null=True)

    class Meta:
        table = "health_contents"
