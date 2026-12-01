from __future__ import annotations

import csv
import io
from collections.abc import Mapping, Sequence
from typing import Final

from thesis_allocation.engine.attribution import resolve_supervision, supervising_coaches
from thesis_allocation.engine.entities import Assignment, Coach, Department, Student, Topic
from thesis_allocation.engine.fills import compute_fills
from thesis_allocation.io.ods import neutralise_formula

__all__ = [
    "ASSIGNMENTS_HEADER",
    "COACH_ROSTER_HEADER",
    "DEPARTMENT_SUMMARY_HEADER",
    "EXPLANATIONS_HEADER",
    "assignment_export_csv_bytes",
    "assignment_export_rows",
    "coach_roster_csv_bytes",
    "coach_roster_rows",
    "department_summary_csv_bytes",
    "department_summary_rows",
    "explanation_csv_bytes",
]

ASSIGNMENTS_HEADER: Final = (
    "student_id",
    "display_name",
    "topic_id",
    "rank",
    "effective_cost",
)
COACH_ROSTER_HEADER: Final = ("coach_id", "student_id", "topic_id", "supervising")
DEPARTMENT_SUMMARY_HEADER: Final = (
    "department_id",
    "assigned",
    "target",
    "fill_pct",
    "deviation",
)


def _csv_bytes(header: Sequence[str], rows: Sequence[Sequence[str]]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def assignment_export_rows(
    students: Sequence[Student], assignments: Sequence[Assignment]
) -> list[list[str]]:
    students_by_id = {s.student_id: s for s in students}
    rows: list[list[str]] = []
    for assignment in sorted(assignments, key=lambda a: a.student_id):
        student = students_by_id.get(assignment.student_id)
        display = student.display_name if student is not None else assignment.student_id
        rows.append(
            [
                neutralise_formula(assignment.student_id),
                neutralise_formula(display),
                neutralise_formula(assignment.topic_id),
                "" if assignment.preference_rank is None else str(assignment.preference_rank),
                str(assignment.effective_cost),
            ]
        )
    return rows


def assignment_export_csv_bytes(
    students: Sequence[Student], assignments: Sequence[Assignment]
) -> bytes:
    return _csv_bytes(ASSIGNMENTS_HEADER, assignment_export_rows(students, assignments))


def coach_roster_rows(
    topics: Sequence[Topic],
    assignments: Sequence[Assignment],
    coaches: Sequence[Coach] = (),
) -> list[list[str]]:
    topics_by_id = {t.topic_id: t for t in topics}
    supervision = resolve_supervision(
        assignments, topics_by_id, {c.coach_id: c.capacity for c in coaches}
    )
    rows: list[list[str]] = []
    for assignment in assignments:
        topic = topics_by_id.get(assignment.topic_id)
        if topic is None:
            continue
        for coach_id in supervising_coaches(assignment, topic, supervision):
            rows.append(
                [
                    neutralise_formula(coach_id),
                    neutralise_formula(assignment.student_id),
                    neutralise_formula(assignment.topic_id),
                    str(coach_id == assignment.coach_id),
                ]
            )
    rows.sort()
    return rows


def coach_roster_csv_bytes(
    topics: Sequence[Topic],
    assignments: Sequence[Assignment],
    coaches: Sequence[Coach] = (),
) -> bytes:
    return _csv_bytes(COACH_ROSTER_HEADER, coach_roster_rows(topics, assignments, coaches))


def department_summary_rows(
    topics: Sequence[Topic],
    departments: Sequence[Department],
    assignments: Sequence[Assignment],
) -> list[list[str]]:
    fills = compute_fills(topics, [], departments, assignments).departments
    rows: list[list[str]] = []
    for department_id in sorted(fills):
        fill = fills[department_id]
        target = fill.target
        fill_pct = round(100.0 * fill.assigned / target, 1) if target else None
        rows.append(
            [
                neutralise_formula(department_id),
                str(fill.assigned),
                "" if target is None else str(target),
                "" if fill_pct is None else str(fill_pct),
                "" if target is None else str(fill.assigned - target),
            ]
        )
    return rows


def department_summary_csv_bytes(
    topics: Sequence[Topic],
    departments: Sequence[Department],
    assignments: Sequence[Assignment],
) -> bytes:
    return _csv_bytes(
        DEPARTMENT_SUMMARY_HEADER, department_summary_rows(topics, departments, assignments)
    )


EXPLANATIONS_HEADER: Final = (
    "student_id",
    "student",
    "topic",
    "title",
    "rank",
    "forced",
    "blocked",
    "explanation",
)


def explanation_csv_bytes(
    rows: Sequence[Mapping[str, object]],
    *,
    lineterminator: str = "\n",
) -> bytes:
    if not rows and lineterminator == "\n":
        return b"\n"
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator=lineterminator)
    writer.writerow(EXPLANATIONS_HEADER)
    writer.writerows(
        [
            [
                neutralise_formula(value) if isinstance(value, str) else value
                for value in (row[column] for column in EXPLANATIONS_HEADER)
            ]
            for row in rows
        ]
    )
    return buffer.getvalue().encode("utf-8")
