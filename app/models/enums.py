from enum import StrEnum


class JobStatus(StrEnum):
    """비동기 작업(OCR, 가이드 생성 등) 처리 상태."""

    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    DONE = "DONE"
    FAILED = "FAILED"
