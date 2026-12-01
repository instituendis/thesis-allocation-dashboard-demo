from __future__ import annotations

import io
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

from odf import teletype
from odf.opendocument import OpenDocumentSpreadsheet, load
from odf.style import (
    ParagraphProperties,
    Style,
    TableCellProperties,
    TableColumnProperties,
    TextProperties,
)
from odf.table import Table, TableCell, TableColumn, TableRow
from odf.text import P

__all__ = [
    "OdsCell",
    "OdsSheet",
    "fit_column_widths",
    "list_sheets",
    "neutralise_formula",
    "read_ods_rows",
    "read_sheet_or_none",
    "restore_formula",
    "sniff_is_ods",
    "sniff_is_ods_bytes",
    "write_ods",
    "write_ods_bytes",
]

_ODS_MIME: Final = b"application/vnd.oasis.opendocument.spreadsheet"


@dataclass
class OdsCell:
    value: str | int | float | None = None
    formula: str | None = None
    bold: bool = False
    background: str | None = None
    centered: bool = False


@dataclass
class OdsSheet:
    name: str
    rows: list[list[OdsCell]] = field(default_factory=list)
    column_widths: list[str] | None = None


def sniff_is_ods(path: str | Path) -> bool:
    path = Path(path)
    if path.suffix.lower() == ".ods":
        return True
    try:
        with zipfile.ZipFile(path) as zf:
            return _is_ods_mimetype(zf.read("mimetype"))
    except (OSError, zipfile.BadZipFile, KeyError):
        return False


def sniff_is_ods_bytes(name: str, data: bytes) -> bool:
    if name.lower().endswith(".ods"):
        return True
    if not data.startswith(b"PK"):
        return False
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            return _is_ods_mimetype(zf.read("mimetype"))
    except (OSError, zipfile.BadZipFile, KeyError):
        return False


def _is_ods_mimetype(raw: bytes) -> bool:
    return raw.startswith(_ODS_MIME)


def read_ods_rows(path: str | Path, sheet: int | str = 0) -> list[list[str]]:
    try:
        doc = load(str(path))
    except Exception as exc:  # noqa: BLE001 — odfpy raises assorted types
        raise ValueError(f"not a readable ODS file: {path}") from exc
    tables = doc.spreadsheet.getElementsByType(Table)
    if not tables:
        raise ValueError(f"no sheets found in ODS file: {path}")
    if isinstance(sheet, int):
        if not 0 <= sheet < len(tables):
            raise ValueError(f"sheet index {sheet} out of range ({len(tables)} sheets)")
        table = tables[sheet]
    else:
        matches = [t for t in tables if t.getAttribute("name") == sheet]
        if not matches:
            raise ValueError(f"sheet {sheet!r} not found in {path}")
        table = matches[0]

    grid: list[list[str]] = []
    for row in table.getElementsByType(TableRow):
        try:
            row_repeat = max(1, int(row.getAttribute("numberrowsrepeated") or 1))
        except (TypeError, ValueError):
            row_repeat = 1
        row_values = _read_row(row)
        if not any(row_values):
            continue
        for _ in range(row_repeat):
            grid.append(list(row_values))

    while grid and all(v == "" for v in grid[-1]):
        grid.pop()
    return [list(_itertools_drop_trailing(row)) for row in grid]


def list_sheets(path: str | Path) -> list[str] | None:
    try:
        doc = load(str(path))
        return [t.getAttribute("name") for t in doc.spreadsheet.getElementsByType(Table)]
    except Exception:  # noqa: BLE001 — odfpy raises assorted types
        return None


def read_sheet_or_none(path: str | Path, sheet: str) -> list[list[str]] | None:
    try:
        return read_ods_rows(path, sheet)
    except Exception:  # noqa: BLE001 — read_ods_rows and odfpy raise assorted types
        return None


def _read_row(row: TableRow) -> list[str]:
    values: list[str] = []
    for cell in row.childNodes:
        if cell.qname[1] != "table-cell" and cell.tagName != "table-cell":
            continue
        try:
            col_repeat = max(1, int(cell.getAttribute("numbercolumnsrepeated") or 1))
        except (TypeError, ValueError):
            col_repeat = 1
        value = _cell_text(cell)
        for _ in range(col_repeat):
            values.append(value)
    return values


def _cell_text(cell: TableCell) -> str:
    value_type = cell.getAttribute("valuetype")
    if value_type in ("float", "currency", "percentage"):
        return str(cell.getAttribute("value") or "")
    if value_type == "boolean":
        return "TRUE" if cell.getAttribute("booleanvalue") == "true" else "FALSE"
    paragraphs = [n for n in cell.childNodes if n.qname[1] == "p" or n.tagName == "p"]
    if not paragraphs:
        return ""
    return "\n".join(teletype.extractText(p) for p in paragraphs)


def _itertools_drop_trailing(row: list[str]):
    end = len(row)
    while end > 0 and row[end - 1] == "":
        end -= 1
    return iter(row[:end])


# SECURITY: text cells that a spreadsheet or CSV export writes must pass through
# this function, or a value starting with = + - @ can run as a formula (CWE-1236).
def neutralise_formula(value: str) -> str:
    if value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


def restore_formula(value: str) -> str:
    return value[1:] if value.startswith("'") else value


_TITLE_COL_WIDTH = "8cm"
_FIRST_COL_WIDTH = "4cm"
_DEFAULT_COL_WIDTH = "2.5cm"


_REGULAR_WIDTHS: dict[str, int] = {
    **dict.fromkeys(" !,./:;I[\\]fijlt|", 278),
    **dict.fromkeys("'", 191),
    **dict.fromkeys('"', 355),
    **dict.fromkeys("()-`r{}", 333),
    **dict.fromkeys("Jcksvxyz", 500),
    **dict.fromkeys("*", 389),
    **dict.fromkeys("+<=>~", 584),
    **dict.fromkeys("ABEKPSVXY", 667),
    **dict.fromkeys("CDHNRUw", 722),
    **dict.fromkeys("FTZ", 611),
    **dict.fromkeys("GOQ", 778),
    **dict.fromkeys("Mm%", 833),
    **dict.fromkeys("@", 1015),
    **dict.fromkeys("W", 944),
    **dict.fromkeys("L", 556),
    **dict.fromkeys("\u2019\u2018", 222),
    **dict.fromkeys("\u2014", 1000),
    **dict.fromkeys("\u2026", 1000),
}
_BOLD_WIDTHS: dict[str, int] = {
    **_REGULAR_WIDTHS,
    **dict.fromkeys("bdghnopqu", 611),
    **dict.fromkeys("Jcksvxy", 556),
    **dict.fromkeys("ft", 333),
    **dict.fromkeys("r", 389),
    **dict.fromkeys("w", 778),
    **dict.fromkeys("m", 889),
    **dict.fromkeys("'", 238),
}
_FONT_SIZE_CM = 10 * 2.54 / 72
_CELL_PADDING_CM = 0.3


def _text_width_cm(text: str, bold: bool) -> float:
    widths = _BOLD_WIDTHS if bold else _REGULAR_WIDTHS
    return sum(widths.get(ch, 556) for ch in text) / 1000 * _FONT_SIZE_CM


def fit_column_widths(rows: list[list[OdsCell]]) -> list[str]:
    n_cols = max((len(row) for row in rows), default=0)
    longest = [0.0] * n_cols
    for row in rows:
        for col, cell in enumerate(row):
            if cell.value is None:
                continue
            text = (
                _format_number(cell.value)
                if isinstance(cell.value, (int, float)) and not isinstance(cell.value, bool)
                else str(cell.value)
            )
            longest[col] = max(longest[col], _text_width_cm(text, cell.bold))
    return [f"{width + _CELL_PADDING_CM:.2f}cm" for width in longest]


def write_ods(path: str | Path, sheets: list[OdsSheet]) -> None:
    doc = OpenDocumentSpreadsheet()

    cell_styles: dict[tuple[bool, str | None, bool], str] = {}
    col_styles: dict[str, str] = {}

    def _style_for(bold: bool, background: str | None, centered: bool) -> str | None:
        if not bold and background is None and not centered:
            return None
        key = (bold, background, centered)
        if key not in cell_styles:
            name = f"ce{len(cell_styles) + 1}"
            style = Style(name=name, family="table-cell")
            if bold:
                style.addElement(TextProperties(fontweight="bold"))
            if background is not None:
                style.addElement(TableCellProperties(backgroundcolor=background))
            if centered:
                style.addElement(ParagraphProperties(textalign="center"))
            doc.automaticstyles.addElement(style)
            cell_styles[key] = name
        return cell_styles[key]

    for sheet in sheets:
        table = Table(name=sheet.name)
        n_cols = max((len(row) for row in sheet.rows), default=0)
        widths = sheet.column_widths or _column_widths(sheet.rows, n_cols)
        for width in widths:
            table.addElement(TableColumn(stylename=_col_style(doc, width, col_styles)))
        for row in sheet.rows:
            tr = TableRow()
            for cell in row:
                cell_style = _style_for(cell.bold, cell.background, cell.centered)
                if cell.formula is not None:
                    tc = TableCell(
                        valuetype="float",
                        formula=str(cell.formula),
                        value=(
                            _format_number(cell.value)
                            if isinstance(cell.value, (int, float))
                            and not isinstance(cell.value, bool)
                            else str(cell.value if cell.value is not None else "")
                        ),
                        stylename=cell_style,
                    )
                    tc.addElement(P(text=str(cell.value if cell.value is not None else "")))
                elif isinstance(cell.value, (int, float)) and not isinstance(cell.value, bool):
                    tc = TableCell(
                        valuetype="float", value=_format_number(cell.value), stylename=cell_style
                    )
                    tc.addElement(P(text=_format_number(cell.value)))
                elif cell.value is None:
                    tc = TableCell(stylename=cell_style)
                else:
                    tc = TableCell(valuetype="string", stylename=cell_style)
                    tc.addElement(P(text=str(cell.value)))
                tr.addElement(tc)
            for _ in range(n_cols - len(row)):
                tr.addElement(TableCell())
            table.addElement(tr)
        doc.spreadsheet.addElement(table)
    doc.save(str(path))


def write_ods_bytes(sheets: list[OdsSheet], default_name: str) -> bytes:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp) / default_name
        write_ods(tmp_path, sheets)
        return tmp_path.read_bytes()


def _format_number(value: int | float) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _column_widths(rows: list[list[OdsCell]], n_cols: int) -> list[str]:
    widths: list[str] = []
    for col in range(n_cols):
        header_texts = [str(row[col].value or "") for row in rows[:2] if col < len(row)]
        if col == 0:
            widths.append(_FIRST_COL_WIDTH)
        elif any(len(text) > 30 for text in header_texts):
            widths.append(_TITLE_COL_WIDTH)
        else:
            widths.append(_DEFAULT_COL_WIDTH)
    return widths


def _col_style(doc: OpenDocumentSpreadsheet, width: str, cache: dict[str, str]) -> str:
    if width not in cache:
        name = f"co{len(cache) + 1}"
        style = Style(name=name, family="table-column")
        style.addElement(TableColumnProperties(columnwidth=width))
        doc.automaticstyles.addElement(style)
        cache[width] = name
    return cache[width]
