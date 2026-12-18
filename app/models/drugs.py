from enum import StrEnum

from tortoise import fields, models

# ERD에 있던 컬럼은 이름을 ERD 기준으로 두고, 정제 과정에서 새로 생긴 컬럼·테이블은 "[신규]"로 표시.
# 아직 채울 데이터가 없는 컬럼은 NULL 허용. 쓰지 않기로 하면 마이그레이션으로 삭제한다.


class TextSection(StrEnum):
    # 초안 범위: e약은요 원문 섹션 (보관법은 팀 논의로 제외)
    # 상세 데이터(P)를 넣을 때 PRECAUTION(사용상의 주의사항) 등을 추가
    EFFICACY = "EFFICACY"  # 효능·효과 (D열)
    DOSAGE = "DOSAGE"  # 용법·용량 (E열)
    WARNING = "WARNING"  # 경고 (F열)
    CAUTION = "CAUTION"  # 주의사항 (G열)
    INTERACTION = "INTERACTION"  # 상호작용 (H열)
    SIDE_EFFECT = "SIDE_EFFECT"  # 부작용 (I열)


class TextSource(StrEnum):
    E_YAK_EUN_YO = "E_YAK_EUN_YO"  # 식약처 e약은요
    MFDS_PERMIT = "MFDS_PERMIT"  # 식약처 의약품 허가정보 (예전 scripts/load_mfds.py 적재분, 지금은 MFDS_DETAIL 사용)
    MFDS_DETAIL = "MFDS_DETAIL"  # 식약처 의약품 제품 허가정보 (전처리 01_원문)


class DrivingCode(StrEnum):
    DW_01 = "DW-01"
    DW_02 = "DW-02"
    DW_03 = "DW-03"
    DW_04 = "DW-04"


# 운전주의 분류 설명 (요구사항 정의서 8. 주의정보 분류 체계). DB 컬럼이 아니라 코드 상수.
#   type : 유형
#   label: 결과 화면 표시 이름 (계기판 4단계, 12/17 팀 확정: 운전 삼가 / 졸음 주의 / 집중 주의 / 주의 없음).
#          실제 안내는 원문 문장(drug_driving_warnings)을 우선 보여 주고, 문장이 없을 때 이 이름을 쓴다.
#   DW-04 '주의 없음'은 공식 자료에 운전 주의 문구가 없다는 뜻이지 운전해도 안전하다는 뜻이 아니다 (SAF-002)
DRIVING_CODE_INFO = {
    DrivingCode.DW_01: {"type": "운전 회피 관련 명시적 경고", "label": "운전 삼가"},
    DrivingCode.DW_02: {"type": "졸음·진정 관련 주의", "label": "졸음 주의"},
    DrivingCode.DW_03: {"type": "어지러움, 시야, 인지 등 운전 관련 주의", "label": "집중 주의"},
    DrivingCode.DW_04: {"type": "공식 자료에 운전 주의 문구 없음", "label": "주의 없음"},
}


class DrivingCheckStatus(StrEnum):
    # 값은 백엔드(feat/backend) 정의를 따름
    WARNING_FOUND = "WARNING_FOUND"  # 운전 관련 문구 있음 (DW-01~03)
    NO_WARNING_TEXT = "NO_WARNING_TEXT"  # 분석했지만 문구 없음 → "확인 필요" (DW-04)
    NOT_ANALYZED = "NOT_ANALYZED"  # 원문 없음·미분석 (DW-04)


class DrivingWarningType(StrEnum):
    # 값은 백엔드(feat/backend) 정의를 따름
    AVOID_DRIVING = "AVOID_DRIVING"  # DW-01 운전·기계조작 회피 명시
    DROWSINESS = "DROWSINESS"  # DW-02 졸음·진정
    DIZZINESS_VISION = "DIZZINESS_VISION"  # DW-03 어지러움·시야


class AliasType(StrEnum):
    # 값은 백엔드(feat/backend) 정의를 따름
    SHORT_NAME = "SHORT_NAME"
    OCR_TYPO = "OCR_TYPO"
    USER_CORRECTED = "USER_CORRECTED"


class ExtractedBy(StrEnum):
    # ERD의 extracted_by enum. 백엔드는 MODEL 대신 LLM을 씀 → ERD 확인 후 하나로 (지금 데이터는 전부 RULE)
    RULE = "RULE"  # 규칙 기반 정제
    MODEL = "MODEL"  # AI 모델 추출
    MANUAL = "MANUAL"  # 사람이 직접 입력·검수


class DosageKind(StrEnum):
    RULE = "RULE"  # 용법 규칙: 대상·용량·횟수가 구조화된 행
    GUIDE = "GUIDE"  # 추가 안내: 구조화되지 않은 안내 문장


class Confidence(StrEnum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class Drug(models.Model):
    """의약품 마스터. 품목기준코드(item_seq) 하나당 한 행.

    ERD의 efficacy, dosage, precautions(원문) 컬럼은 drug_texts 테이블로 옮겼다.
    """

    id = fields.BigIntField(primary_key=True)
    item_seq = fields.CharField(max_length=20, unique=True)
    item_name = fields.CharField(max_length=500)  # ERD product_name (API명세서 이름 사용)
    item_name_normalized = fields.CharField(max_length=500, db_index=True)  # [신규] 검색·OCR 매칭용
    entp_name = fields.CharField(max_length=100, null=True)  # ERD company (API명세서 이름 사용)
    bizrno = fields.CharField(max_length=10, null=True)  # [신규] 업체 사업자등록번호
    ingredient_code = fields.CharField(max_length=20, null=True, db_index=True)  # 대표 성분 (허가정보 필요)
    ingredient_name = fields.CharField(max_length=300, null=True)
    dosage_form = fields.CharField(max_length=50, null=True)  # 제형
    class_name = fields.CharField(max_length=100, null=True)  # 약효 분류
    edi_code = fields.CharField(max_length=20, null=True)  # 보험코드
    is_prescription = fields.BooleanField(null=True)
    cancel_status = fields.CharField(max_length=20, null=True)  # [신규] 정상·취하 등
    change_date = fields.DateField(null=True)  # [신규] 허가 변경일
    easy_summary = fields.TextField(null=True)  # 쉬운 요약
    pill_image_url = fields.CharField(max_length=500, null=True)
    pill_shape = fields.CharField(max_length=50, null=True)
    pill_color = fields.CharField(max_length=50, null=True)
    pill_imprint = fields.CharField(max_length=50, null=True)
    # 운전주의 분류: 기준 두 가지를 모두 보관, 서비스에서 어느 쪽을 쓸지는 팀 결정
    dw_code_strict = fields.CharEnumField(enum_type=DrivingCode, null=True)  # [신규]
    dw_code_broad = fields.CharEnumField(enum_type=DrivingCode, null=True)  # [신규]
    # scripts/load_e_yak.py가 운전주의 분류에서 채운다 (어느 기준을 쓰는지는 스크립트의 DRIVING_STATUS_BASIS)
    driving_check_status = fields.CharEnumField(
        enum_type=DrivingCheckStatus, max_length=20, default=DrivingCheckStatus.NOT_ANALYZED
    )
    driving_analyzed_at = fields.DatetimeField(null=True)
    symptom_tags: fields.JSONField[list[str] | None] = fields.JSONField(null=True)  # [신규] 품목 단위 증상 태그 목록
    source_updated_at = fields.DateField(null=True)
    fetched_at = fields.DatetimeField(null=True)
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    class Meta:
        table = "drugs"


class DrugIngredient(models.Model):
    """성분·함량 (복합제는 여러 행). 허가정보를 받으면 채운다."""

    id = fields.BigIntField(primary_key=True)
    drug: fields.ForeignKeyRelation[Drug] = fields.ForeignKeyField(
        "models.Drug", related_name="ingredients", on_delete=fields.CASCADE, db_index=True
    )
    # 허가정보에 코드·함량이 빠진 성분이 있을 수 있어 NULL 허용 (백엔드 정의와 같음)
    ingredient_code = fields.CharField(max_length=20, null=True, db_index=True)
    ingredient_name = fields.CharField(max_length=200)
    amount = fields.DecimalField(max_digits=10, decimal_places=3, null=True)
    unit = fields.CharField(max_length=10, null=True)

    class Meta:
        table = "drug_ingredients"


class DrugAlias(models.Model):
    """제품명 별칭 (OCR 매칭·검색용)."""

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


class DrugText(models.Model):
    """[신규] 의약품 원문. 품목 x 섹션 x 출처마다 한 행."""

    id = fields.BigIntField(primary_key=True)
    drug: fields.ForeignKeyRelation[Drug] = fields.ForeignKeyField(
        "models.Drug", related_name="texts", on_delete=fields.CASCADE
    )
    section = fields.CharEnumField(enum_type=TextSection)
    source = fields.CharEnumField(enum_type=TextSource)
    raw_text = fields.TextField()
    source_updated_at = fields.DateField(null=True)
    fetched_at = fields.DatetimeField(null=True)
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    class Meta:
        table = "drug_texts"
        unique_together = (("drug", "section", "source"),)


class DrugDosage(models.Model):
    """용법·용량 규칙과 추가 안내 (시트: 복용법). 연령은 개월 단위."""

    id = fields.BigIntField(primary_key=True)
    drug: fields.ForeignKeyRelation[Drug] = fields.ForeignKeyField(
        "models.Drug", related_name="dosages", on_delete=fields.CASCADE
    )
    seq = fields.SmallIntField()  # [신규] 품목 안 행 순서
    kind = fields.CharEnumField(enum_type=DosageKind)  # [신규]
    sentence_no = fields.SmallIntField(null=True)  # [신규]
    target_text = fields.CharField(max_length=100, null=True)  # 대상
    target_group = fields.CharField(max_length=50, null=True)  # [신규] 대상 집단
    age_min_months = fields.SmallIntField(null=True)  # [신규]
    age_max_months = fields.SmallIntField(null=True)  # [신규]
    condition_text = fields.TextField(null=True)
    # ERD는 numeric(8,2)이지만 2/3병 같은 값(0.6667)이 있어 소수 넷째 자리까지
    dose_min = fields.DecimalField(max_digits=10, decimal_places=4, null=True)
    dose_max = fields.DecimalField(max_digits=10, decimal_places=4, null=True)
    dose_unit = fields.CharField(max_length=20, null=True)
    dose_raw = fields.CharField(max_length=100, null=True)  # [신규] 1회량 원문
    times_min = fields.SmallIntField(null=True)  # 1일 최소 횟수
    times_max = fields.SmallIntField(null=True)  # 1일 최대 횟수
    times_max_limit = fields.SmallIntField(null=True)  # [신규] 1일 최대 횟수 제한
    daily_max_raw = fields.CharField(max_length=100, null=True)  # [신규] 1일 최대량 문구
    min_interval_hours = fields.SmallIntField(null=True)  # [신규]
    timing = fields.CharField(max_length=100, null=True)  # [신규] 복용 시점
    route = fields.CharField(max_length=30, null=True)  # 투여 방법
    duration = fields.CharField(max_length=50, null=True)  # [신규] 투여 기간
    adjustment_text = fields.TextField(null=True)  # [신규] 증감 문구
    guide_text = fields.TextField(null=True)  # [신규] 안내 문장 (GUIDE 행)
    guide_tags: fields.JSONField[list[str] | None] = fields.JSONField(null=True)  # [신규] 안내 태그 목록
    confidence = fields.CharEnumField(enum_type=Confidence, null=True)  # [신규] 추출 신뢰도
    source_text = fields.TextField(null=True)  # 근거 원문
    extracted_by = fields.CharEnumField(enum_type=ExtractedBy, default=ExtractedBy.RULE)
    verified = fields.BooleanField(default=False)
    source_updated_at = fields.DateField(null=True)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "drug_dosages"
        unique_together = (("drug", "seq"),)


class DrugDrivingWarning(models.Model):
    """운전주의 근거 문장과 원문 위치. 문장 단위 분석 결과가 나오면 채운다."""

    id = fields.BigIntField(primary_key=True)
    drug: fields.ForeignKeyRelation[Drug] = fields.ForeignKeyField(
        "models.Drug", related_name="driving_warnings", on_delete=fields.CASCADE, db_index=True
    )
    warning_type = fields.CharEnumField(enum_type=DrivingWarningType, max_length=20)
    source_field = fields.CharField(max_length=30)  # 원문 섹션 (drug_texts.section 값)
    source_text = fields.TextField()
    start_offset = fields.IntField()  # drug_texts.raw_text 기준 위치
    end_offset = fields.IntField()
    summary = fields.TextField(null=True)
    detected_by = fields.CharEnumField(enum_type=ExtractedBy)
    verified = fields.BooleanField(default=False)
    source_updated_at = fields.DateField(null=True)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "drug_driving_warnings"


class DrugSymptom(models.Model):
    """[신규] 효능 원문에서 뽑은 증상·질환 용어 (시트: 증상)."""

    id = fields.BigIntField(primary_key=True)
    drug: fields.ForeignKeyRelation[Drug] = fields.ForeignKeyField(
        "models.Drug", related_name="symptoms", on_delete=fields.CASCADE
    )
    seq = fields.SmallIntField()
    raw_term = fields.CharField(max_length=100)
    category = fields.CharField(max_length=20)
    standard_term = fields.CharField(max_length=50)
    easy_term = fields.CharField(max_length=100)
    confidence = fields.CharField(max_length=10)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "drug_symptoms"
        unique_together = (("drug", "seq"),)


class DrugSideEffect(models.Model):
    """[신규] 부작용 원문을 항목별로 나눈 결과 (시트: 부작용)."""

    id = fields.BigIntField(primary_key=True)
    drug: fields.ForeignKeyRelation[Drug] = fields.ForeignKeyField(
        "models.Drug", related_name="side_effects", on_delete=fields.CASCADE
    )
    seq = fields.SmallIntField()
    kind = fields.CharField(max_length=20)  # 유형: 부작용, 조건 안내, 기타 안내
    frequency = fields.CharField(max_length=20, null=True)
    frequency_basis = fields.CharField(max_length=20, null=True)  # 직접, 범위 추정
    effect = fields.CharField(max_length=100, null=True)
    standard_term = fields.CharField(max_length=50, null=True)
    easy_term = fields.CharField(max_length=100, null=True)
    detail = fields.CharField(max_length=100, null=True)
    body_system = fields.CharField(max_length=20, null=True)
    target = fields.CharField(max_length=100, null=True)
    condition = fields.CharField(max_length=100, null=True)
    note = fields.TextField(null=True)
    extracted_by = fields.CharEnumField(enum_type=ExtractedBy, default=ExtractedBy.RULE)
    verified = fields.BooleanField(default=False)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "drug_side_effects"
        unique_together = (("drug", "seq"),)


class DrugAction(models.Model):
    """[신규] 경고·주의사항·상호작용·부작용 원문에서 뽑은 대상별 처치 (시트: 처치방법).

    target이 NULL이면 그 약을 쓰는 모든 환자에게 해당한다.
    """

    id = fields.BigIntField(primary_key=True)
    drug: fields.ForeignKeyRelation[Drug] = fields.ForeignKeyField(
        "models.Drug", related_name="actions", on_delete=fields.CASCADE
    )
    seq = fields.IntField()  # 품목 안 행 순서
    section = fields.CharEnumField(enum_type=TextSection)  # WARNING, CAUTION, INTERACTION, SIDE_EFFECT
    frequency = fields.CharField(max_length=20, null=True)
    target = fields.TextField(null=True)
    condition = fields.CharField(max_length=50, null=True)
    action = fields.TextField(null=True)
    action_type = fields.CharField(max_length=20, null=True)  # 조치 분류 (상호작용 행만)
    extracted_by = fields.CharEnumField(enum_type=ExtractedBy, default=ExtractedBy.RULE)
    verified = fields.BooleanField(default=False)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "drug_actions"
        unique_together = (("drug", "seq"),)


class DrugSafetyFlag(models.Model):
    """[신규] 주의사항 원문에서 뽑은 운전·졸음·어지러움·음주 주의 여부 (전처리 08_주의사항 시트).

    drugs에 아직 없는 약도 담을 수 있게 drug_id 대신 item_seq를 키로 둔다.
    값이 None이면 추출 결과가 비어 있던 것(모름)이고, N(False)과 다르다.
    """

    item_seq = fields.CharField(max_length=20, primary_key=True)
    drive_caution = fields.BooleanField(null=True)  # 운전주의
    drowsiness = fields.BooleanField(null=True)  # 졸음
    dizziness = fields.BooleanField(null=True)  # 어지러움
    alcohol_caution = fields.BooleanField(null=True)  # 음주주의
    extracted_by = fields.CharEnumField(enum_type=ExtractedBy, default=ExtractedBy.MODEL)
    verified = fields.BooleanField(default=False)
    source_name = fields.CharField(max_length=50)  # 적재한 데이터 묶음 이름
    loaded_at = fields.DatetimeField(auto_now=True)

    class Meta:
        table = "drug_safety_flags"


class DrugBarcode(models.Model):
    """[신규] 표준코드(바코드, 전처리 12_바코드 시트). 포장 사진에 찍힌 13자리 코드로 제품을 찾는다.

    포장 단위마다 코드가 달라 한 품목에 여러 행. drug_safety_flags처럼 drugs에 아직 없는 약도 담도록 item_seq로 연결한다.
    """

    id = fields.BigIntField(primary_key=True)
    item_seq = fields.CharField(max_length=20, db_index=True)
    barcode = fields.CharField(max_length=14, db_index=True)
    source_name = fields.CharField(max_length=50)  # 적재한 데이터 묶음 이름
    loaded_at = fields.DatetimeField(auto_now=True)

    class Meta:
        table = "drug_barcodes"
        unique_together = (("item_seq", "barcode"),)


class DrugLabel(models.Model):
    """[신규] 포장·첨부문서 표기 정보 (전처리 01_원문의 영문명·업체·성상·저장방법·총량).

    OCR이 제품명 없는 포장 면(성분표·설명 면)을 매칭할 때 쓴다. 같은 성분 복제약을 성상·저장방법·제조자로 구분한다.
    drug_safety_flags처럼 drugs에 아직 없는 약도 담도록 item_seq를 키로 둔다.
    """

    item_seq = fields.CharField(max_length=20, primary_key=True)
    english_name = fields.CharField(max_length=300, null=True)
    company_english = fields.CharField(max_length=200, null=True)
    manufacturer = fields.CharField(max_length=500, null=True)  # 위탁 제조자 (쉼표로 여러 곳)
    appearance = fields.TextField(null=True)  # 성상 원문
    storage = fields.TextField(null=True)  # 저장방법 원문
    total_content = fields.TextField(null=True)  # 총량 원문
    source_name = fields.CharField(max_length=50)
    loaded_at = fields.DatetimeField(auto_now=True)

    class Meta:
        table = "drug_labels"
