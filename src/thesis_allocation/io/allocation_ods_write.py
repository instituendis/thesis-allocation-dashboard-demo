from __future__ import annotations

from collections.abc import Sequence

from thesis_allocation.engine.entities import (
    Assignment,
    Coach,
    Department,
    Student,
    Topic,
    is_unconstrained,
)
from thesis_allocation.engine.results import AllocationMetrics
from thesis_allocation.io.allocation_schema import (
    CHOICE_COLUMNS,
    COSUPERVISOR_COLUMN,
    DASHBOARD,
    DASHBOARD_SHEET,
    PREF_COLUMNS,
    RANK_COLUMNS,
    STUDENTS,
    STUDENTS_SHEET,
    SUMMARY_LABELS,
    TIER_COLUMNS,
    TOPICS,
    TOPICS_SHEET,
    SheetSchema,
)
from thesis_allocation.io.ods import OdsCell, OdsSheet, neutralise_formula
from thesis_allocation.io.survey_export import (
    ADJUSTMENT_COLUMN_ALIASES,
    encode_tiers,
    student_labels,
)

_WARN_BACKGROUND = "#FFE0E0"
_ASSIGNED_LETTER = DASHBOARD.letter("assigned_topic")


def _countif_range(n_assignments: int) -> str:
    last_row = max(n_assignments, 1) + 1
    return f"[$'{DASHBOARD_SHEET}'.${_ASSIGNED_LETTER}$2:.${_ASSIGNED_LETTER}${last_row}]"


_STAT_LABELS = (("1", "1st"), ("2", "2nd"), ("3", "3rd"), ("4", "4th"), ("5", "5th"))


def _build_sheets(
    students: Sequence[Student],
    topics: Sequence[Topic],
    coaches: Sequence[Coach],
    departments: Sequence[Department],
    assignments: Sequence[Assignment],
    metrics: AllocationMetrics,
) -> list[OdsSheet]:
    return [
        OdsSheet(name=DASHBOARD_SHEET, rows=_dashboard_rows(students, topics, assignments)),
        OdsSheet(name=TOPICS_SHEET, rows=_topics_rows(topics, coaches, departments, assignments)),
        OdsSheet(name=STUDENTS_SHEET, rows=_students_rows(students, topics, assignments, metrics)),
    ]


# SECURITY: every string cell goes through neutralise_formula (CWE-1236).
def _text(value: str) -> OdsCell:
    return OdsCell(value=neutralise_formula(value))


def _number(value: int | float | None) -> OdsCell:
    return OdsCell() if value is None else OdsCell(value=value)


def _cap_cell(value: int | None) -> OdsCell:
    if value is None or is_unconstrained(value):
        return _text("-")
    return _number(value)


def _cosupervisor_cell(coaches: Sequence[Coach]) -> OdsCell:
    if not coaches:
        return OdsCell()

    def part(value: int | None) -> str:
        return "-" if value is None or is_unconstrained(value) else str(value)

    entries = (
        f"{c.coach_id}={part(c.capacity)}/{c.min_capacity}/{part(c.target)}" for c in coaches
    )
    return _text("; ".join(entries))


def _flag(value: bool) -> OdsCell:
    return _text("TRUE") if value else OdsCell()


def _header_row(schema: SheetSchema) -> list[OdsCell]:
    return [OdsCell(value=h, bold=True) for h in schema.header]


def _dashboard_rows(
    students: Sequence[Student],
    topics: Sequence[Topic],
    assignments: Sequence[Assignment],
) -> list[list[OdsCell]]:
    topics_by_id = {t.topic_id: t for t in topics}
    labels = student_labels(students)
    by_id = {s.student_id: s for s in students}
    rows: list[list[OdsCell]] = [_header_row(DASHBOARD)]

    assigned_ids = {a.student_id for a in assignments}
    for assignment in sorted(assignments, key=lambda a: a.student_id):
        topic = topics_by_id.get(assignment.topic_id)
        if assignment.coach_id is not None:
            coach_id = assignment.coach_id
        elif topic is not None and len(topic.coach_ids) == 1:
            coach_id = topic.coach_ids[0]
        else:
            coach_id = ""
        rows.append(
            DASHBOARD.row(
                {
                    "student": _text(labels.get(assignment.student_id, assignment.student_id)),
                    "assigned_topic": _text(assignment.topic_id),
                    "assigned_coach": _text(coach_id),
                    "department_id": _text(topic.department_id if topic is not None else ""),
                    "preference_rank": _number(assignment.preference_rank),
                    "effective_cost": _number(assignment.effective_cost),
                    "forced": _flag(assignment.forced),
                    "via_topic_overflow": _flag(assignment.via_topic_overflow),
                    "via_coach_overflow": _flag(assignment.via_coach_overflow),
                    **_rank_cells(by_id.get(assignment.student_id)),
                }
            )
        )

    unassigned = sorted(
        (s for s in students if s.student_id not in assigned_ids),
        key=lambda s: s.student_id,
    )
    for student in unassigned:
        blank = {key: OdsCell() for key in DASHBOARD.keys}
        rows.append(
            DASHBOARD.row(
                {
                    **blank,
                    "student": _text(labels.get(student.student_id, student.student_id)),
                    **_rank_cells(student),
                }
            )
        )
    return rows


def _rank_cells(student: Student | None) -> dict[str, OdsCell]:
    prefs = list(student.preferences[: len(RANK_COLUMNS)]) if student is not None else []
    cells = [_text(pid) for pid in prefs] + [
        OdsCell() for _ in range(len(RANK_COLUMNS) - len(prefs))
    ]
    return dict(zip(RANK_COLUMNS, cells, strict=True))


def _topics_rows(
    topics: Sequence[Topic],
    coaches: Sequence[Coach],
    departments: Sequence[Department],
    assignments: Sequence[Assignment],
) -> list[list[OdsCell]]:
    counts: dict[str, int] = {}
    for assignment in assignments:
        counts[assignment.topic_id] = counts.get(assignment.topic_id, 0) + 1
    coaches_by_id = {c.coach_id: c for c in coaches}
    depts_by_id = {d.department_id: d for d in departments}
    sole_ids = {t.coach_ids[0] for t in topics if len(t.coach_ids) == 1}
    cosupervisor_only = {
        cid for t in topics if len(t.coach_ids) > 1 for cid in t.coach_ids if cid not in sole_ids
    }
    id_col = TOPICS.letter("topic_id")
    cap_col = TOPICS.letter("topic_max")
    alloc_col = TOPICS.letter("allocated")
    remain_col = TOPICS.letter("remaining")
    dept_col = TOPICS.letter("department_id")

    rows: list[list[OdsCell]] = [_header_row(TOPICS)]
    last_data_row = len(topics) + 1

    for row_index, topic in enumerate(topics, start=2):
        allocated = counts.get(topic.topic_id, 0)
        coach_names = ", ".join(
            coaches_by_id[cid].name if cid in coaches_by_id else cid for cid in topic.coach_ids
        )
        dept = depts_by_id.get(topic.department_id)
        sole_coach = coaches_by_id.get(topic.coach_ids[0]) if len(topic.coach_ids) == 1 else None
        overfill = not is_unconstrained(topic.capacity) and allocated > topic.capacity
        cosupervisors = []
        if len(topic.coach_ids) > 1:
            for cid in topic.coach_ids:
                if cid in cosupervisor_only and cid in coaches_by_id:
                    cosupervisors.append(coaches_by_id[cid])
                    cosupervisor_only.discard(cid)
        rows.append(
            TOPICS.row(
                {
                    "topic_id": _text(topic.topic_id),
                    "survey_code": _text(topic.survey_code),
                    "coaches": _text(coach_names),
                    "coach_ids": _text(", ".join(topic.coach_ids)),
                    "profile": _text(topic.profile),
                    "title": _text(topic.title),
                    "topic_max": _cap_cell(topic.capacity),
                    "topic_min": _number(topic.min_capacity),
                    "topic_target": _cap_cell(topic.target),
                    "coach_max": _cap_cell(sole_coach.capacity if sole_coach is not None else None),
                    "coach_min": _number(sole_coach.min_capacity if sole_coach is not None else 0)
                    if sole_coach is not None
                    else _text("-"),
                    "coach_target": _cap_cell(
                        sole_coach.target if sole_coach is not None else None
                    ),
                    "department_id": _text(topic.department_id),
                    "department_min": _number(dept.desired_min if dept is not None else None),
                    "department_max": _number(dept.desired_max if dept is not None else None),
                    "department_target": _cap_cell(dept.target if dept is not None else None),
                    "allocated": OdsCell(
                        value=allocated,
                        formula=(
                            f"of:=COUNTIF({_countif_range(len(assignments))};"
                            f"[.{id_col}{row_index}])"
                        ),
                    ),
                    "remaining": OdsCell(
                        value="-"
                        if is_unconstrained(topic.capacity)
                        else topic.capacity - allocated,
                        formula=(
                            f'of:=IF([.{cap_col}{row_index}]="-";"-";'
                            f"[.{cap_col}{row_index}]-[.{alloc_col}{row_index}])"
                        ),
                    ),
                    "overfill": OdsCell(
                        value="OVER" if overfill else "",
                        formula=(
                            f'of:=IF([.{cap_col}{row_index}]="-";"";'
                            f'IF([.{alloc_col}{row_index}]>[.{cap_col}{row_index}];"OVER";""))'
                        ),
                        background=_WARN_BACKGROUND if overfill else None,
                    ),
                    COSUPERVISOR_COLUMN: _cosupervisor_cell(cosupervisors),
                }
            )
        )

    total_cells: list[OdsCell] = [OdsCell(value=SUMMARY_LABELS["total"], bold=True)]
    total_cells += [OdsCell() for _ in range(TOPICS.index("allocated") - 1)]
    if topics:
        total_cells.append(
            OdsCell(
                value=sum(counts.values()),
                formula=f"of:=SUM([.{alloc_col}2:.{alloc_col}{last_data_row}])",
            )
        )
        total_cells.append(
            OdsCell(
                value=sum(
                    t.capacity - counts.get(t.topic_id, 0)
                    for t in topics
                    if not is_unconstrained(t.capacity)
                ),
                formula=f"of:=SUM([.{remain_col}2:.{remain_col}{last_data_row}])",
            )
        )
    total_cells.append(OdsCell())
    rows.append(total_cells)

    if departments:
        rows.append([])
        rows.append(
            [
                OdsCell(value=SUMMARY_LABELS[key], bold=True)
                for key in (
                    "department",
                    "department_min",
                    "department_max",
                    "department_target",
                    "allocated",
                )
            ]
        )
        header_row = len(topics) + 4
        for offset, dept in enumerate(departments):
            row_number = header_row + 1 + offset
            allocated = sum(
                counts.get(t.topic_id, 0) for t in topics if t.department_id == dept.department_id
            )
            dept_allocated = (
                OdsCell(
                    value=allocated,
                    formula=(
                        f"of:=SUMIF([.{dept_col}2:.{dept_col}{last_data_row}];[.A{row_number}];"
                        f"[.{alloc_col}2:.{alloc_col}{last_data_row}])"
                    ),
                )
                if topics
                else OdsCell()
            )
            rows.append(
                [
                    _text(dept.department_id),
                    _number(dept.desired_min),
                    _number(dept.desired_max),
                    _cap_cell(dept.target),
                    dept_allocated,
                ]
            )
    return rows


def _students_rows(
    students: Sequence[Student],
    topics: Sequence[Topic],
    assignments: Sequence[Assignment],
    metrics: AllocationMetrics,
) -> list[list[OdsCell]]:
    topics_by_id = {t.topic_id: t for t in topics}
    assignment_by_student = {a.student_id: a for a in assignments}

    header = _header_row(STUDENTS)
    header.append(OdsCell(value=SUMMARY_LABELS["stats"], bold=True))
    for key, label in _STAT_LABELS:
        header.append(OdsCell(value=f"{label}: {metrics.rank_distribution.get(key, 0)}"))
    header.append(OdsCell(value=f"unranked: {metrics.rank_distribution.get('unranked', 0)}"))
    rows: list[list[OdsCell]] = [header]

    n_choices = 5
    for student in sorted(students, key=lambda s: s.student_id):
        assignment = assignment_by_student.get(student.student_id)
        topic = topics_by_id.get(assignment.topic_id) if assignment is not None else None
        prefs = tuple(student.preferences)[:n_choices]
        choice_titles = [
            _text(topics_by_id[pid].title if pid in topics_by_id else "") for pid in prefs
        ] + [_text("") for _ in range(n_choices - len(prefs))]
        pref_ids = [_text(pid) for pid in prefs] + [
            _text("") for _ in range(n_choices - len(prefs))
        ]
        tier_values = encode_tiers(student)
        tier_cells = [_number(value) for value in tier_values] + [
            OdsCell() for _ in range(n_choices - len(tier_values))
        ]
        rows.append(
            STUDENTS.row(
                {
                    "name": _text(student.display_name),
                    "student_number": _text(student.student_number),
                    "email": _text(student.email),
                    "cohort": _text(student.thesis_year),
                    **dict(zip(CHOICE_COLUMNS, choice_titles, strict=True)),
                    "comment": _text(student.comment),
                    "assigned_title": _text(topic.title if topic is not None else "UNASSIGNED"),
                    "assigned_topic_id": _text(
                        assignment.topic_id if assignment is not None else ""
                    ),
                    **dict(zip(PREF_COLUMNS, pref_ids, strict=True)),
                    "rank": _number(assignment.preference_rank)
                    if assignment is not None
                    else OdsCell(),
                    "student id": _text(student.student_id),
                    **dict(zip(TIER_COLUMNS, tier_cells, strict=True)),
                    ADJUSTMENT_COLUMN_ALIASES["forced_topic"]: _text(student.forced_topic or ""),
                    ADJUSTMENT_COLUMN_ALIASES["banned_topics"]: _text(
                        ", ".join(student.banned_topics)
                    ),
                }
            )
        )
    return rows
