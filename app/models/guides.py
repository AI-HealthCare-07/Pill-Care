"""가이드·근거 공용 enum.

백엔드(feat/backend) app/models/guides.py의 enum만 먼저 가져왔다. Guide 모델은 백엔드가 합쳐질 때 들어온다.
[챗봇] 표시는 백엔드 원본에 더한 값이다.
"""

from enum import StrEnum


class SourceType(StrEnum):
    DRUG = "DRUG"
    DOSAGE = "DOSAGE"
    DRIVING_WARNING = "DRIVING_WARNING"
    HEALTH_INFO = "HEALTH_INFO"
    DRUG_TEXT = "DRUG_TEXT"  # [챗봇] 의약품 원문 문장 (drug_texts)


class RatingType(StrEnum):
    UP = "UP"
    DOWN = "DOWN"


class FeedbackReason(StrEnum):
    HARD_TO_UNDERSTAND = "HARD_TO_UNDERSTAND"
    WRONG_INFO = "WRONG_INFO"
    NOT_HELPFUL = "NOT_HELPFUL"
