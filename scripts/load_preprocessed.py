"""새봄 님 전처리 결과(preprocessing/out, PillCare_Context_Preprocessing 형식)를 의약품 테이블에 한 형식으로 적재한다.

실행 (프로젝트 맨 위 폴더에서):
    uv run python scripts/load_preprocessed.py --dir ~/Downloads/preprocessing --dir ~/Downloads/preprocessing\\ 2 --dry-run
    uv run python scripts/load_preprocessed.py --dir ... --preview   # DB에 적용해 보고 집계만 본 뒤 취소
    uv run python scripts/load_preprocessed.py --dir ...             # 실제 적재

- --dir는 out/ 폴더를 가진 폴더다. 드라이브 zip이 두 개로 나뉘어 묶음 파일이 흩어져 있으면 둘 다 준다.
- 파일에 있는 약은 모두 같은 방식으로 다시 채운다 (예전에 e약은요·허가정보 등 다른 형식으로 넣은 약 포함).

테이블별 동작
- drugs: item_seq 기준 upsert. id는 바뀌지 않는다 (처방 기록이 참조). 파일에 없는 약은 지우지 않는다.
  쉬운 요약(easy_summary)이 비어 있으면 e약은요 효능 문장으로 채운다 (e약은요는 보조 자료로 남김).
  운전주의 코드(dw_code_*)는 08 시트의 운전주의·졸음·어지러움 Y/N에서 만든다.
- drug_texts: 출처 MFDS_DETAIL 행을 지우고 01_원문(긴 원문은 14_긴원문으로 이어 붙임)으로 다시 넣는다.
  주의사항은 'N. 제목' 줄로 나눠 경고·상호작용·부작용(이상반응)·주의사항 섹션에 넣는다. e약은요 행은 그대로 둔다.
- drug_dosages·drug_ingredients·drug_symptoms·drug_side_effects·drug_actions: 파일의 약이면 지우고 다시 넣는다.
- drug_driving_warnings: 파일의 약이면 지운다. 근거 문장 위치가 원문 기준이라, 앱이 필요할 때 새 원문에서 다시 찾는다.
- drug_safety_flags: 08 시트 Y/N을 다시 넣는다 (scripts/load_safety_flags.py와 같은 결과).
- 06~08에서 LLM이 뽑은 값은 extracted_by=MODEL, verified=False. 07의 검토상태 '수정완료' 행만 MANUAL·verified.
- 전체가 한 트랜잭션이다. 중간에 실패하거나 마지막 검증에서 행 수가 맞지 않으면 전부 취소된다.

데이터 파일은 git에 올리지 않는다. 경로는 인자로 받는다.
"""

import argparse
import asyncio
import csv
import json
import re
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterator
from datetime import date
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # scripts/에서 실행해도 app 패키지를 찾도록

from tortoise import Tortoise  # noqa: E402
from tortoise.transactions import in_transaction  # noqa: E402

from app.core.db.databases import TORTOISE_ORM  # noqa: E402
from app.models.drugs import (  # noqa: E402
    DosageKind,
    DrivingCheckStatus,
    DrivingCode,
    ExtractedBy,
    TextSection,
    TextSource,
)
from scripts.load_safety_flags import SOURCE_NAME as FLAG_SOURCE_NAME  # noqa: E402

csv.field_size_limit(sys.maxsize)  # 주의사항 원문 칸이 기본 한도(128KB)보다 긴 약이 있음

PG_MAX_PARAMS = 32767  # asyncpg 한 쿼리 인자 한도
LIST_SEP = " | "  # 목록형 열 구분자 (README: 항목 안에 쉼표가 있을 수 있음)
SHEETS = [
    "01_원문.csv",
    "02_제품정보.csv",
    "03_업체정보.csv",
    "04_주성분.csv",
    "05_성분함량.csv",
    "06_효능효과.csv",
    "07_용법용량.csv",
    "08_주의사항.csv",
    "09_성상.csv",
    "14_긴원문.csv",
]
CHILD_TABLES = ["drug_dosages", "drug_ingredients", "drug_symptoms", "drug_side_effects", "drug_actions"]
FLAG_COLUMNS = {
    "운전주의": "drive_caution",
    "졸음": "drowsiness",
    "어지러움": "dizziness",
    "음주주의": "alcohol_caution",
}
YN = {"Y": True, "N": False, "": None}

# 주의사항 'N. 제목' → 섹션. 위에서부터 먼저 맞는 것. 나머지는 CAUTION
_HEADER = re.compile(r"(?m)^[ \t]*(\d{1,2})\.[ \t]*(\S[^\n]*)$")
_TITLE_SECTION = [
    (re.compile(r"경고"), TextSection.WARNING),
    (re.compile(r"상호\s*작용"), TextSection.INTERACTION),
    (re.compile(r"이상\s*반응|부작용"), TextSection.SIDE_EFFECT),
]
# 08 목록형 열 → drug_actions (section, action_type, 대상 칸인지 조치 칸인지, 조치 문구)
ACTION_COLUMNS = [
    ("금기", TextSection.CAUTION, "금기", "target", "투여하지 말 것"),
    ("연령조건", TextSection.CAUTION, "연령조건", "target", "연령에 따른 주의"),
    ("질환조건", TextSection.CAUTION, "질환조건", "target", "질환에 따른 주의"),
    ("병용주의", TextSection.INTERACTION, "병용주의", "target", "함께 쓸 때 주의"),
    ("처치방법", TextSection.CAUTION, "처치", "action", None),
]


class ValidationFailedError(Exception):
    pass


class PreviewRollbackError(Exception):
    pass


# ---------------------------------------------------------------------------
# 값 변환
# ---------------------------------------------------------------------------


def clean(v: str | None) -> str | None:
    if v is None:
        return None
    v = v.strip()
    return v or None


def cut(v: str | None, n: int) -> str | None:
    """CharField 길이에 맞춰 자른다 (자른 원래 값은 원문·다른 칸에 남아 있음)."""
    v = clean(v)
    return v[:n] if v else v


def to_int(v: str | None, limit: int = 32767) -> int | None:
    """'24', '24시간', '3.0' → 정수. 숫자 하나로 읽을 수 없거나 범위를 넘으면 None."""
    v = clean(v)
    if v is None:
        return None
    m = re.fullmatch(r"(\d+)(?:\.0+)?\s*(?:시간|회|개월)?", v)
    if not m:
        return None
    n = int(m.group(1))
    return n if n <= limit else None


def to_decimal(v: str | None, places: str = "0.0001", max_digits: int = 10) -> Decimal | None:
    """숫자 하나면 Decimal, 아니면 None (원문은 *_raw 칸에 남김)."""
    v = clean(v)
    if v is None or not re.fullmatch(r"\d+(?:\.\d+)?", v.replace(",", "")):
        return None
    try:
        d = Decimal(v.replace(",", "")).quantize(Decimal(places))
    except InvalidOperation:
        return None
    integer_digits = max_digits - len(places.split(".")[1])
    return d if len(str(int(d))) <= integer_digits else None


def to_date(v: str | None) -> date | None:
    v = clean(v)
    if v is None:
        return None
    if re.fullmatch(r"\d{8}", v):
        return date(int(v[:4]), int(v[4:6]), int(v[6:]))
    return date.fromisoformat(v[:10])


def split_list(v: str | None) -> list[str]:
    return list(dict.fromkeys(x.strip() for x in (v or "").split(LIST_SEP) if x.strip()))


def normalize_name(name: str) -> str:
    """scripts/load_e_yak.py와 같은 규칙: 전각→반각(NFKC), 공백 제거, 영문 소문자."""
    return "".join(unicodedata.normalize("NFKC", name).split()).lower()


def split_precautions(text: str) -> list[tuple[TextSection, str]]:
    """주의사항 원문을 'N. 제목' 줄로 나눠 섹션별로 모은다.

    경고·상호작용·부작용 블록은 제목 줄을 빼고(섹션 이름이 같은 뜻) 본문만, 주의사항 블록은 제목 줄을 남긴다.
    제목 줄이 없으면 통째로 주의사항.
    """
    heads = list(_HEADER.finditer(text))
    if not heads:
        return [(TextSection.CAUTION, text.strip())]
    blocks: dict[TextSection, list[str]] = defaultdict(list)
    lead = text[: heads[0].start()].strip()
    if lead:
        blocks[TextSection.CAUTION].append(lead)
    for i, h in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        title = h.group(2)
        section = next((s for p, s in _TITLE_SECTION if p.search(title)), TextSection.CAUTION)
        body = text[h.end() : end].strip()
        chunk = body if section != TextSection.CAUTION else f"{title}\n{body}".strip()
        if chunk:
            blocks[section].append(chunk)
    return [(s, "\n".join(parts)) for s, parts in blocks.items()]


def driving_code(flags: dict[str, bool | None]) -> tuple[DrivingCode | None, DrivingCheckStatus]:
    """운전주의 → DW-01, 졸음 → DW-02, 어지러움 → DW-03, 셋 다 N → DW-04. Y 없이 빈 값이 있으면 미분석."""
    for field, code in (("drive_caution", "DW-01"), ("drowsiness", "DW-02"), ("dizziness", "DW-03")):
        if flags[field] is True:
            return DrivingCode(code), DrivingCheckStatus.WARNING_FOUND
    if all(flags[f] is False for f in ("drive_caution", "drowsiness", "dizziness")):
        return DrivingCode.DW_04, DrivingCheckStatus.NO_WARNING_TEXT
    return None, DrivingCheckStatus.NOT_ANALYZED


# ---------------------------------------------------------------------------
# 파일 읽기
# ---------------------------------------------------------------------------


def find_chunks(dirs: list[Path]) -> dict[str, dict[str, Path]]:
    """{chunk 이름: {시트 파일 이름: 경로}}. 같은 묶음의 같은 시트가 두 군데 있으면 멈춘다."""
    chunks: dict[str, dict[str, Path]] = defaultdict(dict)
    for d in dirs:
        for f in sorted(d.expanduser().glob("out/chunk_*/*.csv")):
            name = unicodedata.normalize("NFC", f.name)  # macOS 파일 이름은 한글 자모가 나뉜(NFD) 형태일 수 있음
            if name not in SHEETS:
                continue
            if name in chunks[f.parent.name]:
                raise SystemExit(f"{f.parent.name}/{name}이 두 군데 있어요")
            chunks[f.parent.name][name] = f
    for name, files in chunks.items():
        missing = set(SHEETS) - set(files)
        if missing:
            raise SystemExit(f"{name}에 없는 시트: {sorted(missing)}")
    return dict(sorted(chunks.items()))


def read_sheet(path: Path) -> Iterator[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        yield from csv.DictReader(fh)


def read_chunk(chunk: str, files: dict[str, Path]) -> tuple[dict[str, dict[str, list[dict[str, str]]]], dict[str, str]]:
    """묶음 하나 → ({시트: {item_seq: [행]}}, {item_seq: 14_긴원문을 이어 붙인 주의사항})."""
    by: dict[str, dict[str, list[dict[str, str]]]] = {name: defaultdict(list) for name in SHEETS}
    for name, path in files.items():
        for r in read_sheet(path):
            by[name][r["item_seq"].strip()].append(r)
    long_text: dict[str, str] = {}
    for seq, parts in by["14_긴원문.csv"].items():
        parts.sort(key=lambda r: int(r["분할번호"]))
        if len(parts) != int(parts[0]["전체분할수"]) or parts[0]["원본필드"] != "precautions":
            raise SystemExit(f"{chunk} {seq}: 긴원문 조각이 맞지 않아요")
        long_text[seq] = "".join(p["원문"] for p in parts)
    return by, long_text


def read_flags(seq: str, caution: dict[str, str]) -> dict[str, bool | None]:
    flags: dict[str, bool | None] = {}
    for col, field in FLAG_COLUMNS.items():
        v = (caution[col] or "").strip().upper()
        if v not in YN:
            raise SystemExit(f"{seq} {col} 값이 Y/N이 아니에요: {caution[col]!r}")
        flags[field] = YN[v]
    return flags


def drug_row(seq: str, sheets: dict[str, Any], flags: dict[str, bool | None]) -> dict[str, Any]:
    raw, prod, comp, shape = sheets["01"], sheets["02"], sheets["03"], sheets["09"]
    mains = sheets["04"]
    names = [clean(m["성분명_수정"]) or clean(m["성분명_자동추출"]) for m in mains]
    code, status = driving_code(flags)
    upd = to_date(prod["변경일"])
    return {
        "item_seq": seq,
        "item_name": raw["item_name"].strip(),
        "item_name_normalized": normalize_name(raw["item_name"]),
        "entp_name": cut(clean(comp["허가업체_수정"]) or comp["허가업체_자동정제"], 100),
        "bizrno": cut(comp["사업자번호"], 10),
        "ingredient_code": cut(mains[0]["성분코드"], 20) if mains else None,
        "ingredient_name": cut(LIST_SEP.join(n for n in names if n), 300),
        "dosage_form": cut(clean(shape["제형_수정"]) or shape["제형_자동추출"], 50),
        "pill_shape": cut(clean(shape["모양_수정"]) or shape["모양_자동추출"], 50),
        "pill_color": cut(clean(shape["외형색상_수정"]) or shape["색상_자동추출"], 50),
        "is_prescription": {"전문의약품": True, "일반의약품": False}.get(prod["의약품구분"]),
        "cancel_status": cut(prod["허가상태"], 20),
        "change_date": upd,
        "dw_code_strict": code,
        "dw_code_broad": code,
        "driving_check_status": status,
        "source_updated_at": upd,
    }


def text_rows(seq: str, raw: dict[str, str], long_text: str | None, upd: date | None) -> list[dict[str, Any]]:
    texts = [(TextSection.EFFICACY, clean(raw["efficacy"])), (TextSection.DOSAGE, clean(raw["dosage"]))]
    precautions = long_text or clean(raw["precautions"])
    if precautions:
        texts += split_precautions(precautions)
    return [
        {"item_seq": seq, "section": section, "raw_text": text, "source_updated_at": upd}
        for section, text in texts
        if text
    ]


def dosage_rows(seq: str, rows: list[dict[str, str]], upd: date | None) -> list[dict[str, Any]]:
    """07 용법용량: 대상마다 한 행. 숫자로 읽을 수 없는 용량·횟수는 None, 원문은 dose_raw·source_text에."""
    out = []
    for i, d in enumerate(rows, 1):
        fixed = d["검토상태"].strip() == "수정완료"
        dose = " ~ ".join(v for v in (clean(d["1회용량_최소"]), clean(d["1회용량_최대"])) if v)
        cond = clean(d["질환별조건"])
        out.append(
            {
                "item_seq": seq,
                "seq": i,
                "kind": DosageKind.RULE,
                "target_text": cut(d["대상"], 100),
                "age_min_months": to_int(d["연령_최소"]),
                "age_max_months": to_int(d["연령_최대"]),
                "condition_text": None if cond == "없음" else cond,
                "dose_min": to_decimal(d["1회용량_최소"]),
                "dose_max": to_decimal(d["1회용량_최대"]),
                "dose_unit": cut(d["용량단위"], 20),
                "dose_raw": cut(f"{dose} {d['용량단위'].strip()}" if dose else None, 100),
                "times_min": to_int(d["1일횟수_최소"]),
                "times_max": to_int(d["1일횟수_최대"]),
                "daily_max_raw": cut(d["1일최대용량"], 100),
                "min_interval_hours": to_int(d["복용간격"]),
                "timing": cut(d["식사조건"], 100),
                "route": cut(d["투여경로"], 30),
                "adjustment_text": clean(d["투여조건"]),
                "source_text": clean(d["용법용량_원문"]),
                "extracted_by": ExtractedBy.MANUAL if fixed else ExtractedBy.MODEL,
                "verified": fixed,
                "source_updated_at": upd,
            }
        )
    return out


def ingredient_rows(seq: str, rows: list[dict[str, str]], stats: Counter[str]) -> list[dict[str, Any]]:
    out = []
    for c in rows:
        name = cut(c["성분명"], 200)
        if not name:
            stats["성분명 없는 함량 행 (건너뜀)"] += 1
            continue
        out.append(
            {
                "item_seq": seq,
                "ingredient_code": None,
                "ingredient_name": name,
                "amount": to_decimal(c["함량"], "0.001", 10),
                "unit": cut(c["단위_표준"] or c["단위_원문"], 10),
            }
        )
    return out


def symptom_rows(seq: str, eff: dict[str, str]) -> list[dict[str, Any]]:
    terms = [(col, term) for col in ("질환", "증상") for term in split_list(eff[col])]
    return [
        {
            "item_seq": seq,
            "seq": i,
            "raw_term": term[:100],
            "category": col,
            "standard_term": term[:50],
            "easy_term": term[:100],
            "confidence": "MODEL",
        }
        for i, (col, term) in enumerate(terms, 1)
    ]


def side_effect_rows(seq: str, caution: dict[str, str]) -> list[dict[str, Any]]:
    return [
        {
            "item_seq": seq,
            "seq": i,
            "kind": "부작용",
            "effect": term[:100],
            "extracted_by": ExtractedBy.MODEL,
            "verified": False,
        }
        for i, term in enumerate(split_list(caution["부작용"]), 1)
    ]


def action_rows(seq: str, caution: dict[str, str]) -> list[dict[str, Any]]:
    items = [
        (section, action_type, slot, action, term)
        for col, section, action_type, slot, action in ACTION_COLUMNS
        for term in split_list(caution[col])
    ]
    return [
        {
            "item_seq": seq,
            "seq": i,
            "section": section,
            "target": term if slot == "target" else None,
            "action": term if slot == "action" else action,
            "action_type": action_type,
            "extracted_by": ExtractedBy.MODEL,
            "verified": False,
        }
        for i, (section, action_type, slot, action, term) in enumerate(items, 1)
    ]


def build(dirs: list[Path]) -> dict[str, Any]:
    chunks = find_chunks(dirs)
    if not chunks:
        raise SystemExit("out/chunk_*/ 폴더를 찾지 못했어요. --dir에 out/ 폴더를 가진 폴더를 주세요")
    data: dict[str, Any] = {t: [] for t in ["drugs", "drug_texts", "flags", *CHILD_TABLES]}
    stats: Counter[str] = Counter()

    for chunk, files in chunks.items():
        by, long_text = read_chunk(chunk, files)
        for seq, (raw,) in by["01_원문.csv"].items():
            one = {key[:2]: rows[seq] for key, rows in by.items()}
            # 04·05·07 시트는 약 하나에 여러 행(list), 나머지는 한 행(dict)
            sheets: dict[str, Any] = {k: (v if k in ("04", "05", "07") else v[0]) for k, v in one.items() if k != "14"}
            flags = read_flags(seq, sheets["08"])
            drug = drug_row(seq, sheets, flags)
            upd = drug["source_updated_at"]
            data["flags"].append({"item_seq": seq, **flags})
            data["drugs"].append(drug)
            data["drug_texts"] += text_rows(seq, raw, long_text.get(seq), upd)
            data["drug_dosages"] += dosage_rows(seq, sheets["07"], upd)
            data["drug_ingredients"] += ingredient_rows(seq, sheets["05"], stats)
            data["drug_symptoms"] += symptom_rows(seq, sheets["06"])
            data["drug_side_effects"] += side_effect_rows(seq, sheets["08"])
            data["drug_actions"] += action_rows(seq, sheets["08"])
        print(f"{chunk} 읽음 (누적 약 {len(data['drugs']):,}개)", end="\r")
    print()
    dup = [s for s, n in Counter(d["item_seq"] for d in data["drugs"]).items() if n > 1]
    if dup:
        raise SystemExit(f"두 묶음에 있는 item_seq: {dup[:5]}")
    data["stats"] = stats
    return data


def print_summary(data: dict[str, Any]) -> None:
    print("=== 파일 → 변환 결과 ===")
    for table in ["drugs", "drug_texts", *CHILD_TABLES, "flags"]:
        print(f"  {table}: {len(data[table]):,}행")
    print("  원문 섹션:", dict(Counter(t["section"].value for t in data["drug_texts"])))
    print("  운전주의 코드:", dict(Counter(str(d["dw_code_broad"]) for d in data["drugs"])))
    for k, v in data["stats"].items():
        print(f"  {k}: {v:,}")


# ---------------------------------------------------------------------------
# DB 적재
# ---------------------------------------------------------------------------


def to_db(v: Any) -> Any:
    if isinstance(v, StrEnum):
        return v.value
    if isinstance(v, (list, dict)):
        return json.dumps(v, ensure_ascii=False)
    return v


async def insert_rows(conn: Any, table: str, rows: list[dict[str, Any]], extra: dict[str, str]) -> None:
    """rows를 table에 나눠 넣는다. extra는 모든 행에 같은 SQL 식으로 넣을 칸 (예: created_at = now())."""
    if not rows:
        return
    cols = list(rows[0].keys())
    extra_sql = "".join(f", {e}" for e in extra.values())
    head = f"INSERT INTO {table} ({', '.join(cols + list(extra))}) VALUES "
    per_batch = PG_MAX_PARAMS // len(cols)
    for start in range(0, len(rows), per_batch):
        params: list[Any] = []
        values = []
        for row in rows[start : start + per_batch]:
            ph = []
            for c in cols:
                params.append(to_db(row[c]))
                ph.append(f"${len(params)}")
            values.append(f"({', '.join(ph)}{extra_sql})")
        await conn.execute_query(head + ", ".join(values), params)


async def upsert_drugs(conn: Any, rows: list[dict[str, Any]]) -> dict[str, int]:
    cols = list(rows[0].keys())
    data_cols = [c for c in cols if c != "item_seq"]
    set_sql = ", ".join([f"{c} = EXCLUDED.{c}" for c in data_cols] + ["fetched_at = now()", "updated_at = now()"])
    head = f"INSERT INTO drugs ({', '.join(cols)}, fetched_at, created_at, updated_at) VALUES "
    tail = f" ON CONFLICT (item_seq) DO UPDATE SET {set_sql} RETURNING (xmax = 0) AS inserted"
    per_batch = PG_MAX_PARAMS // len(cols)
    inserted = 0
    for start in range(0, len(rows), per_batch):
        params: list[Any] = []
        values = []
        for row in rows[start : start + per_batch]:
            ph = []
            for c in cols:
                params.append(to_db(row[c]))
                ph.append(f"${len(params)}")
            values.append(f"({', '.join(ph)}, now(), now(), now())")
        result = await conn.execute_query_dict(head + ", ".join(values) + tail, params)
        inserted += sum(1 for r in result if r["inserted"])
    return {"inserted": inserted, "updated": len(rows) - inserted}


async def count(conn: Any, sql: str, *params: Any) -> int:
    return (await conn.execute_query_dict(sql, list(params)))[0]["n"]


async def load(data: dict[str, Any], preview: bool) -> None:
    await Tortoise.init(config=TORTOISE_ORM)
    try:
        async with in_transaction() as conn:
            t = time.perf_counter()
            before = await count(conn, "SELECT count(*) AS n FROM drugs")
            report = await upsert_drugs(conn, data["drugs"])
            print(f"drugs: 추가 {report['inserted']:,}, 수정 {report['updated']:,} ({time.perf_counter() - t:.0f}s)")

            seqs = [d["item_seq"] for d in data["drugs"]]
            rows = await conn.execute_query_dict(
                "SELECT item_seq, id FROM drugs WHERE item_seq = ANY($1::text[])", [seqs]
            )
            id_of = {r["item_seq"]: r["id"] for r in rows}
            ids = list(id_of.values())

            # 파일의 약은 예전 형식 행을 지우고 새로 넣는다 (e약은요 원문은 보조로 남김)
            deleted = {}
            for table, where in [
                ("drug_texts", f"source = '{TextSource.MFDS_DETAIL.value}'"),
                ("drug_driving_warnings", "TRUE"),
                *[(table, "TRUE") for table in CHILD_TABLES],
            ]:
                result = await conn.execute_query_dict(
                    f"WITH d AS (DELETE FROM {table} WHERE drug_id = ANY($1::bigint[]) AND {where} RETURNING 1) "
                    "SELECT count(*) AS n FROM d",
                    [ids],
                )
                deleted[table] = result[0]["n"]

            def with_ids(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
                out = []
                for r in rows:
                    r = dict(r)
                    out.append({"drug_id": id_of[r.pop("item_seq")], **r})
                return out

            now = {"created_at": "now()"}
            texts = [{**r, "source": TextSource.MFDS_DETAIL} for r in data["drug_texts"]]
            await insert_rows(
                conn,
                "drug_texts",
                with_ids(texts),
                {"fetched_at": "now()", "created_at": "now()", "updated_at": "now()"},
            )
            for table in CHILD_TABLES:
                t = time.perf_counter()
                await insert_rows(conn, table, with_ids(data[table]), {} if table == "drug_ingredients" else now)
                print(f"{table}: 지움 {deleted[table]:,}, 넣음 {len(data[table]):,} ({time.perf_counter() - t:.0f}s)")
            print(f"drug_texts(MFDS_DETAIL): 지움 {deleted['drug_texts']:,}, 넣음 {len(texts):,}")
            print(f"drug_driving_warnings: 지움 {deleted['drug_driving_warnings']:,} (필요할 때 새 원문에서 다시 찾음)")

            # e약은요 효능 문장 → 비어 있는 쉬운 요약
            result = await conn.execute_query_dict(
                "WITH u AS (UPDATE drugs d SET easy_summary = t.raw_text FROM drug_texts t "
                "WHERE t.drug_id = d.id AND t.source = $1 AND t.section = $2 AND d.easy_summary IS NULL "
                "AND d.id = ANY($3::bigint[]) RETURNING 1) SELECT count(*) AS n FROM u",
                [TextSource.E_YAK_EUN_YO.value, TextSection.EFFICACY.value, ids],
            )
            print(f"쉬운 요약을 e약은요 효능 문장으로 채운 약: {result[0]['n']:,}")

            # 운전·졸음·어지러움·음주 플래그
            await conn.execute_query("DELETE FROM drug_safety_flags")
            await insert_rows(
                conn,
                "drug_safety_flags",
                [
                    {**f, "extracted_by": ExtractedBy.MODEL, "verified": False, "source_name": FLAG_SOURCE_NAME}
                    for f in data["flags"]
                ],
                {"loaded_at": "now()"},
            )

            await validate(conn, data, ids, before)
            if preview:
                raise PreviewRollbackError
    finally:
        await Tortoise.close_connections()


async def validate(conn: Any, data: dict[str, Any], ids: list[int], before: int) -> None:
    print("\n=== 검증 ===")
    errors = []
    checks = {
        "drugs": (len(data["drugs"]), "SELECT count(*) AS n FROM drugs WHERE id = ANY($1::bigint[])"),
        "drug_texts(MFDS_DETAIL)": (
            len(data["drug_texts"]),
            f"SELECT count(*) AS n FROM drug_texts WHERE drug_id = ANY($1::bigint[]) "
            f"AND source = '{TextSource.MFDS_DETAIL.value}'",
        ),
        **{t: (len(data[t]), f"SELECT count(*) AS n FROM {t} WHERE drug_id = ANY($1::bigint[])") for t in CHILD_TABLES},
    }
    for label, (expected, sql) in checks.items():
        actual = await count(conn, sql, ids)
        mark = "" if actual == expected else "  <-- 불일치"
        print(f"  {label:<26}{expected:>10,}{actual:>10,}{mark}")
        if mark:
            errors.append(label)
    flags = await count(conn, "SELECT count(*) AS n FROM drug_safety_flags")
    if flags != len(data["flags"]):
        errors.append("drug_safety_flags")
    after = await count(conn, "SELECT count(*) AS n FROM drugs")
    print(f"  drugs 전체: {before:,} → {after:,} (파일에 없는 약 {after - len(ids):,}개는 그대로)")
    dup = await count(
        conn,
        "SELECT count(*) AS n FROM (SELECT drug_id, section, source FROM drug_texts "
        "GROUP BY 1, 2, 3 HAVING count(*) > 1) x",
    )
    if dup:
        errors.append(f"drug_texts 중복 {dup}")
    if errors:
        raise ValidationFailedError(", ".join(errors))
    print("검증 통과")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--dir", action="append", required=True, type=Path, help="out/ 폴더를 가진 폴더 (여러 번 줄 수 있음)"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="DB 없이 읽기·변환·검사만")
    mode.add_argument("--preview", action="store_true", help="DB에 적용해 보고 집계만 본 뒤 취소")
    args = parser.parse_args()

    t = time.perf_counter()
    data = build(args.dir)
    print_summary(data)
    print(f"읽기·변환 {time.perf_counter() - t:.0f}s")
    if args.dry_run:
        print("--dry-run: DB에 넣지 않았어요")
        return
    try:
        asyncio.run(load(data, args.preview))
    except PreviewRollbackError:
        print("--preview: 전부 취소했어요")
        return
    print("적재 완료")


if __name__ == "__main__":
    main()
