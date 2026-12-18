"""원본(SQLite) db 모듈 자리 표시.

팀 백엔드는 PostgreSQL drugs 테이블에서 제품 목록을 읽어 엔진에 직접 넘기므로(app/services/ocr_yejin.py)
원본의 DB 직접 접근 경로(ocr_match.legacy_candidates, product_index.ensure 등)는 쓰지 않는다.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent


def connect():  # noqa: ANN201
    raise RuntimeError("팀 백엔드에서는 원본 SQLite DB를 쓰지 않습니다. app/services/ocr_yejin.py를 사용하세요.")


def execute(c, sql, params=()):  # noqa: ANN001, ANN201
    raise RuntimeError("팀 백엔드에서는 원본 SQLite DB를 쓰지 않습니다.")
