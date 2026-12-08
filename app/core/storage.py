"""업로드 파일 형식 판별.

원본 이미지는 즉시 파기·서버 미보관(NFR-004)이라 디스크에 저장하지 않는다.
업로드 바이트는 메모리에서 OCR로 바로 넘기고 처리가 끝나면 버린다.
"""

# 확장자·Content-Type은 클라이언트가 바꿀 수 있으므로 파일 앞부분(매직 넘버)으로 형식을 판별
_SIGNATURES: list[tuple[bytes, int, str, str]] = [
    # (시그니처, 위치, MIME, 확장자)
    (b"\xff\xd8\xff", 0, "image/jpeg", "jpg"),
    (b"\x89PNG\r\n\x1a\n", 0, "image/png", "png"),
    (b"%PDF", 0, "application/pdf", "pdf"),
]

ALLOWED_MIME_TYPES = ("image/jpeg", "image/png", "image/webp", "application/pdf")


def detect_file_type(head: bytes) -> tuple[str, str] | None:
    """파일 앞부분을 보고 (MIME, 확장자)를 반환. 허용하지 않는 형식이면 None."""
    for signature, offset, mime, ext in _SIGNATURES:
        if head[offset : offset + len(signature)] == signature:
            return mime, ext
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp", "webp"
    return None
