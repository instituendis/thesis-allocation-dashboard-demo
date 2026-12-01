from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from thesis_allocation.engine.config import CostConfig
from thesis_allocation.engine.entities import Assignment, Topic, is_unconstrained
from thesis_allocation.engine.metrics import gini

__all__ = [
    "ATKINSON_EPSILON",
    "OFF_LIST_SATISFACTION",
    "UNPLACED_SATISFACTION",
    "GridScale",
    "atkinson_ede",
    "balanced_index",
    "outcome_key",
    "pareto_outcomes",
    "rank_satisfaction",
    "student_satisfactions",
    "topic_balance_score",
]

RANK_STEP = 0.2
RANK_FLOOR = 0.2
OFF_LIST_SATISFACTION = 0.1
UNPLACED_SATISFACTION = 0.05
ATKINSON_EPSILON = 5.0

_PRECISION = 9

Point = tuple[float, float]


@dataclass(frozen=True)
class GridScale:
    rank_costs: tuple[int, ...]
    unranked_cost: int
    n_students: int

    @classmethod
    def from_costs(cls, costs: CostConfig, n_students: int) -> GridScale:
        return cls(tuple(costs.rank_costs), costs.unranked_cost, n_students)


def rank_satisfaction(rank: int | None) -> float:
    if rank is None or rank < 1:
        return OFF_LIST_SATISFACTION
    return max(RANK_FLOOR, 1.0 - RANK_STEP * (rank - 1))


def student_satisfactions(ranks: Sequence[int | None], n_students: int) -> list[float]:
    values = [rank_satisfaction(rank) for rank in ranks]
    values.extend([UNPLACED_SATISFACTION] * max(0, n_students - len(values)))
    return values


def atkinson_ede(values: Sequence[float], epsilon: float = ATKINSON_EPSILON) -> float:
    if epsilon < 0:
        raise ValueError("epsilon must be non-negative")
    if not values:
        return 1.0
    if any(value <= 0 for value in values):
        raise ValueError("Atkinson values must be positive")
    n = len(values)
    if epsilon == 1:
        return math.exp(sum(math.log(value) for value in values) / n)
    power = 1.0 - epsilon
    return (sum(value**power for value in values) / n) ** (1.0 / power)


def topic_balance_score(assignments: Sequence[Assignment], topics: Sequence[Topic]) -> float:
    loads = {topic.topic_id: 0 for topic in topics}
    for assignment in assignments:
        if assignment.topic_id in loads:
            loads[assignment.topic_id] += 1
    ratios = [
        loads[topic.topic_id] / topic.capacity
        for topic in topics
        if not is_unconstrained(topic.capacity) and topic.capacity > 0
    ]
    return 1.0 - gini(ratios)


def outcome_key(point: Point) -> Point:
    return (round(point[0], _PRECISION), round(point[1], _PRECISION))


def pareto_outcomes(points: Sequence[Point | None]) -> list[list[int]]:
    groups: dict[Point, list[int]] = {}
    for index, point in enumerate(points):
        if point is not None:
            groups.setdefault(outcome_key(point), []).append(index)
    keys = list(groups)
    front = [
        key
        for key in keys
        if not any(other[0] >= key[0] and other[1] >= key[1] and other != key for other in keys)
    ]
    front.sort(key=lambda key: (-key[0], -key[1]))
    return [groups[key] for key in front]


def balanced_index(groups: Sequence[Sequence[int]], points: Sequence[Point | None]) -> int | None:
    if not groups:
        return None
    front = [points[group[0]] for group in groups]
    if any(point is None for point in front):
        raise ValueError("a front group points at a failed result")
    sats = [point[0] for point in front if point is not None]
    fairs = [point[1] for point in front if point is not None]

    def normalise(value: float, values: list[float]) -> float:
        low, high = min(values), max(values)
        return 1.0 if high == low else (value - low) / (high - low)

    def score(position: int) -> tuple[float, float, int]:
        sat = normalise(sats[position], sats)
        fair = normalise(fairs[position], fairs)
        return (min(sat, fair), sat + fair, -position)

    best = max(range(len(groups)), key=score)
    return groups[best][0]
