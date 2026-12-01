from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from thesis_allocation.engine.attribution import Supervision, resolve_supervision
from thesis_allocation.engine.config import CostConfig
from thesis_allocation.engine.costs import compute_costs
from thesis_allocation.engine.entities import (
    Assignment,
    Coach,
    Department,
    Student,
    Topic,
)
from thesis_allocation.engine.fills import Fills, compute_fills
from thesis_allocation.engine.prefs import rank_of


@dataclass(frozen=True)
class AllocationView:
    topics_by_id: dict[str, Topic]
    students_by_id: dict[str, Student]
    fills: Fills
    supervision: Supervision
    costs: CostConfig
    _student_costs: dict[str, dict[str, int]] = field(default_factory=dict, compare=False)

    def coach_of(self, assignment: Assignment) -> str | None:
        topic = self.topics_by_id.get(assignment.topic_id)
        if topic is None:
            return assignment.coach_id or None
        return self.supervision.coach_of(assignment, topic)

    def coaches_of(self, assignment: Assignment) -> tuple[str, ...]:
        topic = self.topics_by_id.get(assignment.topic_id)
        if topic is None:
            return ()
        return self.supervision.coaches_of(assignment, topic)

    def rank(self, assignment: Assignment) -> int | None:
        student = self.students_by_id.get(assignment.student_id)
        if student is None:
            return None
        return rank_of(student, assignment.topic_id, mode=self.costs.tier_rank_mode)

    def cost(self, assignment: Assignment) -> int:
        student = self.students_by_id.get(assignment.student_id)
        if student is None:
            return self.costs.unranked_cost
        table = self._student_costs.get(student.student_id)
        if table is None:
            table = compute_costs(student, self.topics_by_id, self.costs)
            self._student_costs[student.student_id] = table
        return table.get(assignment.topic_id, self.costs.unranked_cost)


def derive_allocation_view(
    topics: Sequence[Topic],
    coaches: Sequence[Coach],
    assignments: Iterable[Assignment],
    *,
    departments: Sequence[Department] = (),
    students: Sequence[Student] = (),
    costs: CostConfig | None = None,
) -> AllocationView:
    rows = list(assignments)
    supervision = resolve_supervision(rows, topics, {c.coach_id: c.capacity for c in coaches})
    return AllocationView(
        topics_by_id={t.topic_id: t for t in topics},
        students_by_id={s.student_id: s for s in students},
        fills=compute_fills(topics, coaches, departments, rows, supervision=supervision),
        supervision=supervision,
        costs=costs if costs is not None else CostConfig(),
    )
