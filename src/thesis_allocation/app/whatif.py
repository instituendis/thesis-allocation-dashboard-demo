from __future__ import annotations

import dataclasses
from collections.abc import Callable

from thesis_allocation.engine.config import AllocationConfig
from thesis_allocation.engine.entities import Coach, Department, Student, Topic, is_unconstrained
from thesis_allocation.engine.metrics import compute_metrics
from thesis_allocation.engine.results import AllocationMetrics, SolverResult
from thesis_allocation.engine.solver import solve_allocation

__all__ = [
    "WhatIfResult",
    "delta_rows",
    "whatif_seat",
]


@dataclasses.dataclass(frozen=True)
class WhatIfResult:
    kind: str
    entity_id: str
    variant_entity: Topic | Coach
    baseline: SolverResult
    variant: SolverResult
    before: AllocationMetrics
    after: AllocationMetrics


def _guarded_entity(
    kind: str,
    entity_id: str,
    entities: list[Topic] | list[Coach],
) -> Topic | Coach:
    id_attr = "topic_id" if kind == "topic" else "coach_id"
    entity = next((e for e in entities if getattr(e, id_attr) == entity_id), None)
    if entity is None:
        raise ValueError(f"unknown {kind} '{entity_id}': no such entry in the parsed inputs")
    if is_unconstrained(entity.capacity):
        raise ValueError(
            f"{kind} '{entity_id}' has no bounded capacity (sentinel): "
            "a +1-seat what-if needs a real capacity to widen"
        )
    return entity


def whatif_seat(
    students: list[Student],
    topics: list[Topic],
    coaches: list[Coach],
    departments: list[Department],
    config: AllocationConfig,
    kind: str,
    entity_id: str,
) -> WhatIfResult:
    if kind not in ("topic", "coach"):
        raise ValueError(f"unknown what-if kind '{kind}': expected 'topic' or 'coach'")

    variant_entity: Topic | Coach
    if kind == "topic":
        entity = _guarded_entity(kind, entity_id, topics)
        variant_entity = dataclasses.replace(entity, capacity=entity.capacity + 1)
        variant_topics = [variant_entity if t.topic_id == entity_id else t for t in topics]
        variant_coaches = coaches
    else:
        entity = _guarded_entity(kind, entity_id, coaches)
        variant_entity = dataclasses.replace(entity, capacity=entity.capacity + 1)
        variant_coaches = [variant_entity if c.coach_id == entity_id else c for c in coaches]
        variant_topics = topics

    baseline = solve_allocation(students, topics, coaches, departments, config)
    variant = solve_allocation(students, variant_topics, variant_coaches, departments, config)
    for label, result in (("baseline", baseline), ("variant", variant)):
        if result.status != "optimal":
            raise ValueError(
                f"the {label} solve did not reach an optimal solution "
                f"(status: {result.status}); the before/after comparison is not meaningful"
            )

    before = compute_metrics(
        students, topics, coaches, departments, baseline.assignments, costs=config.costs
    )
    after = compute_metrics(
        students,
        variant_topics,
        variant_coaches,
        departments,
        variant.assignments,
        costs=config.costs,
    )
    return WhatIfResult(
        kind=kind,
        entity_id=entity_id,
        variant_entity=variant_entity,
        baseline=baseline,
        variant=variant,
        before=before,
        after=after,
    )


_DELTA_METRICS: tuple[
    tuple[str, Callable[[WhatIfResult], tuple[float | None, float | None]], bool], ...
] = (
    ("Objective", lambda r: (r.baseline.objective, r.variant.objective), True),
    ("Mean rank", lambda r: (r.before.mean_rank, r.after.mean_rank), True),
    ("Top-1 %", lambda r: (r.before.top1_pct, r.after.top1_pct), False),
    ("Top-3 %", lambda r: (r.before.top3_pct, r.after.top3_pct), False),
)

_EQUALITY_TOL = 1e-9


def delta_rows(result: WhatIfResult) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for label, values, lower_is_better in _DELTA_METRICS:
        before, after = values(result)
        rows.append(
            {
                "Metric": label,
                "Before": _format(before),
                "After": _format(after),
                "Change": _change_cell(before, after, lower_is_better=lower_is_better),
            }
        )
    return rows


def _format(value: float | None) -> str:
    return "—" if value is None else f"{value:.2f}"


def _change_cell(before: float | None, after: float | None, *, lower_is_better: bool) -> str:
    text = f"{_format(before)} → {_format(after)}"
    if before is None or after is None or abs(after - before) < _EQUALITY_TOL:
        return text
    improved = after < before if lower_is_better else after > before
    return f"{text} 🟢" if improved else f"{text} 🔴"
