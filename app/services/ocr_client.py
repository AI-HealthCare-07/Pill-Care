"""OCR 엔진 연결부.

OCR 담당은 OcrClient 형식(recognize)에 맞춰 CLOVA OCR 클라이언트를 구현하고
get_ocr_client()에서 반환하도록 바꾸면 된다. 백엔드 흐름(상태 변경·결과 저장)은 수정할 필요 없음.
"""

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class OcrOutput:
    engine: str
    full_text: str
    avg_confidence: float | None = None
    raw_response: dict[str, Any] = field(default_factory=dict)


class OcrClient(Protocol):
    engine: str

    async def recognize(self, content: bytes, mime_type: str) -> OcrOutput: ...


# 개발용 고정 OCR 결과: 샘플 의약품(app/scripts/sample_data.py)과 연결되도록 작성. 2번째 줄은 OCR 오인식(5OOmg) 예시
STUB_PRESCRIPTION_TEXT = """처 방 전
교부일 2026-11-24
환자명 김지민   ○○내과의원
아모디핀정 5mg 1일 2회 1정 식후 30분 30일분
메트포르민정 5OOmg 1일 1회 1정 저녁 식사 직후 30일분
코메키나캡슐 1일 3회 1캡슐 식후 30분 3일분
조제 시 참고사항 없음"""


class StubOcrClient:
    """CLOVA 연동 전 개발·테스트용. 업로드 → 상태 조회 흐름을 프론트에서 먼저 붙여볼 수 있게 고정 결과를 반환."""

    engine = "STUB"

    async def recognize(self, content: bytes, mime_type: str) -> OcrOutput:
        return OcrOutput(
            engine=self.engine,
            full_text=STUB_PRESCRIPTION_TEXT,
            avg_confidence=0.99,
            raw_response={"stub": True, "bytes": len(content), "mime_type": mime_type},
        )


def get_ocr_client() -> OcrClient:
    # TODO(OCR 담당): config.CLOVA_OCR_URL / CLOVA_OCR_SECRET이 있으면 ClovaOcrClient 반환
    return StubOcrClient()
