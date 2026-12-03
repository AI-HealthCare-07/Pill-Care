import asyncio
from pathlib import Path

from app.core import config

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


def _abs_path(rel_path: str) -> Path:
    base = Path(config.MEDIA_DIR).resolve()
    path = (base / rel_path).resolve()
    if base not in path.parents:
        raise ValueError("잘못된 파일 경로입니다.")
    return path


def _write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


async def save_file(rel_path: str, content: bytes) -> None:
    await asyncio.to_thread(_write, _abs_path(rel_path), content)


async def read_file(rel_path: str) -> bytes:
    return await asyncio.to_thread(_abs_path(rel_path).read_bytes)


async def delete_file(rel_path: str) -> None:
    await asyncio.to_thread(_abs_path(rel_path).unlink, missing_ok=True)
