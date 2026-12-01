from __future__ import annotations

import ast
from pathlib import Path

from thesis_allocation.io import allocation_ods
from thesis_allocation.io.ods import (
    OdsCell,
    OdsSheet,
    list_sheets,
    read_sheet_or_none,
    write_ods,
)


def _two_sheet_file(path: Path) -> Path:
    write_ods(
        path,
        [
            OdsSheet(name="first", rows=[[OdsCell(value="a")]]),
            OdsSheet(name="second sheet", rows=[[OdsCell(value="b"), OdsCell(value=2)]]),
        ],
    )
    return path


def test_list_sheets_returns_names_in_order(tmp_path: Path) -> None:
    assert list_sheets(_two_sheet_file(tmp_path / "book.ods")) == ["first", "second sheet"]


def test_list_sheets_is_none_for_unreadable_file(tmp_path: Path) -> None:
    bad = tmp_path / "garbage.ods"
    bad.write_bytes(b"not a zip at all")
    assert list_sheets(bad) is None


def test_list_sheets_is_none_for_missing_file(tmp_path: Path) -> None:
    assert list_sheets(tmp_path / "absent.ods") is None


def test_read_sheet_or_none_reads_a_named_sheet(tmp_path: Path) -> None:
    path = _two_sheet_file(tmp_path / "book.ods")
    assert read_sheet_or_none(path, "second sheet") == [["b", "2"]]


def test_read_sheet_or_none_is_none_for_missing_sheet_or_file(tmp_path: Path) -> None:
    path = _two_sheet_file(tmp_path / "book.ods")
    assert read_sheet_or_none(path, "no such sheet") is None
    assert read_sheet_or_none(tmp_path / "absent.ods", "first") is None


def test_allocation_codec_has_no_direct_odf_import() -> None:
    source = Path(allocation_ods.__file__).read_text(encoding="utf-8")
    imported: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and node.module:
            imported.append(node.module)
        elif isinstance(node, ast.Import):
            imported.extend(alias.name for alias in node.names)
    assert not [name for name in imported if name == "odf" or name.startswith("odf.")]


def test_read_allocation_ods_reports_unreadable_file_softly(tmp_path: Path) -> None:
    bad = tmp_path / "garbage.ods"
    bad.write_bytes(b"not a zip at all")
    report = allocation_ods.read_allocation_ods(bad)
    assert report.errors == [f"not a readable ODS file: {bad}"]
    assert report.assignments == []


def test_read_allocation_ods_reports_missing_sheets_softly(tmp_path: Path) -> None:
    path = _two_sheet_file(tmp_path / "book.ods")
    report = allocation_ods.read_allocation_ods(path)
    assert report.errors == [
        f"sheet {name!r} not found in {path}"
        for name in (
            allocation_ods.DASHBOARD_SHEET,
            allocation_ods.TOPICS_SHEET,
            allocation_ods.STUDENTS_SHEET,
        )
    ]
