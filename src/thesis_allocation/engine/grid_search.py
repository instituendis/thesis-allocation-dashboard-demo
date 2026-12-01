from __future__ import annotations

import itertools
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field

from thesis_allocation.engine.config import AllocationConfig
from thesis_allocation.engine.entities import Assignment, Coach, Department, Student, Topic
from thesis_allocation.engine.grid_scoring import (
    GridScale,
    Point,
    atkinson_ede,
    balanced_index,
    outcome_key,
    pareto_outcomes,
    student_satisfactions,
    topic_balance_score,
)
from thesis_allocation.engine.prefs import RANK_BUCKETS, rank_bucket
from thesis_allocation.engine.solver import solve_allocation

__all__ = [
    "GRANULARITY_PRESETS",
    "QUICK_LEVEL",
    "GridCombo",
    "GridRunResult",
    "GridScale",
    "GridSearchReport",
    "count_combos",
    "run_grid_search",
    "summarise",
]

GRANULARITY_PRESETS: dict[int, dict[str, tuple[int, ...]]] = {
    1: {
        "rank1": (0, 5, 12, 25, 40, 60, 80),
        "rank2": (0, 5, 12, 25, 40, 60, 80),
        "rank3": (0, 25, 60, 100, 150, 200),
        "rank4": (0, 25, 60, 100, 150, 200),
        "rank5": (0, 25, 60, 100, 150, 200),
        "unranked": (200,),
    },
    2: {
        "rank1": (0, 8, 16, 24, 32, 40, 48, 56, 64, 72, 80),
        "rank2": (0, 8, 16, 24, 32, 40, 48, 56, 64, 72, 80),
        "rank3": (0, 22, 44, 67, 89, 111, 133, 156, 178, 200),
        "rank4": (0, 22, 44, 67, 89, 111, 133, 156, 178, 200),
        "rank5": (0, 22, 44, 67, 89, 111, 133, 156, 178, 200),
        "unranked": (200,),
    },
    3: {
        "rank1": (0,),
        "rank2": (5, 12, 25, 40, 60, 80),
        "rank3": (25, 60, 100),
        "rank4": (60, 100),
        "rank5": (200,),
        "unranked": (200,),
    },
}

QUICK_LEVEL = 3


@dataclass(frozen=True)
class GridCombo:
    rank_costs: tuple[int, ...]
    unranked_cost: int


@dataclass(frozen=True)
class GridRunResult:
    combo: GridCombo
    status: str
    objective: float | None
    n_assigned: int
    satisfaction_score: float
    fairness_score: float
    rank_counts: dict[str, int]
    solve_time_sec: float
    error: str | None = None
    topic_balance_score: float | None = None
    n_students: int | None = None

    @property
    def first_choices(self) -> int:
        return self.rank_counts.get("1", 0)

    def first_choice_share(self, n_students: int | None = None) -> float | None:
        n = self.n_students or n_students
        return self.first_choices / n if n else None

    def top3_share(self, n_students: int | None = None) -> float | None:
        n = self.n_students or n_students
        top3 = sum(self.rank_counts.get(bucket, 0) for bucket in ("1", "2", "3"))
        return top3 / n if n else None


@dataclass(frozen=True)
class GridSearchReport:
    results: list[GridRunResult]
    pareto: list[int]
    best_satisfaction: int | None
    best_fairness: int | None
    balanced: int | None
    stopped: bool = False
    pareto_outcomes: list[list[int]] = field(default_factory=list)
    scale: GridScale | None = None
    legacy: bool = False

    @property
    def n_students(self) -> int | None:
        return self.scale.n_students if self.scale is not None else None

    def frontier_outcomes(self) -> list[list[int]]:
        return self.pareto_outcomes or [[index] for index in self.pareto]


def _iter_combos(levels: dict[str, tuple[int, ...]]) -> list[GridCombo]:
    combos: list[GridCombo] = []
    product = itertools.product(
        levels["rank1"],
        levels["rank2"],
        levels["rank3"],
        levels["rank4"],
        levels["rank5"],
        levels["unranked"],
    )
    for r1, r2, r3, r4, r5, unranked in product:
        if r1 <= r2 <= r3 <= r4 <= r5:
            combos.append(GridCombo((r1, r2, r3, r4, r5), unranked))
    return combos


def count_combos(levels: dict[str, tuple[int, ...]]) -> int:
    return len(_iter_combos(levels))


def _rank_counts(assignments: list[Assignment]) -> dict[str, int]:
    counts = dict.fromkeys(RANK_BUCKETS, 0)
    for assignment in assignments:
        counts[rank_bucket(assignment.preference_rank)] += 1
    return counts


def _run_combo(
    students: list[Student],
    topics: list[Topic],
    coaches: list[Coach],
    departments: list[Department],
    base_config: AllocationConfig,
    combo: GridCombo,
    time_limit_sec: int,
    n_students: int,
) -> GridRunResult:
    try:
        cfg = AllocationConfig.from_dict(base_config.to_dict())
        cfg.costs.rank_costs = combo.rank_costs
        cfg.costs.unranked_cost = combo.unranked_cost
        cfg.solver.time_limit_sec = time_limit_sec
        outcome = solve_allocation(students, topics, coaches, departments, cfg)
    except Exception as exc:
        return GridRunResult(
            combo=combo,
            status="error",
            objective=None,
            n_assigned=0,
            satisfaction_score=0.0,
            fairness_score=0.0,
            rank_counts=dict.fromkeys(RANK_BUCKETS, 0),
            solve_time_sec=0.0,
            error=str(exc),
        )
    counts = _rank_counts(outcome.assignments)
    satisfactions = student_satisfactions(
        [assignment.preference_rank for assignment in outcome.assignments], n_students
    )
    return GridRunResult(
        combo=combo,
        status=outcome.status,
        objective=outcome.objective,
        n_assigned=len(outcome.assignments),
        satisfaction_score=sum(satisfactions) / len(satisfactions) if satisfactions else 1.0,
        fairness_score=atkinson_ede(satisfactions),
        rank_counts=counts,
        solve_time_sec=outcome.solve_time_sec,
        topic_balance_score=topic_balance_score(outcome.assignments, topics),
        n_students=n_students,
    )


def run_grid_search(
    students: list[Student],
    topics: list[Topic],
    coaches: list[Coach],
    departments: list[Department],
    base_config: AllocationConfig,
    *,
    levels: dict[str, tuple[int, ...]] | None = None,
    time_limit_sec: int = 30,
    progress: Callable[[int, int, GridRunResult], None] | None = None,
    max_workers: int = 1,
    stop: Callable[[], bool] | None = None,
) -> GridSearchReport:
    levels = GRANULARITY_PRESETS[1] if levels is None else levels
    combos = _iter_combos(levels)
    scale = GridScale.from_costs(base_config.costs, len(students))
    slots: list[GridRunResult | None] = [None] * len(combos)
    stopped = False

    if stop is not None and stop():
        stopped = True
    elif max_workers > 1 and len(combos) > 1:
        workers = min(max_workers, len(combos))
        with ThreadPoolExecutor(max_workers=workers) as pool:

            def submit(index: int) -> Future:
                return pool.submit(
                    _run_combo,
                    students,
                    topics,
                    coaches,
                    departments,
                    base_config,
                    combos[index],
                    time_limit_sec,
                    len(students),
                )

            in_flight: dict[Future, int] = {}
            next_index = 0
            while next_index < len(combos) and len(in_flight) < workers:
                in_flight[submit(next_index)] = next_index
                next_index += 1
            while in_flight:
                done, _ = wait(in_flight, timeout=0.25, return_when=FIRST_COMPLETED)
                for future in done:
                    index = in_flight.pop(future)
                    result = future.result()
                    slots[index] = result
                    if progress is not None:
                        progress(index, len(combos), result)
                if stop is not None and stop():
                    stopped = True
                    break
                while next_index < len(combos) and len(in_flight) < workers:
                    in_flight[submit(next_index)] = next_index
                    next_index += 1
    else:
        for index, combo in enumerate(combos):
            if stop is not None and stop():
                stopped = True
                break
            result = _run_combo(
                students,
                topics,
                coaches,
                departments,
                base_config,
                combo,
                time_limit_sec,
                len(students),
            )
            slots[index] = result
            if progress is not None:
                progress(index, len(combos), result)

    results = [slot for slot in slots if slot is not None]
    return summarise(results, stopped=stopped, scale=scale)


def summarise(
    results: list[GridRunResult], *, stopped: bool = False, scale: GridScale | None = None
) -> GridSearchReport:
    points: list[Point | None] = [
        None if result.error is not None else (float(result.first_choices), result.fairness_score)
        for result in results
    ]
    groups = pareto_outcomes(points)
    successful = [i for i, point in enumerate(points) if point is not None]
    if successful:
        keys = {i: outcome_key(point) for i, point in enumerate(points) if point is not None}
        best_satisfaction = max(successful, key=lambda i: keys[i])
        best_fairness = max(successful, key=lambda i: (keys[i][1], keys[i][0]))
    else:
        best_satisfaction = best_fairness = None
    return GridSearchReport(
        results=results,
        pareto=[index for group in groups for index in group],
        best_satisfaction=best_satisfaction,
        best_fairness=best_fairness,
        balanced=balanced_index(groups, points),
        stopped=stopped,
        pareto_outcomes=groups,
        scale=scale,
    )
