from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from thesis_allocation.engine.attribution import (
    AttributionWarning,
    Supervision,
    resolve_supervision,
    supervising_coaches,
)
from thesis_allocation.engine.entities import (
    Assignment,
    Coach,
    Department,
    Topic,
    is_unconstrained,
)


@dataclass(frozen=True)
class Fill:
    assigned: int
    capacity: int | None
    min_capacity: int = 0
    target: int | None = None

    @property
    def bounded(self) -> bool:
        return not is_unconstrained(self.capacity)

    @property
    def overflow(self) -> int:
        if self.capacity is None or not self.bounded:
            return 0
        return max(0, self.assigned - self.capacity)

    @property
    def overfilled(self) -> bool:
        return self.overflow > 0

    @property
    def shortfall(self) -> int:
        return max(0, self.min_capacity - self.assigned)

    @property
    def meets_minimum(self) -> bool:
        return self.assigned >= self.min_capacity

    @property
    def within_maximum(self) -> bool:
        return self.capacity is None or self.assigned <= self.capacity


@dataclass(frozen=True)
class Fills:
    topics: dict[str, Fill]
    coaches: dict[str, Fill]
    departments: dict[str, Fill]
    warnings: tuple[AttributionWarning, ...] = ()


def compute_fills(
    topics: Sequence[Topic],
    coaches: Sequence[Coach],
    departments: Sequence[Department],
    assignments: Iterable[Assignment],
    *,
    supervision: Supervision | None = None,
) -> Fills:
    rows = list(assignments)
    if supervision is None:
        supervision = resolve_supervision(rows, topics, {c.coach_id: c.capacity for c in coaches})
    topics_by_id = {t.topic_id: t for t in topics}
    per_topic = {t.topic_id: 0 for t in topics}
    per_coach = {c.coach_id: 0 for c in coaches}
    per_dept = {d.department_id: 0 for d in departments}
    for assignment in rows:
        topic = topics_by_id.get(assignment.topic_id)
        if topic is None:
            continue
        per_topic[topic.topic_id] += 1
        for coach_id in supervising_coaches(assignment, topic, supervision):
            if coach_id in per_coach:
                per_coach[coach_id] += 1
        if topic.department_id in per_dept:
            per_dept[topic.department_id] += 1
    return Fills(
        topics={
            t.topic_id: Fill(per_topic[t.topic_id], t.capacity, t.min_capacity, t.target)
            for t in topics
        },
        coaches={
            c.coach_id: Fill(per_coach[c.coach_id], c.capacity, c.min_capacity, c.target)
            for c in coaches
        },
        departments={
            d.department_id: Fill(per_dept[d.department_id], d.desired_max, d.desired_min, d.target)
            for d in departments
        },
        warnings=supervision.warnings,
    )
