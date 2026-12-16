"""scripts/load_safety_flags.py: 08_주의사항.csv 읽기·검사와 테이블 적재."""

from pathlib import Path

import pytest
from tortoise.contrib.test import TestCase

from app.models.drugs import DrugSafetyFlag, ExtractedBy
from scripts.load_safety_flags import SOURCE_NAME, find_files, read_rows

HEADER = "item_seq,item_name,주의사항_원문,운전주의,졸음,어지러움,음주주의,검토상태\n"


def write_chunk(root: Path, chunk: str, body: str) -> None:
    folder = root / "out" / chunk
    folder.mkdir(parents=True)
    (folder / "08_주의사항.csv").write_text(HEADER + body, encoding="utf-8-sig")


def test_two_download_folders_are_merged_and_values_mapped(tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    write_chunk(a, "chunk_001", '111,약1,"1. 운전 주의, 졸음",Y,N,Y,\n')
    write_chunk(b, "chunk_002", "222,약2,원문,n,N,,Y\n")

    rows = read_rows(find_files([a, b]))

    assert rows["111"] == {"drive_caution": True, "drowsiness": False, "dizziness": True, "alcohol_caution": None}
    assert rows["222"] == {"drive_caution": False, "drowsiness": False, "dizziness": None, "alcohol_caution": True}


def test_same_chunk_in_both_folders_stops(tmp_path: Path) -> None:
    write_chunk(tmp_path / "a", "chunk_001", "111,약1,원문,Y,N,N,N\n")
    write_chunk(tmp_path / "b", "chunk_001", "111,약1,원문,Y,N,N,N\n")

    with pytest.raises(SystemExit):
        find_files([tmp_path / "a", tmp_path / "b"])


@pytest.mark.parametrize("body", ["111,약1,원문,예,N,N,N\n", "111,약1,원문,Y,N,N,N\n111,약1,원문,N,N,N,N\n"])
def test_bad_value_or_duplicate_item_seq_stops(tmp_path: Path, body: str) -> None:
    write_chunk(tmp_path, "chunk_001", body)

    with pytest.raises(SystemExit):
        read_rows(find_files([tmp_path]))


class TestDrugSafetyFlagModel(TestCase):
    async def test_unknown_value_is_stored_as_null(self) -> None:
        await DrugSafetyFlag.create(item_seq="999", drive_caution=None, drowsiness=True, source_name=SOURCE_NAME)

        flag = await DrugSafetyFlag.get(item_seq="999")
        assert flag.drive_caution is None
        assert flag.drowsiness is True
        assert flag.extracted_by == ExtractedBy.MODEL
        assert flag.verified is False
