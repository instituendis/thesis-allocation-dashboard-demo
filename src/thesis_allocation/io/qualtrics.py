from __future__ import annotations

import re
from pathlib import Path
from typing import Final

from thesis_allocation.engine.entities import Student
from thesis_allocation.io.grid import parse_int, read_grid_bytes
from thesis_allocation.io.survey_columns import SurveyColumns, known_columns, select_columns
from thesis_allocation.io.survey_export_read import _is_survey_export, _parse_export_rows
from thesis_allocation.io.survey_report import (
    _MIN_PREFERENCES,
    _NOT_THESIS_REASON,
    _UNFINISHED_REASON,
    SurveyData,
    _cell,
    _flag_duplicate_student,
    _flag_missing_preferences,
)

__all__ = ["SurveyData", "parse_survey", "parse_survey_bytes"]

_TOPIC_IN_TEXT_RE = re.compile(r"-\s*Topic\s+(\d+)")
_RESPONSE_ID_RE = re.compile(r"^R_\S+$")

_COL_RESPONSE_ID: Final = "ResponseId"
_COL_FINISHED: Final = "Finished"
_COL_STATUS: Final = "Status"
_EXPECTED_HEADER_ROWS: Final = 3
_MAX_HEADER_SCAN: Final = 6


def parse_survey(path: str | Path) -> SurveyData:
    path = Path(path)
    try:
        data = path.read_bytes()
    except OSError as exc:
        return SurveyData(errors=[f"cannot read survey file {path}: {exc}"])
    return _parse_survey_bytes(path.name, data)


def parse_survey_bytes(name: str, data: bytes) -> SurveyData:
    return _parse_survey_bytes(name, data)


def _parse_survey_bytes(name: str, data: bytes) -> SurveyData:
    try:
        rows = read_grid_bytes(name, data, "survey.ods")
    except Exception as exc:  # noqa: BLE001 — malformed input becomes a fatal report entry
        return SurveyData(
            errors=[f"survey file {name!r} could not be read: {type(exc).__name__}: {exc}"]
        )

    report = SurveyData()
    if not rows or not any(cell.strip() for cell in rows[0]):
        report.errors.append(f"survey file {name!r} contains no header row")
        return report

    names = [cell.strip() for cell in rows[0]]
    if _is_survey_export(names):
        return _parse_export_rows(rows, report)
    columns = select_columns(names)
    if columns is None:
        prefixes = " or ".join(f"'{c.rank_prefix}*'" for c in known_columns())
        report.errors.append(f"survey file {name!r} has no {prefixes} columns in its header")
        return report
    cols = _map_columns(names, columns, report.warnings)
    ranked_cols = _ranked_columns(names, columns, rows, report.warnings)

    data_start = _find_data_start(cols, rows, report.warnings)
    if data_start >= len(rows):
        report.warnings.append("no response rows found in the survey file")
        return report

    for row in rows[data_start:]:
        _parse_response_row(row, columns, cols, ranked_cols, report)
    return report


def _map_columns(names: list[str], columns: SurveyColumns, warnings: list[str]) -> dict[str, int]:
    exact: dict[str, int] = {}
    folded: dict[str, int] = {}
    for idx, name in enumerate(names):
        if name and name not in exact:
            exact[name] = idx
            folded.setdefault(name.casefold(), idx)

    cols: dict[str, int] = {}
    for col in (_COL_RESPONSE_ID, _COL_FINISHED, *columns.value_columns(), _COL_STATUS):
        idx = exact.get(col, folded.get(col.casefold()))
        if idx is None:
            warnings.append(f"column '{col}' not found in the survey header; treating it as absent")
        else:
            cols[col] = idx
    return cols


def _find_data_start(cols: dict[str, int], rows: list[list[str]], warnings: list[str]) -> int:
    data_start = next(
        (
            i
            for i in range(1, min(len(rows), _MAX_HEADER_SCAN))
            if _looks_like_response(cols, rows[i])
        ),
        None,
    )
    if data_start is None:
        data_start = _EXPECTED_HEADER_ROWS
        warnings.append(
            f"could not locate the first response row; assuming {_EXPECTED_HEADER_ROWS} header rows"
        )
    elif data_start != _EXPECTED_HEADER_ROWS:
        warnings.append(
            f"expected {_EXPECTED_HEADER_ROWS} header rows before the first "
            f"response, found {data_start}"
        )
    return data_start


def _ranked_columns(
    names: list[str], columns: SurveyColumns, rows: list[list[str]], warnings: list[str]
) -> list[tuple[str, int, str]]:
    question_row = rows[1] if len(rows) > 1 else None
    if question_row is not None and (
        not any(c.strip() for c in question_row) or _looks_importid(question_row)
    ):
        warnings.append(
            "question-text row (row 2) missing or not question text; "
            "topic codes fall back to the ranked column numbers"
        )
        question_row = None
    if len(rows) >= _EXPECTED_HEADER_ROWS and not _looks_importid(rows[2]):
        warnings.append("row 3 does not look like an ImportId row; proceeding with best guess")

    ranked: list[tuple[str, int, str]] = []
    rank_pattern = columns.rank_pattern()
    for idx, name in enumerate(names):
        match = rank_pattern.match(name)
        if not match:
            continue
        code: str | None = None
        if question_row is not None:
            text_match = _TOPIC_IN_TEXT_RE.search(_cell(question_row, idx))
            if text_match:
                code = f"T{int(text_match.group(1)):02d}"
            else:
                warnings.append(
                    f"question text for column '{name}' has no '- Topic NN' part; "
                    "using the column number as topic code"
                )
        if code is None:
            code = f"T{int(match.group(1)):02d}"
        ranked.append((name, idx, code))
    return ranked


def _looks_importid(row: list[str]) -> bool:
    non_empty = [cell for cell in row if cell.strip()]
    if not non_empty:
        return False
    return sum(1 for cell in non_empty if '"ImportId"' in cell) * 2 >= len(non_empty)


def _looks_like_response(cols: dict[str, int], row: list[str]) -> bool:
    response_idx = cols.get(_COL_RESPONSE_ID)
    if (
        response_idx is not None
        and response_idx < len(row)
        and _RESPONSE_ID_RE.match(row[response_idx].strip())
    ):
        return True
    finished_idx = cols.get(_COL_FINISHED)
    if (
        finished_idx is not None
        and finished_idx < len(row)
        and row[finished_idx].strip().casefold() in ("true", "false")
    ):
        return True
    return False


def _parse_response_row(
    row: list[str],
    columns: SurveyColumns,
    cols: dict[str, int],
    ranked_cols: list[tuple[str, int, str]],
    report: SurveyData,
) -> None:
    if not any(cell.strip() for cell in row):
        return

    student_number = _cell(row, cols.get(columns.student_number))
    response_id = _cell(row, cols.get(_COL_RESPONSE_ID))
    student_id = student_number or response_id

    finished_idx = cols.get(_COL_FINISHED)
    finished = _cell(row, finished_idx).casefold() == "true" if finished_idx is not None else True
    if not finished:
        report.skipped.append((student_id, _UNFINISHED_REASON))
        return

    year_idx = cols.get(columns.wants_thesis)
    wants_thesis = (
        _cell(row, year_idx).casefold().startswith("yes") if year_idx is not None else True
    )
    if not wants_thesis:
        report.skipped.append((student_id, _NOT_THESIS_REASON))
        return

    if student_id in {s.student_id for s in report.students}:
        _flag_duplicate_student(report, student_id, response_id)
        return

    preferences = _collect_preferences(row, student_id, ranked_cols, report)
    _check_shortlist(row, student_id, columns, cols, preferences, report)
    _flag_missing_preferences(report, student_id, preferences)

    report.students.append(
        Student(
            student_id=student_id,
            response_id=response_id,
            first_name=_cell(row, cols.get(columns.first_name)),
            last_name=_cell(row, cols.get(columns.last_name)),
            email=_cell(row, cols.get(columns.email)),
            student_number=student_number,
            thesis_year=_cell(row, cols.get(columns.thesis_year)),
            wants_thesis_this_year=wants_thesis,
            preferences=preferences,
            comment=_cell(row, cols.get(columns.comment)),
            forced_topic=None,
            banned_topics=(),
            cost_overrides={},
        )
    )


def _collect_preferences(
    row: list[str],
    student_id: str,
    ranked_cols: list[tuple[str, int, str]],
    report: SurveyData,
) -> tuple[str, ...]:
    by_rank: dict[int, str] = {}
    for col_name, idx, code in ranked_cols:
        raw = _cell(row, idx)
        if not raw:
            continue
        rank = parse_int(raw)
        if rank is None:
            report.warnings.append(
                f"student '{student_id}': cannot parse rank value {raw!r} in '{col_name}'; ignored"
            )
            continue
        if not 1 <= rank <= _MIN_PREFERENCES:
            report.warnings.append(
                f"student '{student_id}': rank {rank} in '{col_name}' outside "
                f"1..{_MIN_PREFERENCES}; ignored"
            )
            continue
        if rank in by_rank:
            report.warnings.append(
                f"student '{student_id}': duplicate rank {rank} "
                f"('{by_rank[rank]}' and '{code}'); keeping the first"
            )
            continue
        by_rank[rank] = code
    return tuple(by_rank[rank] for rank in sorted(by_rank))


def _check_shortlist(
    row: list[str],
    student_id: str,
    columns: SurveyColumns,
    cols: dict[str, int],
    preferences: tuple[str, ...],
    report: SurveyData,
) -> None:
    five_idx = cols.get(columns.shortlist)
    if five_idx is None:
        return
    five_codes = [code.strip() for code in _cell(row, five_idx).split(",") if code.strip()]
    if five_codes and set(five_codes) != set(preferences):
        report.warnings.append(
            f"student '{student_id}': {columns.shortlist} [{', '.join(five_codes)}] "
            f"does not match ranked topics [{', '.join(preferences)}]"
        )
