"""e약은요 초안 데이터(e약은요_항목별정리.xlsx)를 의약품 테이블에 적재한다.

실행 (프로젝트 맨 위 폴더에서):
    uv run --with openpyxl python scripts/load_e_yak.py --file ~/Downloads/DB/e약은요_항목별정리.xlsx
    uv run --with openpyxl python scripts/load_e_yak.py --file ... --dry-run   # DB 없이 변환·검사만
    uv run --with openpyxl python scripts/load_e_yak.py --file ... --preview   # DB에 적용해 보고 집계만 본 뒤 취소

동작 (upsert: ID가 유지되는 방식)
- 엑셀 5개 시트를 읽어 drugs, drug_texts, drug_symptoms, drug_dosages, drug_side_effects, drug_actions에 넣는다.
- drugs는 item_seq 기준으로 있으면 수정, 없으면 추가한다. drugs.id는 바뀌지 않는다.
- 하위 테이블은 품목 안 키로 upsert한다.
    drug_texts: (drug_id, section, source) / 나머지: (drug_id, seq)
  파일에서 사라진 행만 지운다. 그대로인 행은 건드리지 않으므로 id·created_at이 유지된다.
- 값이 실제로 달라진 행만 UPDATE한다 (updated_at도 그때만 바뀜). 달라진 행의 verified는 False로 되돌린다.
- 파일에 없는 품목은 지우지 않고 개수만 알린다 (나중에 medications 등이 참조하므로).
- 전체가 한 트랜잭션이다. 중간에 실패하거나 마지막 검증에서 행 수가 맞지 않으면 전부 취소된다.

주의: (drug_id, seq) 키는 "품목 안 몇 번째 행"이다. 엑셀에서 중간에 행이 끼거나 빠지면 뒤 행들의 seq가
밀려 같은 id에 다른 내용이 들어간다. 실행 결과의 "수정" 수와 예시를 보고, 예상보다 많으면 --preview로 먼저 확인한다.

엑셀 파일은 git에 올리지 않는다. 경로는 인자로 받는다.
"""

import argparse
import asyncio
import json
import sys
import time
import unicodedata
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # scripts/에서 실행해도 app 패키지를 찾도록

from tortoise import Tortoise  # noqa: E402
from tortoise.exceptions import IntegrityError  # noqa: E402
from tortoise.transactions import in_transaction  # noqa: E402

from app.core.db.databases import TORTOISE_ORM  # noqa: E402
from app.models.drugs import (  # noqa: E402
    Confidence,
    DosageKind,
    DrivingCheckStatus,
    DrivingCode,
    ExtractedBy,
    TextSection,
    TextSource,
)

# drugs.driving_check_status를 어느 분류 기준으로 채울지 ("broad" 넓게 / "strict" 엄격).
# 엄격/넓게 중 무엇을 쓸지는 팀 결정 전이라 임시로 넓게 (LLM 의견: 경고 표시는 넓게). 바꾸면 재적재만 하면 됨
DRIVING_STATUS_BASIS = "broad"

BATCH_SIZE = 2000
PG_MAX_PARAMS = 32767  # PostgreSQL 한 문장에 넣을 수 있는 파라미터 수 한도

# ---------------------------------------------------------------------------
# 한글 열 이름 → 컬럼 대응표
# ---------------------------------------------------------------------------

# 원문 시트: 섹션 열 → TextSection (보관법은 팀 결정으로 적재하지 않음)
TEXT_COLUMNS = {
    "효능(D)": TextSection.EFFICACY,
    "복용법(E)": TextSection.DOSAGE,
    "경고(F)": TextSection.WARNING,
    "주의사항(G)": TextSection.CAUTION,
    "상호작용(H)": TextSection.INTERACTION,
    "부작용(I)": TextSection.SIDE_EFFECT,
}

SYMPTOM_COLUMNS = {
    "순번": "seq",
    "원본 용어": "raw_term",
    "분류": "category",
    "표준 용어": "standard_term",
    "쉬운 표현": "easy_term",
    "확신도": "confidence",
}

DOSAGE_COLUMNS = {
    "문장 번호": "sentence_no",
    "대상": "target_text",
    "대상 집단": "target_group",
    "최소 연령(개월)": "age_min_months",
    "최대 연령(개월)": "age_max_months",
    "조건": "condition_text",
    "1회 최소량": "dose_min",
    "1회 최대량": "dose_max",
    "단위": "dose_unit",
    "1회량 원문": "dose_raw",
    "1일 최소 횟수": "times_min",
    "1일 최대 횟수": "times_max",
    "1일 최대 횟수 제한": "times_max_limit",
    "1일 최대량": "daily_max_raw",
    "최소 간격(시간)": "min_interval_hours",
    "복용 시점": "timing",
    "투여 방법": "route",
    "투여 기간": "duration",
    "증감 문구": "adjustment_text",
    "안내 문장": "guide_text",
    "안내 태그": "guide_tags",
    "추출 신뢰도": "confidence",
    "근거 원문": "source_text",
}
DOSAGE_INT = {
    "sentence_no",
    "age_min_months",
    "age_max_months",
    "times_min",
    "times_max",
    "times_max_limit",
    "min_interval_hours",
}
DOSAGE_DECIMAL = {"dose_min", "dose_max"}
DOSAGE_KIND = {"용법 규칙": DosageKind.RULE, "추가 안내": DosageKind.GUIDE}

SIDE_EFFECT_COLUMNS = {
    "순번": "seq",
    "유형": "kind",
    "빈도": "frequency",
    "빈도 근거": "frequency_basis",
    "부작용": "effect",
    "표준 용어": "standard_term",
    "쉬운 표현": "easy_term",
    "상세": "detail",
    "계통": "body_system",
    "대상": "target",
    "조건": "condition",
    "비고": "note",
}

ACTION_COLUMNS = {
    "빈도": "frequency",
    "대상": "target",  # 빈칸(NULL) = 그 약을 쓰는 모든 환자
    "조건": "condition",
    "처치내용": "action",
    "조치 분류": "action_type",
}
ACTION_SECTION = {
    "F 경고": TextSection.WARNING,
    "G 주의사항": TextSection.CAUTION,
    "H 상호작용": TextSection.INTERACTION,
    "I 부작용": TextSection.SIDE_EFFECT,
}


# ---------------------------------------------------------------------------
# 값 변환
# ---------------------------------------------------------------------------


def clean(v):
    """빈 문자열·공백만 있는 값은 None. 문자열이 아닌 값은 그대로."""
    if v is None:
        return None
    if isinstance(v, str):
        return v if v.strip() else None
    return v


def to_str(v):
    v = clean(v)
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v)


def to_int(v):
    v = clean(v)
    if v is None:
        return None
    f = float(v)
    if not f.is_integer():
        raise ValueError(f"정수가 아닌 값: {v!r}")
    return int(f)


def to_decimal(v):
    """1회량. 0.6667 같은 값이 있어 소수 4자리로 맞춘다."""
    v = clean(v)
    if v is None:
        return None
    return Decimal(str(v)).quantize(Decimal("0.0001"))


def to_item_seq(v):
    """품목코드. 엑셀에 숫자로 저장돼 있어도 문자열로. 9자리가 아니면 중단."""
    s = to_str(v)
    if s is None or not s.isdigit() or len(s) != 9:
        raise ValueError(f"품목코드 형식 오류: {v!r}")
    return s


def to_date(v):
    v = clean(v)
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v)[:10])


def to_tags(v):
    """'소화불량, 구역·구토' → ['소화불량', '구역·구토']"""
    s = to_str(v)
    if s is None:
        return None
    tags = [t.strip() for t in s.split(",") if t.strip()]
    return tags or None


def normalize_name(name: str) -> str:
    """검색·OCR 매칭용 제품명: 전각→반각(NFKC), 공백 제거, 영문 소문자.

    괄호 안 성분명 등은 지우지 않는다. 다른 표기는 drug_aliases에서 다룬다.
    """
    return "".join(unicodedata.normalize("NFKC", name).split()).lower()


# ---------------------------------------------------------------------------
# 엑셀 읽기
# ---------------------------------------------------------------------------


def read_sheet(wb, name: str) -> list[dict]:
    ws = wb[name]
    rows = ws.iter_rows(values_only=True)
    header = [h.strip() if isinstance(h, str) else h for h in next(rows)]
    out = []
    for r in rows:
        if r is None or all(c is None for c in r):
            continue
        # 끝쪽 빈칸이 생략된 짧은 행도 있다(저장한 프로그램에 따라 다름) → 헤더 길이만큼 None으로 채운다
        r = tuple(r) + (None,) * (len(header) - len(r))
        out.append(dict(zip(header, r, strict=False)))  # 헤더보다 긴 행의 남는 칸은 버림
    return out


def require_columns(sheet: str, rows: list[dict], columns) -> None:
    if not rows:
        raise ValueError(f"[{sheet}] 시트가 비어 있음")
    missing = [c for c in columns if c not in rows[0]]
    if missing:
        raise ValueError(f"[{sheet}] 시트에 열이 없음: {missing}")


def check_known(sheet: str, item_seq: str, known: dict) -> None:
    if item_seq not in known:
        raise ValueError(f"[{sheet}] 원문 시트에 없는 품목코드: {item_seq}")


def to_check_status(code: DrivingCode | None) -> DrivingCheckStatus:
    """운전주의 분류 → driving_check_status. 분류가 없으면 미분석."""
    if code is None:
        return DrivingCheckStatus.NOT_ANALYZED
    if code == DrivingCode.DW_04:
        return DrivingCheckStatus.NO_WARNING_TEXT
    return DrivingCheckStatus.WARNING_FOUND


def build_symptom_tags(rows: list[dict]) -> dict[str, list | None]:
    """품목 단위 증상 태그 (증상 시트에 품목마다 같은 값이 반복됨)."""
    symptom_tags: dict[str, list | None] = {}
    for r in rows:
        seq = to_item_seq(r["품목코드"])
        if symptom_tags.get(seq) is None:
            symptom_tags[seq] = to_tags(r["증상 태그(품목)"])
    return symptom_tags


def build_drugs_and_texts(rows: list[dict], symptom_tags: dict) -> tuple[list[dict], list[dict], dict]:
    """원문 시트 → drugs, drug_texts. 품목별 수정일(updated)도 돌려준다."""
    drugs, texts = [], []
    updated: dict[str, date | None] = {}
    for r in rows:
        seq = to_item_seq(r["품목코드"])
        if seq in updated:
            raise ValueError(f"[원문] 품목코드 중복: {seq}")
        upd = to_date(r["수정일"])
        updated[seq] = upd
        name = to_str(r["제품명"])
        strict = DrivingCode(r["운전주의 분류(엄격)"]) if clean(r["운전주의 분류(엄격)"]) else None
        broad = DrivingCode(r["운전주의 분류(넓게)"]) if clean(r["운전주의 분류(넓게)"]) else None
        drugs.append(
            {
                "item_seq": seq,
                "item_name": name,
                "item_name_normalized": normalize_name(name),
                "entp_name": to_str(r["업체명"]),
                "pill_image_url": to_str(r["낱알 이미지"]),
                "dw_code_strict": strict,
                "dw_code_broad": broad,
                "driving_check_status": to_check_status(broad if DRIVING_STATUS_BASIS == "broad" else strict),
                "symptom_tags": symptom_tags.get(seq),
                "source_updated_at": upd,
            }
        )
        for col, section in TEXT_COLUMNS.items():
            text = clean(r[col])
            if text is None:
                continue
            texts.append(
                {
                    "item_seq": seq,
                    "section": section,
                    "source": TextSource.E_YAK_EUN_YO,
                    "raw_text": text,  # 시트 값 그대로 (운전주의 offset 기준)
                    "source_updated_at": upd,
                }
            )
    return drugs, texts, updated


def build_seq_sheet(sheet: str, rows: list[dict], columns: dict, known: dict) -> list[dict]:
    """증상·부작용 시트: 시트의 '순번'을 seq로 쓰고 나머지 열은 문자열."""
    out = []
    for r in rows:
        seq = to_item_seq(r["품목코드"])
        check_known(sheet, seq, known)
        row = {"item_seq": seq}
        for col, field in columns.items():
            row[field] = to_int(r[col]) if field == "seq" else to_str(r[col])
        out.append(row)
    return out


def to_dosage_value(field: str, v):
    if field in DOSAGE_INT:
        return to_int(v)
    if field in DOSAGE_DECIMAL:
        return to_decimal(v)
    if field == "guide_tags":
        return to_tags(v)
    if field == "confidence":
        return Confidence(v) if clean(v) else None
    return to_str(v)


def build_dosages(rows: list[dict], updated: dict) -> list[dict]:
    """복용법 시트. seq는 품목 안 행 순서 (시트 순서 유지)."""
    out: list[dict] = []
    counter: defaultdict[str, int] = defaultdict(int)
    for r in rows:
        seq = to_item_seq(r["품목코드"])
        check_known("복용법", seq, updated)
        counter[seq] += 1
        row = {"item_seq": seq, "seq": counter[seq], "kind": DOSAGE_KIND[r["구분"]], "source_updated_at": updated[seq]}
        for col, field in DOSAGE_COLUMNS.items():
            row[field] = to_dosage_value(field, r[col])
        out.append(row)
    return out


def build_actions(rows: list[dict], known: dict) -> list[dict]:
    """처치방법 시트. seq는 품목 안 행 순서 (시트 순서 유지)."""
    out: list[dict] = []
    counter: defaultdict[str, int] = defaultdict(int)
    for r in rows:
        seq = to_item_seq(r["품목코드"])
        check_known("처치방법", seq, known)
        counter[seq] += 1
        row = {"item_seq": seq, "seq": counter[seq], "section": ACTION_SECTION[r["출처"]]}
        for col, field in ACTION_COLUMNS.items():
            row[field] = to_str(r[col])
        out.append(row)
    return out


def check_unique_keys(data: dict) -> None:
    """upsert 키 중복 검사: 한 파일 안에 같은 키가 두 번 있으면 어느 쪽을 넣을지 정할 수 없다."""
    for table, spec in TABLES.items():
        key_cols = ["item_seq" if c == "drug_id" else c for c in spec["key"]]
        seen = set()
        for row in data[table]:
            k = tuple(row[c] for c in key_cols)
            if k in seen:
                raise ValueError(f"[{table}] 키 중복 {dict(zip(key_cols, k, strict=True))}")
            seen.add(k)


def build(path: Path) -> dict:
    """엑셀 → 테이블별 dict 목록. drug_id 대신 item_seq를 들고 있다."""
    wb = load_workbook(path, read_only=True, data_only=True)
    raw = {name: read_sheet(wb, name) for name in ["원문", "증상", "복용법", "부작용", "처치방법"]}
    wb.close()

    require_columns(
        "원문",
        raw["원문"],
        [
            "품목코드",
            "제품명",
            "업체명",
            "운전주의 분류(엄격)",
            "운전주의 분류(넓게)",
            "낱알 이미지",
            "수정일",
            *TEXT_COLUMNS,
        ],
    )
    require_columns("증상", raw["증상"], ["품목코드", "증상 태그(품목)", *SYMPTOM_COLUMNS])
    require_columns("복용법", raw["복용법"], ["품목코드", "구분", *DOSAGE_COLUMNS])
    require_columns("부작용", raw["부작용"], ["품목코드", *SIDE_EFFECT_COLUMNS])
    require_columns("처치방법", raw["처치방법"], ["품목코드", "출처", *ACTION_COLUMNS])

    drugs, texts, updated = build_drugs_and_texts(raw["원문"], build_symptom_tags(raw["증상"]))
    data: dict = {
        "drugs": drugs,
        "drug_texts": texts,
        "drug_symptoms": build_seq_sheet("증상", raw["증상"], SYMPTOM_COLUMNS, updated),
        "drug_dosages": build_dosages(raw["복용법"], updated),
        "drug_side_effects": build_seq_sheet("부작용", raw["부작용"], SIDE_EFFECT_COLUMNS, updated),
        "drug_actions": build_actions(raw["처치방법"], updated),
    }
    check_unique_keys(data)
    data["sheet_rows"] = {k: len(v) for k, v in raw.items()}
    return data


# ---------------------------------------------------------------------------
# DB 적재 (upsert)
# ---------------------------------------------------------------------------

# 테이블별 upsert 설정
#   key          : UNIQUE 제약과 같은 컬럼. 이 키로 "같은 행"을 찾는다
#   insert_only  : 새 행일 때만 넣는 값 (SQL 식). 기존 행은 건드리지 않는다
#   on_change    : 값이 달라진 행에만 추가로 바꾸는 값 (SQL 식)
# 나머지 컬럼(build()가 만든 dict의 키)은 모두 "파일 값으로 맞추는" 데이터 컬럼이다.
TABLES: dict[str, dict[str, Any]] = {
    "drugs": {
        "key": ["item_seq"],
        "insert_only": {"created_at": "now()", "updated_at": "now()"},
        "on_change": {"updated_at": "now()"},
    },
    "drug_texts": {
        "key": ["drug_id", "section", "source"],
        "insert_only": {"created_at": "now()", "updated_at": "now()"},
        "on_change": {"updated_at": "now()"},
    },
    "drug_symptoms": {
        "key": ["drug_id", "seq"],
        "insert_only": {"created_at": "now()"},
        "on_change": {},
    },
    "drug_dosages": {
        "key": ["drug_id", "seq"],
        "insert_only": {"created_at": "now()", "extracted_by": f"'{ExtractedBy.RULE}'", "verified": "FALSE"},
        "on_change": {"verified": "FALSE"},  # 내용이 바뀌면 검수 표시를 되돌린다
    },
    "drug_side_effects": {
        "key": ["drug_id", "seq"],
        "insert_only": {"created_at": "now()", "extracted_by": f"'{ExtractedBy.RULE}'", "verified": "FALSE"},
        "on_change": {"verified": "FALSE"},
    },
    "drug_actions": {
        "key": ["drug_id", "seq"],
        "insert_only": {"created_at": "now()", "extracted_by": f"'{ExtractedBy.RULE}'", "verified": "FALSE"},
        "on_change": {"verified": "FALSE"},
    },
}
CHILD_TABLES = [t for t in TABLES if t != "drugs"]

# 사라진 행을 찾을 때 키 배열의 PostgreSQL 타입
KEY_PG_TYPES = {"drug_id": "bigint", "seq": "int", "section": "text", "source": "text"}

EXAMPLES = 3  # 수정·삭제 예시로 보여 줄 행 수


class ValidationFailedError(Exception):
    pass


class PreviewRollbackError(Exception):
    """--preview: 끝까지 실행한 뒤 일부러 취소한다."""


def to_db(v):
    """asyncpg에 넘길 값: enum → 문자열, 목록 → JSON 문자열(jsonb)."""
    if isinstance(v, StrEnum):
        return v.value
    if isinstance(v, (list, dict)):
        return json.dumps(v, ensure_ascii=False)
    return v


async def upsert(conn, table: str, rows: list[dict]) -> dict:
    """rows를 table에 upsert하고 {inserted, updated, unchanged, updated_keys}를 돌려준다.

    값이 하나도 다르지 않은 행은 WHERE ... IS DISTINCT FROM 에 걸려 UPDATE되지 않는다.
    RETURNING은 실제로 INSERT/UPDATE된 행만 돌려주고, xmax = 0 이면 새로 들어간 행이다.
    """
    spec = TABLES[table]
    key = spec["key"]
    cols = list(rows[0].keys())  # key + 데이터 컬럼
    data_cols = [c for c in cols if c not in key]
    extra_cols = list(spec["insert_only"])

    set_sql = ", ".join(
        [f"{c} = EXCLUDED.{c}" for c in data_cols] + [f"{c} = {e}" for c, e in spec["on_change"].items()]
    )
    diff_sql = (
        f"({', '.join('t.' + c for c in data_cols)}) IS DISTINCT FROM ({', '.join('EXCLUDED.' + c for c in data_cols)})"
    )
    head = f"INSERT INTO {table} AS t ({', '.join(cols + extra_cols)}) VALUES "
    tail = (
        f" ON CONFLICT ({', '.join(key)}) DO UPDATE SET {set_sql} WHERE {diff_sql}"
        f" RETURNING (t.xmax = 0) AS inserted, {', '.join('t.' + c for c in key)}"
    )
    extra_sql = "".join(f", {e}" for e in spec["insert_only"].values())

    per_batch = min(BATCH_SIZE, PG_MAX_PARAMS // len(cols))
    inserted = updated = 0
    updated_keys: list[dict] = []
    for start in range(0, len(rows), per_batch):
        batch = rows[start : start + per_batch]
        params, values_sql = [], []
        for row in batch:
            ph = []
            for c in cols:
                params.append(to_db(row[c]))
                ph.append(f"${len(params)}")
            values_sql.append(f"({', '.join(ph)}{extra_sql})")
        result = await conn.execute_query_dict(head + ", ".join(values_sql) + tail, params)
        for r in result:
            if r["inserted"]:
                inserted += 1
            else:
                updated += 1
                if len(updated_keys) < EXAMPLES:
                    updated_keys.append({c: r[c] for c in key})
    return {
        "inserted": inserted,
        "updated": updated,
        "unchanged": len(rows) - inserted - updated,
        "updated_keys": updated_keys,
    }


async def delete_missing(conn, table: str, rows: list[dict], drug_ids: list[int]) -> dict:
    """파일에 있는 품목 중, 파일에 없는 하위 행을 지운다."""
    key = TABLES[table]["key"]
    arrays = [[to_db(r[c]) for r in rows] for c in key]
    unnest = ", ".join(f"${i + 2}::{KEY_PG_TYPES[c]}[]" for i, c in enumerate(key))
    match = " AND ".join(f"k.{c} = x.{c}" for c in key)
    sql = (
        f"DELETE FROM {table} x WHERE x.drug_id = ANY($1::bigint[]) AND NOT EXISTS ("
        f"SELECT 1 FROM unnest({unnest}) AS k({', '.join(key)}) WHERE {match})"
        f" RETURNING {', '.join('x.' + c for c in key)}"
    )
    result = await conn.execute_query_dict(sql, [drug_ids, *arrays])
    return {"deleted": len(result), "deleted_keys": [dict(r) for r in result[:EXAMPLES]]}


async def load(data: dict, preview: bool = False) -> None:
    item_seqs = [d["item_seq"] for d in data["drugs"]]
    report = {}

    async with in_transaction() as conn:
        # 1) drugs: item_seq 기준 upsert (id 유지)
        t = time.perf_counter()
        report["drugs"] = await upsert(conn, "drugs", data["drugs"])
        rows = await conn.execute_query_dict(
            "SELECT item_seq, id FROM drugs WHERE item_seq = ANY($1::text[])", [item_seqs]
        )
        id_map = {r["item_seq"]: r["id"] for r in rows}
        seq_of = {v: k for k, v in id_map.items()}  # 예시 출력용 drug_id → item_seq
        report["drugs"]["deleted"] = 0
        print(f"drugs 완료 ({time.perf_counter() - t:.1f}s)")

        # 2) 하위 테이블: 키 기준 upsert → 파일에서 사라진 행 삭제
        drug_ids = list(id_map.values())
        for table in CHILD_TABLES:
            t = time.perf_counter()
            rows = []
            for row in data[table]:
                row = dict(row)
                row = {"drug_id": id_map[row.pop("item_seq")], **row}
                rows.append(row)
            report[table] = await upsert(conn, table, rows)
            report[table].update(await delete_missing(conn, table, rows, drug_ids))
            print(f"{table} 완료 ({time.perf_counter() - t:.1f}s)")

        print_report(report, seq_of)

        # 3) 파일에 없는 품목: 지우지 않고 알리기만 한다
        n = (
            await conn.execute_query_dict(
                "SELECT count(*) AS n FROM drugs WHERE NOT (item_seq = ANY($1::text[]))", [item_seqs]
            )
        )[0]["n"]
        if n:
            print(f"\n참고: 파일에 없는 품목 {n:,}개가 DB에 있습니다 (지우지 않음).")

        # 4) 검증: 실패하면 예외 → 트랜잭션 전체 취소
        await validate(conn, data, drug_ids)

        if preview:
            raise PreviewRollbackError


def print_report(report: dict, seq_of: dict) -> None:
    print(f"\n=== 변경 집계 ===\n{'테이블':<20}{'추가':>9}{'수정':>9}{'그대로':>9}{'삭제':>9}")
    for table, r in report.items():
        print(f"{table:<20}{r['inserted']:>9,}{r['updated']:>9,}{r['unchanged']:>9,}{r['deleted']:>9,}")

    def fmt(k):
        k = dict(k)
        if "drug_id" in k:
            k = {"item_seq": seq_of.get(k.pop("drug_id"), "?"), **k}
        return ", ".join(f"{a}={b}" for a, b in k.items())

    for table, r in report.items():
        if r["updated_keys"]:
            print(f"  {table} 수정 예시: " + " / ".join(fmt(k) for k in r["updated_keys"]))
        if r.get("deleted_keys"):
            print(f"  {table} 삭제 예시: " + " / ".join(fmt(k) for k in r["deleted_keys"]))


async def validate_sections(conn, data: dict, drug_ids: list[int]) -> list[str]:
    """원문 섹션별 품목 수를 파일과 비교한다."""
    print("\n원문 섹션별 품목 수")
    rows = await conn.execute_query_dict(
        "SELECT section, count(*) AS n FROM drug_texts WHERE drug_id = ANY($1::bigint[]) GROUP BY section",
        [drug_ids],
    )
    by_section = {r["section"]: r["n"] for r in rows}
    exp_section: defaultdict[str, int] = defaultdict(int)
    for t in data["drug_texts"]:
        exp_section[t["section"].value] += 1
    errors = []
    for s in TextSection:
        mark = "" if by_section.get(s.value, 0) == exp_section[s.value] else "  <-- 불일치"
        print(f"  {s.value:<12}{by_section.get(s.value, 0):>8,}{mark}")
        if mark:
            errors.append(f"drug_texts {s.value} 불일치")
    return errors


async def validate(conn, data: dict, drug_ids: list[int]) -> None:
    print("\n=== 검증 ===")
    errors: list[str] = []

    async def count(sql):
        return (await conn.execute_query_dict(sql, [drug_ids]))[0]["n"]

    expected = {table: len(data[table]) for table in TABLES}
    actual = {"drugs": await count("SELECT count(*) AS n FROM drugs WHERE id = ANY($1::bigint[])")}
    for table in CHILD_TABLES:
        actual[table] = await count(f"SELECT count(*) AS n FROM {table} WHERE drug_id = ANY($1::bigint[])")

    print(f"{'테이블':<20}{'기대':>10}{'DB':>10}")
    for table in expected:
        mark = "" if expected[table] == actual[table] else "  <-- 불일치"
        print(f"{table:<20}{expected[table]:>10,}{actual[table]:>10,}{mark}")
        if mark:
            errors.append(f"{table} 행 수 불일치")

    errors += await validate_sections(conn, data, drug_ids)

    # 필수 값 확인 (NOT NULL은 DB가 막지만 빈 문자열은 못 막음)
    checks = {
        "drugs.item_name 빈 값": "SELECT count(*) AS n FROM drugs WHERE id = ANY($1::bigint[]) AND btrim(item_name) = ''",
        "drugs.item_name_normalized 빈 값": "SELECT count(*) AS n FROM drugs WHERE id = ANY($1::bigint[]) AND item_name_normalized = ''",
        "drug_texts.raw_text 빈 값": "SELECT count(*) AS n FROM drug_texts WHERE drug_id = ANY($1::bigint[]) AND btrim(raw_text) = ''",
        "drugs.dw_code_strict NULL": "SELECT count(*) AS n FROM drugs WHERE id = ANY($1::bigint[]) AND dw_code_strict IS NULL",
        # 분류가 있는데 상태가 미분석이면 상태 채우기가 빠진 것
        "drugs.driving_check_status 미분석": "SELECT count(*) AS n FROM drugs WHERE id = ANY($1::bigint[])"
        " AND driving_check_status = 'NOT_ANALYZED'",
    }
    print("\n필수 값 확인")
    for label, sql in checks.items():
        n = await count(sql)
        print(f"  {label}: {n}")
        if n:
            errors.append(label)

    if errors:
        raise ValidationFailedError(", ".join(errors))
    print("\n검증 통과")


def print_summary(data: dict) -> None:
    print("=== 엑셀 → 변환 결과 ===")
    for sheet, n in data["sheet_rows"].items():
        print(f"  시트 {sheet}: {n:,}행")
    for table in TABLES:
        print(f"  {table}: {len(data[table]):,}행")
    print()


async def main() -> None:
    parser = argparse.ArgumentParser(description="e약은요 초안 데이터 적재 (item_seq 기준 upsert)")
    parser.add_argument("--file", required=True, type=Path, help="e약은요_항목별정리.xlsx 경로")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="DB에 접속하지 않고 변환·검사만")
    mode.add_argument("--preview", action="store_true", help="DB에 적용해 변경 집계·검증까지 본 뒤 전부 취소")
    args = parser.parse_args()

    path = args.file.expanduser()
    if not path.exists():
        sys.exit(f"파일이 없습니다: {path}")

    t = time.perf_counter()
    data = build(path)
    print(f"엑셀 읽기·변환 {time.perf_counter() - t:.1f}s")
    print_summary(data)
    if args.dry_run:
        print("--dry-run: DB에는 쓰지 않았습니다.")
        return

    await Tortoise.init(config=TORTOISE_ORM)
    try:
        await load(data, preview=args.preview)
    except PreviewRollbackError:
        print("\n--preview: 위 내용은 적용하지 않고 취소했습니다.")
        return
    except ValidationFailedError as e:
        sys.exit(f"\n검증 실패로 전체 취소(rollback): {e}")
    except IntegrityError as e:
        # 예: 파일에서 사라진 행을 guide_sources 등 다른 테이블이 근거로 참조하고 있음
        sys.exit(f"\n다른 테이블이 참조 중인 행을 지우거나 바꾸려 해서 전체 취소(rollback)했습니다.\n{e}")
    finally:
        await Tortoise.close_connections()
    print(f"\n완료 (총 {time.perf_counter() - t:.1f}s)")


if __name__ == "__main__":
    asyncio.run(main())
