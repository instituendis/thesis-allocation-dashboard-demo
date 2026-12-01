from __future__ import annotations

import csv
import io
import re
from collections.abc import Sequence
from typing import Final

from thesis_allocation.engine.entities import Coach, Student, Topic
from thesis_allocation.engine.labels import capacity_display
from thesis_allocation.io.grid import parse_int
from thesis_allocation.io.ods import (
    OdsCell,
    OdsSheet,
    fit_column_widths,
    neutralise_formula,
    write_ods_bytes,
)

__all__ = [
    "ADJUSTMENT_COLUMN_ALIASES",
    "ADJUSTMENT_COLUMNS",
    "COMMENTS_COLUMN",
    "IDENTIFIER_COLUMN",
    "IDENTITY_COLUMNS",
    "PREFERENCE_COLUMNS",
    "RESPONSE_ID_COLUMN",
    "STUDENT_NUMBER_COLUMN",
    "SURVEY_EXPORT_HEADER",
    "SURVEY_EXPORT_SHEET",
    "TIER_COLUMNS",
    "TOPIC_REFERENCE_HEADER",
    "TOPIC_REFERENCE_SHEET",
    "aligned_tiers",
    "count_preference_columns",
    "decode_tiers",
    "encode_tiers",
    "parse_banned_list",
    "preference_column",
    "preference_slot_count",
    "student_label",
    "student_labels",
    "survey_export_csv_bytes",
    "survey_export_header",
    "survey_export_ods_bytes",
    "survey_export_rows",
    "tier_column",
    "topic_reference_csv_bytes",
    "topic_reference_rows",
]

SURVEY_EXPORT_SHEET: Final = "survey responses"
IDENTIFIER_COLUMN: Final = "student_identifier"
STUDENT_NUMBER_COLUMN: Final = "student_number"
RESPONSE_ID_COLUMN: Final = "response_id"
PREFERENCE_COLUMNS: Final = (
    "first_preference",
    "second_preference",
    "third_preference",
    "fourth_preference",
    "fifth_preference",
)
TIER_COLUMNS: Final = tuple(f"tier{i}" for i in range(1, len(PREFERENCE_COLUMNS) + 1))
IDENTITY_COLUMNS: Final = ("first_name", "last_name", "email", "thesis_year")
ADJUSTMENT_COLUMNS: Final = ("forced_topic", "banned_topics")
ADJUSTMENT_COLUMN_ALIASES: Final = {
    canonical: canonical.replace("_", " ") for canonical in ADJUSTMENT_COLUMNS
}
COMMENTS_COLUMN: Final = "comments"
_PLACEHOLDER_COLUMNS: Final = ("assigned_topic", "assigned_coach", "department_id")
_LEFT_ALIGNED_COLUMNS: Final = frozenset(
    {STUDENT_NUMBER_COLUMN, "student", "first_name", "last_name", "email", COMMENTS_COLUMN}
)
SURVEY_EXPORT_HEADER: Final = (
    IDENTIFIER_COLUMN,
    STUDENT_NUMBER_COLUMN,
    "student",
    RESPONSE_ID_COLUMN,
    *IDENTITY_COLUMNS,
    *PREFERENCE_COLUMNS,
    *TIER_COLUMNS,
    *ADJUSTMENT_COLUMNS,
    COMMENTS_COLUMN,
    *_PLACEHOLDER_COLUMNS,
)


TOPIC_REFERENCE_SHEET: Final = "topic reference"
TOPIC_REFERENCE_HEADER: Final = ("topic_code", "title", "coaches", "capacity")


def preference_column(slot: int) -> str:
    if slot <= len(PREFERENCE_COLUMNS):
        return PREFERENCE_COLUMNS[slot - 1]
    return f"preference_{slot}"


def tier_column(slot: int) -> str:
    return f"tier{slot}"


def preference_slot_count(students: Sequence[Student]) -> int:
    return max([len(PREFERENCE_COLUMNS), *(len(s.preferences) for s in students)])


def survey_export_header(n_prefs: int = len(PREFERENCE_COLUMNS)) -> tuple[str, ...]:
    slots = range(1, n_prefs + 1)
    return (
        IDENTIFIER_COLUMN,
        STUDENT_NUMBER_COLUMN,
        "student",
        RESPONSE_ID_COLUMN,
        *IDENTITY_COLUMNS,
        *(preference_column(i) for i in slots),
        *(tier_column(i) for i in slots),
        *ADJUSTMENT_COLUMNS,
        COMMENTS_COLUMN,
        *_PLACEHOLDER_COLUMNS,
    )


def count_preference_columns(names: Sequence[str]) -> int:
    folded = {name.strip().casefold() for name in names}
    count = 0
    while preference_column(count + 1).casefold() in folded:
        count += 1
    return count


def student_label(identifier: str, student: Student) -> str:
    return f"{identifier}_{student.first_name}"


def _number_order(student: Student) -> tuple[int, int, str, str]:
    number = student.student_number.strip()
    if number.isascii() and number.isdigit():
        return (0, int(number), "", student.student_id)
    if number:
        return (1, 0, number, student.student_id)
    return (2, 0, "", student.student_id)


def _numbered(students: Sequence[Student]) -> list[tuple[str, Student]]:
    return [
        (f"s{number:03d}", student)
        for number, student in enumerate(sorted(students, key=_number_order), start=1)
    ]


def student_labels(students: Sequence[Student]) -> dict[str, str]:
    return {s.student_id: student_label(identifier, s) for identifier, s in _numbered(students)}


def aligned_tiers(student: Student) -> tuple[int, ...]:
    return student.pref_tiers if len(student.pref_tiers) == len(student.preferences) else ()


def encode_tiers(student: Student, limit: int | None = len(PREFERENCE_COLUMNS)) -> tuple[int, ...]:
    tiers = aligned_tiers(student)
    n_slots = len(student.preferences) if limit is None else min(len(student.preferences), limit)
    return tuple(tiers[i] if tiers else i + 1 for i in range(n_slots))


def decode_tiers(cells: Sequence[str]) -> tuple[int, ...]:
    if not any(cell.strip() for cell in cells):
        return ()
    values = tuple(
        tier if tier is not None else slot
        for slot, tier in ((position + 1, parse_int(cell)) for position, cell in enumerate(cells))
    )
    if values == tuple(range(1, len(values) + 1)):
        return ()
    return values


def parse_banned_list(text: str) -> list[str]:
    return [item.strip() for item in re.split(r"[,;]", text) if item.strip()]


def survey_export_rows(students: Sequence[Student], n_prefs: int | None = None) -> list[list[str]]:
    if n_prefs is None:
        n_prefs = preference_slot_count(students)
    rows: list[list[str]] = []
    for identifier, student in _numbered(students):
        prefs = [code.lower() for code in student.preferences]
        prefs += [""] * (n_prefs - len(prefs))
        tier_cells = [str(value) for value in encode_tiers(student, None)]
        tier_cells += [""] * (n_prefs - len(tier_cells))
        cells = [
            identifier,
            student.student_number,
            student_label(identifier, student),
            student.response_id,
            student.first_name,
            student.last_name,
            student.email,
            student.thesis_year,
            *prefs,
            *tier_cells,
            student.forced_topic or "",
            ", ".join(student.banned_topics),
            student.comment,
            *([""] * len(_PLACEHOLDER_COLUMNS)),
        ]
        rows.append([neutralise_formula(cell) for cell in cells])
    return rows


def topic_reference_rows(topics: Sequence[Topic], coaches: Sequence[Coach] = ()) -> list[list[str]]:
    names = {c.coach_id: c.name or c.coach_id for c in coaches}
    rows = [
        [
            topic.survey_code.lower(),
            topic.title,
            "; ".join(names.get(cid, cid) for cid in topic.coach_ids),
            capacity_display(topic.capacity),
        ]
        for topic in topics
    ]
    return [[neutralise_formula(cell) for cell in row] for row in rows]


def topic_reference_csv_bytes(topics: Sequence[Topic], coaches: Sequence[Coach] = ()) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(TOPIC_REFERENCE_HEADER)
    writer.writerows(topic_reference_rows(topics, coaches))
    return buffer.getvalue().encode("utf-8")


def survey_export_csv_bytes(students: Sequence[Student]) -> bytes:
    n_prefs = preference_slot_count(students)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(survey_export_header(n_prefs))
    writer.writerows(survey_export_rows(students, n_prefs))
    return buffer.getvalue().encode("utf-8")


def survey_export_ods_bytes(
    students: Sequence[Student],
    topics: Sequence[Topic] | None = None,
    coaches: Sequence[Coach] = (),
) -> bytes:
    n_prefs = preference_slot_count(students)
    header = survey_export_header(n_prefs)
    centered = [h not in _LEFT_ALIGNED_COLUMNS for h in header]
    rows: list[list[OdsCell]] = [[OdsCell(value=h, bold=True, centered=True) for h in header]]
    rows += [
        [OdsCell(value=cell or None, centered=c) for cell, c in zip(row, centered, strict=True)]
        for row in survey_export_rows(students, n_prefs)
    ]
    sheets = [OdsSheet(name=SURVEY_EXPORT_SHEET, rows=rows, column_widths=fit_column_widths(rows))]
    if topics:
        ref_rows: list[list[OdsCell]] = [
            [OdsCell(value=h, bold=True) for h in TOPIC_REFERENCE_HEADER]
        ]
        ref_rows += [
            [OdsCell(value=cell or None) for cell in row]
            for row in topic_reference_rows(topics, coaches)
        ]
        sheets.append(
            OdsSheet(
                name=TOPIC_REFERENCE_SHEET,
                rows=ref_rows,
                column_widths=fit_column_widths(ref_rows),
            )
        )
    return write_ods_bytes(sheets, "survey.ods")
