"""e약은요 초안 데이터(e약은요_항목별정리.xlsx)를 의약품 테이블에 적재한다.

실행 (프로젝트 맨 위 폴더에서):
    uv run --with openpyxl python scripts/load_e_yak.py --file ~/Downloads/DB/e약은요_항목별정리.xlsx
    uv run --with openpyxl python scripts/load_e_yak.py --file ... --dry-run   # DB에 쓰지 않고 변환·검사만

동작
- 엑셀 5개 시트를 읽어 drugs, drug_texts, drug_symptoms, drug_dosages, drug_side_effects, drug_actions에 넣는다.
- 파일에 있는 품목을 먼저 지우고(하위 테이블은 ON DELETE CASCADE) 다시 넣는다 → 여러 번 돌려도 결과가 같다.
- 전체가 한 트랜잭션이다. 중간에 실패하거나 마지막 검증에서 행 수가 맞지 않으면 전부 취소된다.

엑셀 파일은 git에 올리지 않는다. 경로는 인자로 받는다.
"""

import argparse
import asyncio
import sys
import time
import unicodedata
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # scripts/에서 실행해도 app 패키지를 찾도록

from tortoise import Tortoise  # noqa: E402
from tortoise.transactions import in_transaction  # noqa: E402

from app.core.db.databases import TORTOISE_ORM  # noqa: E402
from app.models.drugs import (  # noqa: E402
    Confidence,
    DosageKind,
    DrivingCode,
    Drug,
    DrugAction,
    DrugDosage,
    DrugSideEffect,
    DrugSymptom,
    DrugText,
    TextSection,
    TextSource,
)

BATCH_SIZE = 2000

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
    "sentence_no", "age_min_months", "age_max_months", "times_min", "times_max",
    "times_max_limit", "min_interval_hours",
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
        out.append(dict(zip(header, r)))
    return out


def require_columns(sheet: str, rows: list[dict], columns) -> None:
    if not rows:
        raise ValueError(f"[{sheet}] 시트가 비어 있음")
    missing = [c for c in columns if c not in rows[0]]
    if missing:
        raise ValueError(f"[{sheet}] 시트에 열이 없음: {missing}")


def build(path: Path) -> dict:
    """엑셀 → 테이블별 dict 목록. drug_id 대신 item_seq를 들고 있다."""
    wb = load_workbook(path, read_only=True, data_only=True)
    raw = {name: read_sheet(wb, name) for name in ["원문", "증상", "복용법", "부작용", "처치방법"]}
    wb.close()

    require_columns("원문", raw["원문"], ["품목코드", "제품명", "업체명", "운전주의 분류(엄격)",
                                        "운전주의 분류(넓게)", "낱알 이미지", "수정일", *TEXT_COLUMNS])
    require_columns("증상", raw["증상"], ["품목코드", "증상 태그(품목)", *SYMPTOM_COLUMNS])
    require_columns("복용법", raw["복용법"], ["품목코드", "구분", *DOSAGE_COLUMNS])
    require_columns("부작용", raw["부작용"], ["품목코드", *SIDE_EFFECT_COLUMNS])
    require_columns("처치방법", raw["처치방법"], ["품목코드", "출처", *ACTION_COLUMNS])

    # 품목 단위 증상 태그 (증상 시트에 품목마다 같은 값이 반복됨)
    symptom_tags: dict[str, list | None] = {}
    for r in raw["증상"]:
        seq = to_item_seq(r["품목코드"])
        if symptom_tags.get(seq) is None:
            symptom_tags[seq] = to_tags(r["증상 태그(품목)"])

    drugs, texts = [], []
    updated: dict[str, date | None] = {}
    for r in raw["원문"]:
        seq = to_item_seq(r["품목코드"])
        if seq in updated:
            raise ValueError(f"[원문] 품목코드 중복: {seq}")
        upd = to_date(r["수정일"])
        updated[seq] = upd
        name = to_str(r["제품명"])
        drugs.append({
            "item_seq": seq,
            "item_name": name,
            "item_name_normalized": normalize_name(name),
            "entp_name": to_str(r["업체명"]),
            "pill_image_url": to_str(r["낱알 이미지"]),
            "dw_code_strict": DrivingCode(r["운전주의 분류(엄격)"]) if clean(r["운전주의 분류(엄격)"]) else None,
            "dw_code_broad": DrivingCode(r["운전주의 분류(넓게)"]) if clean(r["운전주의 분류(넓게)"]) else None,
            "symptom_tags": symptom_tags.get(seq),
            "source_updated_at": upd,
        })
        for col, section in TEXT_COLUMNS.items():
            text = clean(r[col])
            if text is None:
                continue
            texts.append({
                "item_seq": seq,
                "section": section,
                "source": TextSource.E_YAK_EUN_YO,
                "raw_text": text,  # 시트 값 그대로 (운전주의 offset 기준)
                "source_updated_at": upd,
            })

    def check_known(sheet, item_seq):
        if item_seq not in updated:
            raise ValueError(f"[{sheet}] 원문 시트에 없는 품목코드: {item_seq}")

    symptoms = []
    for r in raw["증상"]:
        seq = to_item_seq(r["품목코드"])
        check_known("증상", seq)
        row = {"item_seq": seq}
        for col, field in SYMPTOM_COLUMNS.items():
            row[field] = to_int(r[col]) if field == "seq" else to_str(r[col])
        symptoms.append(row)

    # 복용법·처치방법은 품목 안 행 순서로 seq를 매긴다 (시트 순서 유지)
    dosages, counter = [], defaultdict(int)
    for r in raw["복용법"]:
        seq = to_item_seq(r["품목코드"])
        check_known("복용법", seq)
        counter[seq] += 1
        row = {"item_seq": seq, "seq": counter[seq], "kind": DOSAGE_KIND[r["구분"]],
               "source_updated_at": updated[seq]}
        for col, field in DOSAGE_COLUMNS.items():
            v = r[col]
            if field in DOSAGE_INT:
                row[field] = to_int(v)
            elif field in DOSAGE_DECIMAL:
                row[field] = to_decimal(v)
            elif field == "guide_tags":
                row[field] = to_tags(v)
            elif field == "confidence":
                row[field] = Confidence(v) if clean(v) else None
            else:
                row[field] = to_str(v)
        dosages.append(row)

    side_effects = []
    for r in raw["부작용"]:
        seq = to_item_seq(r["품목코드"])
        check_known("부작용", seq)
        row = {"item_seq": seq}
        for col, field in SIDE_EFFECT_COLUMNS.items():
            row[field] = to_int(r[col]) if field == "seq" else to_str(r[col])
        side_effects.append(row)

    actions, counter = [], defaultdict(int)
    for r in raw["처치방법"]:
        seq = to_item_seq(r["품목코드"])
        check_known("처치방법", seq)
        counter[seq] += 1
        row = {"item_seq": seq, "seq": counter[seq], "section": ACTION_SECTION[r["출처"]]}
        for col, field in ACTION_COLUMNS.items():
            row[field] = to_str(r[col])
        actions.append(row)

    return {
        "drugs": drugs,
        "drug_texts": texts,
        "drug_symptoms": symptoms,
        "drug_dosages": dosages,
        "drug_side_effects": side_effects,
        "drug_actions": actions,
        "sheet_rows": {k: len(v) for k, v in raw.items()},
    }


# ---------------------------------------------------------------------------
# DB 적재
# ---------------------------------------------------------------------------

CHILD_MODELS = [
    ("drug_texts", DrugText),
    ("drug_symptoms", DrugSymptom),
    ("drug_dosages", DrugDosage),
    ("drug_side_effects", DrugSideEffect),
    ("drug_actions", DrugAction),
]


class ValidationFailed(Exception):
    pass


async def load(data: dict) -> None:
    item_seqs = [d["item_seq"] for d in data["drugs"]]

    async with in_transaction() as conn:
        # 1) 다시 넣기: 파일에 있는 품목을 지운다 (하위 테이블은 CASCADE로 같이 삭제)
        deleted = await Drug.filter(item_seq__in=item_seqs).using_db(conn).delete()
        print(f"기존 품목 삭제: {deleted:,}")

        # 2) drugs
        t = time.perf_counter()
        await Drug.bulk_create([Drug(**d) for d in data["drugs"]], batch_size=BATCH_SIZE, using_db=conn)
        id_map = dict(
            await Drug.filter(item_seq__in=item_seqs).using_db(conn).values_list("item_seq", "id")
        )
        print(f"drugs: {len(id_map):,}행 ({time.perf_counter() - t:.1f}s)")

        # 3) 하위 테이블
        for table, model in CHILD_MODELS:
            t = time.perf_counter()
            objs = []
            for row in data[table]:
                row = dict(row)
                row["drug_id"] = id_map[row.pop("item_seq")]
                objs.append(model(**row))
            await model.bulk_create(objs, batch_size=BATCH_SIZE, using_db=conn)
            print(f"{table}: {len(objs):,}행 ({time.perf_counter() - t:.1f}s)")

        # 4) 검증: 실패하면 예외 → 트랜잭션 전체 취소
        await validate(conn, data, list(id_map.values()))


async def validate(conn, data: dict, drug_ids: list[int]) -> None:
    print("\n=== 검증 ===")
    errors = []

    expected = {"drugs": len(data["drugs"])}
    actual = {"drugs": await Drug.filter(id__in=drug_ids).using_db(conn).count()}
    for table, model in CHILD_MODELS:
        expected[table] = len(data[table])
        actual[table] = await model.filter(drug_id__in=drug_ids).using_db(conn).count()

    print(f"{'테이블':<20}{'기대':>10}{'DB':>10}")
    for table in expected:
        mark = "" if expected[table] == actual[table] else "  <-- 불일치"
        print(f"{table:<20}{expected[table]:>10,}{actual[table]:>10,}{mark}")
        if mark:
            errors.append(f"{table} 행 수 불일치")

    print("\n원문 섹션별 품목 수")
    rows = await conn.execute_query_dict(
        "SELECT section, count(*) AS n FROM drug_texts WHERE drug_id = ANY($1) GROUP BY section",
        [drug_ids],
    )
    by_section = {r["section"]: r["n"] for r in rows}
    exp_section = defaultdict(int)
    for t in data["drug_texts"]:
        exp_section[t["section"].value] += 1
    for s in TextSection:
        mark = "" if by_section.get(s.value, 0) == exp_section[s.value] else "  <-- 불일치"
        print(f"  {s.value:<12}{by_section.get(s.value, 0):>8,}{mark}")
        if mark:
            errors.append(f"drug_texts {s.value} 불일치")

    # 필수 값 확인 (NOT NULL은 DB가 막지만 빈 문자열은 못 막음)
    checks = {
        "drugs.item_name 빈 값": "SELECT count(*) AS n FROM drugs WHERE id = ANY($1) AND btrim(item_name) = ''",
        "drugs.item_name_normalized 빈 값":
            "SELECT count(*) AS n FROM drugs WHERE id = ANY($1) AND item_name_normalized = ''",
        "drug_texts.raw_text 빈 값":
            "SELECT count(*) AS n FROM drug_texts WHERE drug_id = ANY($1) AND btrim(raw_text) = ''",
        "drugs.dw_code_strict NULL": "SELECT count(*) AS n FROM drugs WHERE id = ANY($1) AND dw_code_strict IS NULL",
    }
    print("\n필수 값 확인")
    for label, sql in checks.items():
        n = (await conn.execute_query_dict(sql, [drug_ids]))[0]["n"]
        print(f"  {label}: {n}")
        if n:
            errors.append(label)

    if errors:
        raise ValidationFailed(", ".join(errors))
    print("\n검증 통과")


def print_summary(data: dict) -> None:
    print("=== 엑셀 → 변환 결과 ===")
    for sheet, n in data["sheet_rows"].items():
        print(f"  시트 {sheet}: {n:,}행")
    for table in ["drugs", *[t for t, _ in CHILD_MODELS]]:
        print(f"  {table}: {len(data[table]):,}행")
    print()


async def main() -> None:
    parser = argparse.ArgumentParser(description="e약은요 초안 데이터 적재")
    parser.add_argument("--file", required=True, type=Path, help="e약은요_항목별정리.xlsx 경로")
    parser.add_argument("--dry-run", action="store_true", help="DB에 쓰지 않고 변환·검사만")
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
        await load(data)
    except ValidationFailed as e:
        sys.exit(f"\n검증 실패로 전체 취소(rollback): {e}")
    finally:
        await Tortoise.close_connections()
    print(f"\n완료 (총 {time.perf_counter() - t:.1f}s)")


if __name__ == "__main__":
    asyncio.run(main())
