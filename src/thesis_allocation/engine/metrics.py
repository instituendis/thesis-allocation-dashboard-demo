from __future__ import annotations

import statistics
from collections.abc import Sequence

from thesis_allocation.engine.allocation_view import derive_allocation_view
from thesis_allocation.engine.config import CostConfig
from thesis_allocation.engine.entities import (
    Assignment,
    Coach,
    Department,
    Student,
    Topic,
)
from thesis_allocation.engine.prefs import RANK_BUCKETS, rank_bucket, tier_size
from thesis_allocation.engine.results import AllocationMetrics


def _gini(values: list[float]) -> float:
    n = len(values)
    if n < 2:
        return 0.0
    total = sum(values)
    if total == 0:
        return 0.0
    ordered = sorted(values)
    weighted = sum(i * v for i, v in enumerate(ordered, start=1))
    return (2.0 * weighted) / (n * total) - (n + 1.0) / n


def gini(values: Sequence[float]) -> float:
    return _gini(list(values))


def compute_metrics(
    students: list[Student],
    topics: list[Topic],
    coaches: list[Coach],
    departments: list[Department],
    assignments: list[Assignment],
    *,
    costs: CostConfig | None = None,
) -> AllocationMetrics:
    default_costs = costs if costs is not None else CostConfig()
    view = derive_allocation_view(
        topics,
        coaches,
        assignments,
        departments=departments,
        students=students,
        costs=default_costs,
    )

    rank_distribution: dict[str, int] = dict.fromkeys(RANK_BUCKETS, 0)
    tied_counts: dict[str, int] = dict.fromkeys(RANK_BUCKETS, 0)
    n_tied = 0
    cost_values: list[float] = []
    off_preferences: list[str] = []
    ranked: list[int] = []
    for assignment in assignments:
        student = view.students_by_id.get(assignment.student_id)
        rank = view.rank(assignment)
        rank_distribution[rank_bucket(rank)] += 1
        if student is not None and tier_size(student, assignment.topic_id) > 1:
            n_tied += 1
            tied_counts[rank_bucket(rank)] += 1
        if rank is None:
            off_preferences.append(assignment.student_id)
        else:
            ranked.append(rank)
        cost_values.append(view.cost(assignment))

    n_assigned = len(assignments)
    cost_mean = statistics.fmean(cost_values) if cost_values else 0.0
    cost_std = statistics.stdev(cost_values) if len(cost_values) > 1 else 0.0

    gini_note = ""
    gini_values = cost_values
    if cost_values and min(cost_values) < 0:
        shift = -min(cost_values)
        gini_values = [v + shift for v in cost_values]
        gini_note = (
            f"effective costs contain negatives (min {min(cost_values):g}); "
            f"shifted by +{shift:g} to keep the Gini input non-negative"
        )

    fills = view.fills
    per_topic = {
        tid: {
            "assigned": f.assigned,
            "capacity": f.capacity,
            "min_capacity": f.min_capacity,
            "target": f.target,
            "shortfall": f.shortfall,
            "overfilled": f.overfilled,
        }
        for tid, f in fills.topics.items()
    }
    per_coach = {
        cid: {
            "assigned": f.assigned,
            "capacity": f.capacity,
            "min_capacity": f.min_capacity,
            "target": f.target,
            "shortfall": f.shortfall,
            "overfilled": f.overfilled,
        }
        for cid, f in fills.coaches.items()
    }
    per_department = {
        did: {
            "assigned": f.assigned,
            "desired_min": f.min_capacity,
            "desired_max": f.capacity,
            "target": f.target,
            "ok_min": f.meets_minimum,
            "ok_max": f.within_maximum,
        }
        for did, f in fills.departments.items()
    }

    return AllocationMetrics(
        n_students=len(students),
        n_assigned=n_assigned,
        n_unassigned=len(students) - n_assigned,
        rank_distribution=rank_distribution,
        mean_rank=statistics.fmean(ranked) if ranked else None,
        top1_pct=(100.0 * rank_distribution["1"] / n_assigned) if n_assigned else None,
        top3_pct=(
            100.0 * sum(rank_distribution[str(r)] for r in (1, 2, 3)) / n_assigned
            if n_assigned
            else None
        ),
        cost_mean=cost_mean,
        cost_std=cost_std,
        gini_effective_cost=_gini(gini_values),
        gini_note=gini_note,
        per_department=per_department,
        per_topic=per_topic,
        per_coach=per_coach,
        students_off_preferences=off_preferences,
        n_tied_assignments=n_tied,
        tied_counts=tied_counts,
        coach_attribution_warnings=[w.message for w in fills.warnings],
    )
