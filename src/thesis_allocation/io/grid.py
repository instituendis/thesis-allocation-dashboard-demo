from __future__ import annotations

import csv
import io as _io
import re
import tempfile
from collections.abc import Mapping
from pathlib import Path

from thesis_allocation.io.ods import read_ods_rows, sniff_is_ods, sniff_is_ods_bytes


def csv_rows(text: str) -> list[list[str]]:
    return list(csv.reader(_io.StringIO(text, newline="")))


def read_grid(path: str | Path) -> list[list[str]]:
    file_path = Path(path)
    if sniff_is_ods(file_path):
        return read_ods_rows(file_path)
    return csv_rows(file_path.read_text(encoding="utf-8-sig"))


def read_grid_bytes(name: str, data: bytes, default_name: str) -> list[list[str]]:
    if sniff_is_ods_bytes(name, data):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp) / (Path(name).name or default_name)
            tmp_path.write_bytes(data)
            return read_ods_rows(tmp_path)
    return csv_rows(data.decode("utf-8-sig"))


def normalise_header(raw: str) -> str:
    return re.sub(r"[^0-9a-z]+", "_", raw.strip().lower()).strip("_")


def map_header(header_row: list[str], aliases: Mapping[str, str]) -> dict[str, int]:
    columns: dict[str, int] = {}
    for idx, raw in enumerate(header_row):
        key = aliases.get(normalise_header(raw))
        if key is not None and key not in columns:
            columns[key] = idx
    return columns


def cell(row: list[str], columns: Mapping[str, int], key: str) -> str:
    idx = columns.get(key)
    if idx is None or idx >= len(row):
        return ""
    return row[idx].strip()


def parse_int(raw: str) -> int | None:
    text = raw.strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        try:
            value = float(text)
        except ValueError:
            return None
        return int(value) if value.is_integer() else None
