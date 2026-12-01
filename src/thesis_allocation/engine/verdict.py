from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from thesis_allocation.engine.config import CapacityConfig
from thesis_allocation.engine.entities import Assignment, Student, Topic
from thesis_allocation.engine.results import AllocationMetrics
from thesis_allocation.vocabulary import natural_sort_key

FindingKind = Literal[
    "topic_overfilled",
    "coach_overfilled",
    "department_below_min",
    "department_above_max",
    "department_soft_overflow",
    "department_unenforced_overflow",
    "forced_mismatch",
    "banned_assigned",
    "missing_rows",
    "unknown_students",
    "unknown_topics",
    "topic_shortfall",
    "topic_target",
    "coach_shortfall",
    "coach_target",
    "worse_ranks",
    "off_preferences",
]

WORSE_RANK_FROM = 3


@dataclass(frozen=True)
class Finding:
    kind: FindingKind
    subject: str = ""
    assigned: int = 0
    limit: int | None = None
    amount: int = 0
    ids: tuple[str, ...] = ()
    expected: str | None = None
    topic: str | None = None
    penalty: int | None = None


def allocation_findings(
    students: Sequence[Student],
    topics: Sequence[Topic],
    assignments: Sequence[Assignment],
    metrics: AllocationMetrics,
    capacity: CapacityConfig | None = None,
) -> tuple[Finding, ...]:
    soft_max = (
        capacity is not None and capacity.enforce_dept_max and capacity.dept_max_mode == "soft"
    )
    unenforced_max = capacity is not None and not capacity.enforce_dept_max
    found: list[Finding] = []
    for tid in sorted(metrics.per_topic, key=natural_sort_key):
        info = metrics.per_topic[tid]
        assigned = int(info.get("assigned", 0))
        if info.get("overfilled"):
            found.append(
                Finding(
                    "topic_overfilled", tid, assigned=assigned, limit=int(info.get("capacity", 0))
                )
            )
        shortfall = int(info.get("shortfall") or 0)
        if shortfall:
            found.append(
                Finding(
                    "topic_shortfall",
                    tid,
                    assigned=assigned,
                    limit=int(info.get("min_capacity") or 0),
                    amount=shortfall,
                )
            )
        target = info.get("target")
        if target is not None and assigned != int(target):
            found.append(
                Finding(
                    "topic_target",
                    tid,
                    assigned=assigned,
                    limit=int(target),
                    amount=assigned - int(target),
                )
            )

    for cid in sorted(metrics.per_coach, key=natural_sort_key):
        info = metrics.per_coach[cid]
        assigned = int(info.get("assigned", 0))
        if info.get("overfilled"):
            found.append(
                Finding(
                    "coach_overfilled", cid, assigned=assigned, limit=int(info.get("capacity", 0))
                )
            )
        shortfall = int(info.get("shortfall") or 0)
        if shortfall:
            found.append(
                Finding(
                    "coach_shortfall",
                    cid,
                    assigned=assigned,
                    limit=int(info.get("min_capacity") or 0),
                    amount=shortfall,
                )
            )
        target = info.get("target")
        if target is not None and assigned != int(target):
            found.append(
                Finding(
                    "coach_target",
                    cid,
                    assigned=assigned,
                    limit=int(target),
                    amount=assigned - int(target),
                )
            )

    for did in sorted(metrics.per_department, key=natural_sort_key):
        info = metrics.per_department[did]
        assigned = int(info.get("assigned", 0))
        dmin, dmax = info.get("desired_min"), info.get("desired_max")
        if dmin is not None and assigned < int(dmin):
            found.append(Finding("department_below_min", did, assigned=assigned, limit=int(dmin)))
        if dmax is not None and assigned > int(dmax):
            if soft_max and capacity is not None:
                found.append(
                    Finding(
                        "department_soft_overflow",
                        did,
                        assigned=assigned,
                        limit=int(dmax),
                        amount=assigned - int(dmax),
                        penalty=int(capacity.dept_overflow_penalty),
                    )
                )
            elif unenforced_max:
                found.append(
                    Finding(
                        "department_unenforced_overflow",
                        did,
                        assigned=assigned,
                        limit=int(dmax),
                        amount=assigned - int(dmax),
                    )
                )
            else:
                found.append(
                    Finding("department_above_max", did, assigned=assigned, limit=int(dmax))
                )

    assignment_topic_of = {a.student_id: a.topic_id for a in assignments}
    for student in sorted(students, key=lambda s: natural_sort_key(s.student_id)):
        topic_id = assignment_topic_of.get(student.student_id)
        if student.forced_topic is not None and student.forced_topic != topic_id:
            found.append(
                Finding(
                    "forced_mismatch",
                    student.student_id,
                    expected=student.forced_topic,
                    topic=topic_id,
                )
            )
        if topic_id is not None and topic_id in student.banned_topics:
            found.append(Finding("banned_assigned", student.student_id, topic=topic_id))

    known_students = {s.student_id for s in students}
    known_topics = {t.topic_id for t in topics}
    assigned_students = {a.student_id for a in assignments}
    assignment_topics = {a.topic_id for a in assignments}

    missing = tuple(sorted(known_students - assigned_students, key=natural_sort_key))
    if missing:
        found.append(Finding("missing_rows", ids=missing, amount=len(missing)))
    unknown_students = tuple(sorted(assigned_students - known_students, key=natural_sort_key))
    if unknown_students:
        found.append(
            Finding("unknown_students", ids=unknown_students, amount=len(unknown_students))
        )
    unknown_topics = tuple(sorted(assignment_topics - known_topics, key=natural_sort_key))
    if unknown_topics:
        found.append(Finding("unknown_topics", ids=unknown_topics, amount=len(unknown_topics)))

    worse = tuple(
        a.student_id
        for a in assignments
        if a.preference_rank is not None and a.preference_rank >= WORSE_RANK_FROM
    )
    if worse:
        found.append(Finding("worse_ranks", limit=WORSE_RANK_FROM, amount=len(worse), ids=worse))
    off_preferences = tuple(sorted(metrics.students_off_preferences or [], key=natural_sort_key))
    if off_preferences:
        found.append(Finding("off_preferences", amount=len(off_preferences), ids=off_preferences))
    return tuple(found)
