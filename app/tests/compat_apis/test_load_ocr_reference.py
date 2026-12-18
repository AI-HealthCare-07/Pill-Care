"""scripts/load_ocr_reference.py: 12_바코드·01_원문 읽기와 검사."""

from collections import Counter
from pathlib import Path

import pytest

from scripts.load_ocr_reference import (
    BARCODE_SHEET,
    LABEL_SHEET,
    collect_barcodes,
    collect_labels,
    csv_rows,
    find_files,
)


def write(root: Path, chunk: str, sheet: str, text: str) -> None:
    folder = root / "out" / chunk
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{sheet}.csv").write_text(text, encoding="utf-8-sig")


def test_barcodes_split_and_invalid_skipped(tmp_path: Path) -> None:
    write(tmp_path / "a", "chunk_001", BARCODE_SHEET, "item_seq,item_name,barcode\n111,약1,8806573018938\n")
    write(tmp_path / "b", "chunk_002", BARCODE_SHEET, 'item_seq,item_name,barcode\n222,약2,"8806500024650, 88065"\n')
    stats: Counter[str] = Counter()
    files = find_files([tmp_path / "a", tmp_path / "b"], BARCODE_SHEET)
    pairs = collect_barcodes(csv_rows(files, {"item_seq", "barcode"}), stats)
    assert pairs == {("111", "8806573018938"), ("222", "8806500024650")}
    assert sum(stats.values()) == 1  # 5자리 값은 건너뜀


def test_labels_and_duplicate_stops(tmp_path: Path) -> None:
    header = "item_seq,item_name,english_name,company_english,manufacturer,appearance,storage,total_content\n"
    write(tmp_path, "chunk_001", LABEL_SHEET, header + "111,약1,Beid Cream,Dongkoo,,흰색 크림,기밀용기,15그램\n")
    need = {"item_seq", "english_name", "company_english", "manufacturer", "appearance", "storage", "total_content"}
    labels = collect_labels(csv_rows(find_files([tmp_path], LABEL_SHEET), need), Counter())
    assert labels["111"]["english_name"] == "Beid Cream" and labels["111"]["manufacturer"] is None

    write(tmp_path, "chunk_002", LABEL_SHEET, header + "111,약1,,,,,,\n")
    with pytest.raises(SystemExit):
        collect_labels(csv_rows(find_files([tmp_path], LABEL_SHEET), need), Counter())
