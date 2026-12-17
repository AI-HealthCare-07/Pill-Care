"""새봄 님 전처리 통합 엑셀을 은지 님 적재 스크립트(scripts/load_preprocessed.py)가 읽는 CSV 묶음으로 바꾼다.

load_preprocessed.py는 out/chunk_XXX/01_원문.csv … 14_긴원문.csv 형태를 읽는다.
통합 엑셀의 '약품목록' 시트(item_seq → chunk)로 행을 원래 묶음에 나눠 쓴다.

전처리 폴더(out/chunk_*/*.csv) 없이 통합 엑셀만 받았을 때 먼저 실행한다.

실행 (프로젝트 맨 위 폴더에서, 몇 분 걸림):
    uv run --with openpyxl python scripts/xlsx_to_chunks.py "<엑셀 경로>" "<결과 폴더>"
결과: <결과 폴더>/out/chunk_001/*.csv … → 이 폴더를 load_preprocessed.py·load_ocr_reference.py의 --dir로 준다.

데이터 파일은 git에 올리지 않는다.
"""

import csv
import sys
import time
from pathlib import Path

import openpyxl

SHEETS = [
    "01_원문",
    "02_제품정보",
    "03_업체정보",
    "04_주성분",
    "05_성분함량",
    "06_효능효과",
    "07_용법용량",
    "08_주의사항",
    "09_성상",
    "10_저장방법",
    "11_포장단위",
    "12_바코드",
    "14_긴원문",
]


def cell(v: object) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit("사용법: python scripts/xlsx_to_chunks.py <엑셀 경로> <결과 폴더>")
    src, dst = Path(sys.argv[1]).expanduser(), Path(sys.argv[2]).expanduser()
    started = time.time()
    wb = openpyxl.load_workbook(src, read_only=True)
    print(f"엑셀 열기 {time.time() - started:.0f}초")

    chunk_of: dict[str, str] = {}
    it = wb["약품목록"].iter_rows(values_only=True)
    head = [str(h) for h in next(it)]
    i_seq, i_chunk = head.index("item_seq"), head.index("chunk")
    for row in it:
        if row[i_seq]:
            chunk_of[cell(row[i_seq])] = cell(row[i_chunk])
    chunks = sorted(set(chunk_of.values()))
    print(f"약 {len(chunk_of):,}개, 묶음 {len(chunks)}개")

    for sheet in SHEETS:
        it = wb[sheet].iter_rows(values_only=True)
        header = [cell(h) for h in next(it)]
        i = header.index("item_seq")
        files = {}
        writers = {}
        for c in chunks:
            folder = dst / "out" / c
            folder.mkdir(parents=True, exist_ok=True)
            fh = (folder / f"{sheet}.csv").open("w", encoding="utf-8-sig", newline="")
            files[c] = fh
            writers[c] = csv.writer(fh)
            writers[c].writerow(header)  # 행이 없는 묶음도 파일은 있어야 적재 스크립트가 멈추지 않음
        n = missing = 0
        for row in it:
            if not row or row[i] is None:
                continue
            chunk = chunk_of.get(cell(row[i]))
            if chunk is None:
                missing += 1
                continue
            writers[chunk].writerow([cell(v) for v in row])
            n += 1
        for fh in files.values():
            fh.close()
        note = f", 약품목록에 없는 약 {missing:,}행 건너뜀" if missing else ""
        print(f"{sheet}: {n:,}행{note} ({time.time() - started:.0f}초)")
    print(f"완료: {dst / 'out'}")


if __name__ == "__main__":
    main()
