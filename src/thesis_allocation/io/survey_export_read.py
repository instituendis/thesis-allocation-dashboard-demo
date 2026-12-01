from __future__ import annotations

from typing import Final

from thesis_allocation.engine.entities import Student
from thesis_allocation.io.grid import parse_int
from thesis_allocation.io.ods import restore_formula
from thesis_allocation.io.survey_export import (
    ADJUSTMENT_COLUMN_ALIASES,
    ADJUSTMENT_COLUMNS,
    COMMENTS_COLUMN,
    IDENTIFIER_COLUMN,
    IDENTITY_COLUMNS,
    PREFERENCE_COLUMNS,
    RESPONSE_ID_COLUMN,
    STUDENT_NUMBER_COLUMN,
    count_preference_columns,
    decode_tiers,
    parse_banned_list,
    preference_column,
    tier_column,
)
from thesis_allocation.io.survey_report import (
    SurveyData,
    _cell,
    _flag_duplicate_student,
    _flag_missing_preferences,
)

_EXPORT_COL_IDENTIFIER: Final = IDENTIFIER_COLUMN
_EXPORT_COL_NUMBER: Final = STUDENT_NUMBER_COLUMN
_EXPORT_COL_RESPONSE: Final = RESPONSE_ID_COLUMN
_EXPORT_COL_FORCED: Final = ADJUSTMENT_COLUMNS[0]
_EXPORT_COL_BANNED: Final = ADJUSTMENT_COLUMNS[1]
_EXPORT_COL_COMMENT: Final = COMMENTS_COLUMN
_EXPORT_VALUE_COLUMNS: Final = (
    _EXPORT_COL_IDENTIFIER,
    _EXPORT_COL_NUMBER,
    _EXPORT_COL_RESPONSE,
    *IDENTITY_COLUMNS,
    _EXPORT_COL_FORCED,
    _EXPORT_COL_BANNED,
    _EXPORT_COL_COMMENT,
)


def _is_survey_export(names: list[str]) -> bool:
    folded = {name.casefold() for name in names}
    return _EXPORT_COL_IDENTIFIER in folded and PREFERENCE_COLUMNS[0].casefold() in folded


def _locate_export_columns(names: list[str]) -> dict[str, int]:
    folded: dict[str, int] = {}
    for idx, name in enumerate(names):
        folded.setdefault(name.casefold(), idx)
    cols: dict[str, int] = {}
    n_prefs = count_preference_columns(names)
    slot_columns = [
        col
        for slot in range(1, n_prefs + 1)
        for col in (preference_column(slot), tier_column(slot))
    ]
    for col in (*_EXPORT_VALUE_COLUMNS, *slot_columns):
        idx = folded.get(col.casefold())
        if idx is None and col in ADJUSTMENT_COLUMN_ALIASES:
            idx = folded.get(ADJUSTMENT_COLUMN_ALIASES[col].casefold())
        if idx is not None:
            cols[col] = idx
    return cols


def _parse_export_rows(rows: list[list[str]], report: SurveyData) -> SurveyData:
    cols = _locate_export_columns([cell.strip() for cell in rows[0]])
    for row in rows[1:]:
        _parse_export_row(row, cols, report)
    return report


def _parse_export_row(row: list[str], cols: dict[str, int], report: SurveyData) -> None:
    if not any(cell.strip() for cell in row):
        return

    identifier = _read(row, cols.get(_EXPORT_COL_IDENTIFIER))
    student_number = _read(row, cols.get(_EXPORT_COL_NUMBER))
    student_id = student_number or identifier
    if not student_id:
        report.warnings.append(
            "survey export row without student_identifier or student_number; skipped"
        )
        return

    if student_id in {s.student_id for s in report.students}:
        _flag_duplicate_student(report, student_id, identifier)
        return

    preferences, tiers = _export_preferences_and_tiers(row, cols, student_id, report)
    _flag_missing_preferences(report, student_id, preferences)
    forced = _read(row, cols.get(_EXPORT_COL_FORCED))
    banned_raw = _read(row, cols.get(_EXPORT_COL_BANNED))
    banned = tuple(parse_banned_list(banned_raw))

    report.students.append(
        Student(
            student_id=student_id,
            response_id=_read(row, cols.get(_EXPORT_COL_RESPONSE)) or identifier,
            first_name=_read(row, cols.get("first_name")),
            last_name=_read(row, cols.get("last_name")),
            email=_read(row, cols.get("email")),
            student_number=student_number,
            thesis_year=_read(row, cols.get("thesis_year")),
            wants_thesis_this_year=True,
            preferences=preferences,
            comment=_read(row, cols.get(_EXPORT_COL_COMMENT)),
            forced_topic=forced or None,
            banned_topics=banned,
            cost_overrides={},
            pref_tiers=tiers,
        )
    )


def _export_preferences_and_tiers(
    row: list[str], cols: dict[str, int], student_id: str, report: SurveyData
) -> tuple[tuple[str, ...], tuple[int, ...]]:
    n_prefs = 0
    while preference_column(n_prefs + 1) in cols:
        n_prefs += 1
    slot_codes = [_read(row, cols.get(preference_column(i))) for i in range(1, n_prefs + 1)]
    tiers_raw = [_read(row, cols.get(tier_column(i))) for i in range(1, n_prefs + 1)]
    for position, code in enumerate(slot_codes):
        if not code and any(slot_codes[position + 1 :]):
            report.warnings.append(
                f"student '{student_id}': empty preference column before a filled "
                "one; preferences compacted"
            )
            break
    for position, code in enumerate(slot_codes):
        if not code and tiers_raw[position]:
            report.warnings.append(
                f"student '{student_id}': tier{position + 1} set without "
                f"preference {position + 1}; ignored"
            )

    filled = [slot for slot, code in enumerate(slot_codes) if code]
    preferences = tuple(slot_codes[slot] for slot in filled)
    filled_tiers = [tiers_raw[slot] for slot in filled]
    for position, raw in enumerate(filled_tiers):
        tier = parse_int(raw)
        if raw and (tier is None or tier < 1):
            report.warnings.append(
                f"student '{student_id}': tier{filled[position] + 1} {raw!r} is not a "
                f"positive integer; using {position + 1}"
            )
            filled_tiers[position] = ""
    return preferences, decode_tiers(filled_tiers)


def _read(row: list[str], idx: int | None) -> str:
    return restore_formula(_cell(row, idx))
