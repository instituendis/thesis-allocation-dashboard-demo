from __future__ import annotations

import dataclasses
from collections.abc import Sequence
from typing import TYPE_CHECKING

from thesis_allocation.engine.entities import Assignment, Student, Topic
from thesis_allocation.engine.prefs import rank_of

if TYPE_CHECKING:
    from thesis_allocation.app.session import RunRecord

__all__ = [
    "Move",
    "RunAssignmentDiff",
    "assignments_diff",
    "compact_rank",
    "rank_change_cell",
    "run_assignment_diff",
]


@dataclasses.dataclass(frozen=True)
class Move:
    student_id: str
    from_topic_id: str
    to_topic_id: str
    from_rank: int | None
    to_rank: int | None

    @property
    def rank_delta(self) -> int | None:
        if self.from_rank is None or self.to_rank is None:
            return None
        return self.to_rank - self.from_rank


@dataclasses.dataclass(frozen=True)
class RunAssignmentDiff:
    moves: tuple[Move, ...]
    newly_assigned: tuple[str, ...]
    dropped: tuple[str, ...]

    @property
    def is_empty(self) -> bool:
        return not (self.moves or self.newly_assigned or self.dropped)


def _tier_rank(
    students_by_id: dict[str, Student],
    topics_by_id: dict[str, Topic],
    assignment: Assignment,
    mode: str,
) -> int | None:
    student = students_by_id.get(assignment.student_id)
    if student is None or assignment.topic_id not in topics_by_id:
        return None
    return rank_of(student, assignment.topic_id, mode=mode)


def run_assignment_diff(
    students: list[Student],
    topics_by_id: dict[str, Topic],
    run_a: RunRecord,
    run_b: RunRecord,
) -> RunAssignmentDiff:
    return assignments_diff(
        students,
        topics_by_id,
        run_a.assignments,
        run_b.assignments,
        mode_a=run_a.config.costs.tier_rank_mode,
        mode_b=run_b.config.costs.tier_rank_mode,
    )


def assignments_diff(
    students: list[Student],
    topics_by_id: dict[str, Topic],
    assignments_a: Sequence[Assignment],
    assignments_b: Sequence[Assignment],
    *,
    mode_a: str = "competition",
    mode_b: str = "competition",
) -> RunAssignmentDiff:
    students_by_id = {s.student_id: s for s in students}
    by_a = {a.student_id: a for a in assignments_a}
    by_b = {a.student_id: a for a in assignments_b}

    moves: list[Move] = []
    for student_id in by_a.keys() & by_b.keys():
        a, b = by_a[student_id], by_b[student_id]
        if a.topic_id == b.topic_id:
            continue
        moves.append(
            Move(
                student_id=student_id,
                from_topic_id=a.topic_id,
                to_topic_id=b.topic_id,
                from_rank=_tier_rank(students_by_id, topics_by_id, a, mode_a),
                to_rank=_tier_rank(students_by_id, topics_by_id, b, mode_b),
            )
        )
    moves.sort(key=_move_sort_key)
    return RunAssignmentDiff(
        moves=tuple(moves),
        newly_assigned=tuple(sorted(by_b.keys() - by_a.keys())),
        dropped=tuple(sorted(by_a.keys() - by_b.keys())),
    )


def _move_sort_key(move: Move) -> tuple[int, str]:
    delta = move.rank_delta
    return (-(abs(delta)) if delta is not None else 1, move.student_id)


def compact_rank(rank: int | None) -> str:
    if rank is None:
        return "unranked"
    suffix = "th" if 10 <= rank % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(rank % 10, "th")
    return f"{rank}{suffix}"


def rank_change_cell(rank_a: int | None, rank_b: int | None) -> str:
    text = f"{compact_rank(rank_a)} → {compact_rank(rank_b)}"
    if rank_a is not None and rank_b is not None:
        if rank_b < rank_a:
            return f"{text} 🟢"
        if rank_b > rank_a:
            return f"{text} 🔴"
    return text
