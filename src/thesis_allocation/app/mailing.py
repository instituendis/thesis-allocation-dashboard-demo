from __future__ import annotations

import csv
import io
from collections.abc import Mapping, Sequence
from typing import Final

from thesis_allocation.engine.attribution import (
    Supervision,
    resolve_supervision,
    supervising_coaches,
)
from thesis_allocation.engine.entities import Assignment, Coach, Student, Topic
from thesis_allocation.engine.explain import StudentExplanation, ordinal
from thesis_allocation.engine.prefs import rank_of
from thesis_allocation.io.ods import neutralise_formula
from thesis_allocation.vocabulary import natural_sort_key

__all__ = [
    "COACH_LIST_HEADER",
    "LETTER_SEPARATOR",
    "SWAP_CONTACT_LINE",
    "coach_list_csv_bytes",
    "coach_list_rows",
    "letters_text",
    "rank_label",
    "student_letters",
]

COACH_LIST_HEADER: Final = (
    "coach_id",
    "coach_name",
    "coach_email",
    "student_id",
    "student_name",
    "student_email",
    "topic_id",
    "topic_title",
    "rank_label",
    "supervising",
)

LETTER_SEPARATOR: Final = "=" * 62

SWAP_CONTACT_LINE: Final = (
    "If you would like to swap to another topic, or have any questions about "
    "this allocation, please contact the programme coordinator."
)


def rank_label(student: Student, topic_id: str, *, mode: str = "competition") -> str:
    rank = rank_of(student, topic_id, mode=mode)
    return "unranked" if rank is None else f"{ordinal(rank)} choice"


def _capacities(supervising: Mapping[str, Coach]) -> dict[str, int]:
    return {
        cid: capacity
        for cid, coach in supervising.items()
        if (capacity := getattr(coach, "capacity", None)) is not None
    }


def coach_list_rows(
    students: Sequence[Student],
    topics_by_id: Mapping[str, Topic],
    assignments: Sequence[Assignment],
    supervising: Mapping[str, Coach],
    *,
    mode: str = "competition",
) -> list[dict[str, object]]:
    students_by_id = {s.student_id: s for s in students}
    supervision = resolve_supervision(assignments, topics_by_id, _capacities(supervising))
    rows: list[dict[str, object]] = []
    for assignment in assignments:
        topic = topics_by_id.get(assignment.topic_id)
        if topic is None:
            continue
        student = students_by_id.get(assignment.student_id)
        for coach_id in supervising_coaches(assignment, topic, supervision):
            coach = supervising.get(coach_id)
            rows.append(
                {
                    "coach_id": coach_id,
                    "coach_name": coach.name if coach is not None else coach_id,
                    "coach_email": (
                        (getattr(coach, "email", "") or "") if coach is not None else ""
                    ),
                    "student_id": assignment.student_id,
                    "student_name": (
                        student.display_name if student is not None else assignment.student_id
                    ),
                    "student_email": student.email if student is not None else "",
                    "topic_id": topic.topic_id,
                    "topic_title": topic.title,
                    "rank_label": (
                        rank_label(student, topic.topic_id, mode=mode)
                        if student is not None
                        else "unranked"
                    ),
                    "supervising": coach_id == assignment.coach_id,
                }
            )
    rows.sort(
        key=lambda row: (
            natural_sort_key(str(row["coach_id"])),
            natural_sort_key(str(row["student_id"])),
        )
    )
    return rows


def _rank_sentence(student: Student, topic_id: str, *, mode: str) -> str:
    rank = rank_of(student, topic_id, mode=mode)
    if rank is None:
        return "The topic was a topic you had not ranked."
    if rank == 1:
        return "The topic was your 1st choice."
    return f"The topic was a topic you ranked {ordinal(rank)}."


def _coach_names(
    assignment: Assignment,
    topic: Topic,
    supervising: Mapping[str, Coach],
    supervision: Supervision,
) -> str:
    names = []
    for coach_id in supervising_coaches(assignment, topic, supervision):
        coach = supervising.get(coach_id)
        names.append(coach.name if coach is not None else coach_id)
    return ", ".join(names) if names else "no supervising coach recorded"


def student_letters(
    students: Sequence[Student],
    topics_by_id: Mapping[str, Topic],
    assignments: Sequence[Assignment],
    supervising: Mapping[str, Coach],
    explanations: Mapping[str, StudentExplanation],
    *,
    mode: str = "competition",
) -> list[str]:
    assignments_by_student = {a.student_id: a for a in assignments}
    supervision = resolve_supervision(assignments, topics_by_id, _capacities(supervising))
    letters: list[str] = []
    for student in sorted(students, key=lambda s: s.student_id):
        assignment = assignments_by_student.get(student.student_id)
        topic = topics_by_id.get(assignment.topic_id) if assignment is not None else None
        explanation = explanations.get(student.student_id)
        lines: list[str] = [f"Dear {student.display_name},"]
        if assignment is None or topic is None:
            lines += ["", "You are not yet allocated a thesis topic."]
        else:
            lines += [
                "",
                f'You have been allocated the thesis topic "{topic.title}" '
                f"({topic.topic_id}), supervised by "
                f"{_coach_names(assignment, topic, supervising, supervision)}.",
                _rank_sentence(student, topic.topic_id, mode=mode),
            ]
        if explanation is not None:
            lines += [explanation.summary]
        lines += ["", SWAP_CONTACT_LINE]
        letters.append("\n".join(lines))
    return letters


def letters_text(letters: Sequence[str]) -> str:
    return "\n\n".join(f"{LETTER_SEPARATOR}\n{letter}" for letter in letters)


def coach_list_csv_bytes(rows: Sequence[Mapping[str, object]]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(COACH_LIST_HEADER)
    writer.writerows(
        [
            [
                neutralise_formula(value) if isinstance(value, str) else value
                for value in (row[column] for column in COACH_LIST_HEADER)
            ]
            for row in rows
        ]
    )
    return buffer.getvalue().encode("utf-8")
