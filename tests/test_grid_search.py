from __future__ import annotations

import time

import pytest

import thesis_allocation.engine.grid_search as grid_module
from thesis_allocation.engine.config import AllocationConfig
from thesis_allocation.engine.entities import Assignment
from thesis_allocation.engine.grid_search import (
    GRANULARITY_PRESETS,
    GridCombo,
    GridRunResult,
    _iter_combos,
    _rank_counts,
    count_combos,
    run_grid_search,
    summarise,
)

_LEVELS: dict[str, tuple[int, ...]] = {
    "rank1": (0, 150),
    "rank2": (50,),
    "rank3": (60, 150),
    "rank4": (150,),
    "rank5": (200,),
    "unranked": (200,),
}

_SURVIVORS = [
    GridCombo((0, 50, 60, 150, 200), 200),
    GridCombo((0, 50, 150, 150, 200), 200),
]


def _grid_result(first: int, fairness: float, error: str | None = None) -> GridRunResult:
    return GridRunResult(
        combo=GridCombo((0, 50, 60, 150, 200), 200),
        status="error" if error else "optimal",
        objective=None if error else 0.0,
        n_assigned=0 if error else 3,
        satisfaction_score=0.5,
        fairness_score=fairness,
        rank_counts={"1": first, "2": 0, "3": 0, "4": 0, "5": 0, "unranked": 0},
        solve_time_sec=0.0,
        error=error,
    )


_PAR_LEVELS: dict[str, tuple[int, ...]] = {
    "rank1": (0, 25),
    "rank2": (0, 25, 60),
    "rank3": (100,),
    "rank4": (150,),
    "rank5": (200,),
    "unranked": (200,),
}


def test_count_combos_matches_iter_combos() -> None:
    assert count_combos(_PAR_LEVELS) == 5
    assert count_combos(_LEVELS) == 2


def test_run_grid_search_parallel_matches_serial(small_world: dict[str, list]) -> None:
    students, topics = small_world["students"], small_world["topics"]
    coaches, departments = small_world["coaches"], small_world["departments"]
    args = (students, topics, coaches, departments, AllocationConfig.default())

    serial = run_grid_search(*args, levels=_PAR_LEVELS, time_limit_sec=10)
    seen: list[int] = []

    def progress(index: int, total: int, result: GridRunResult) -> None:
        seen.append(index)

    parallel = run_grid_search(
        *args, levels=_PAR_LEVELS, time_limit_sec=10, max_workers=4, progress=progress
    )

    assert parallel.stopped is False
    assert [r.combo for r in parallel.results] == [r.combo for r in serial.results]
    assert [r.status for r in parallel.results] == [r.status for r in serial.results]
    assert [r.satisfaction_score for r in parallel.results] == [
        r.satisfaction_score for r in serial.results
    ]
    assert sorted(seen) == list(range(5))
    assert parallel.pareto == serial.pareto
    assert parallel.balanced == serial.balanced
    assert parallel.pareto_outcomes == serial.pareto_outcomes


def test_run_grid_search_stop_midway_keeps_finished_combos(small_world: dict[str, list]) -> None:
    students, topics = small_world["students"], small_world["topics"]
    coaches, departments = small_world["coaches"], small_world["departments"]
    completions = {"n": 0}

    def stop() -> bool:
        return completions["n"] >= 1

    def progress(index: int, total: int, result: GridRunResult) -> None:
        completions["n"] += 1

    report = run_grid_search(
        students,
        topics,
        coaches,
        departments,
        AllocationConfig.default(),
        levels=_LEVELS,
        stop=stop,
        progress=progress,
    )

    assert report.stopped is True
    assert [r.combo for r in report.results] == [_SURVIVORS[0]]
    assert report.best_satisfaction == 0


def test_run_grid_search_stop_before_start_is_empty(small_world: dict[str, list]) -> None:
    report = run_grid_search(
        small_world["students"],
        small_world["topics"],
        small_world["coaches"],
        small_world["departments"],
        AllocationConfig.default(),
        levels=_LEVELS,
        stop=lambda: True,
    )
    assert report.stopped is True
    assert report.results == []
    assert report.pareto == []
    assert report.balanced is None


def test_run_grid_search_parallel_stop_cancels_pending(
    small_world: dict[str, list], monkeypatch: pytest.MonkeyPatch
) -> None:
    real_solve = grid_module.solve_allocation

    def slow_solve(students, topics, coaches, departments, cfg):
        time.sleep(0.08)
        return real_solve(students, topics, coaches, departments, cfg)

    monkeypatch.setattr(grid_module, "solve_allocation", slow_solve)
    completions = {"n": 0}

    def stop() -> bool:
        return completions["n"] >= 2

    def progress(index: int, total: int, result: GridRunResult) -> None:
        completions["n"] += 1

    report = run_grid_search(
        small_world["students"],
        small_world["topics"],
        small_world["coaches"],
        small_world["departments"],
        AllocationConfig.default(),
        levels=_PAR_LEVELS,
        max_workers=2,
        stop=stop,
        progress=progress,
    )

    assert report.stopped is True
    assert 2 <= len(report.results) < 5
    kept = [r.combo for r in report.results]
    assert kept == [combo for combo in _iter_combos(_PAR_LEVELS) if combo in kept]


def test_granularity_presets_shape() -> None:
    assert set(GRANULARITY_PRESETS) >= {1, 2}
    for preset in GRANULARITY_PRESETS.values():
        assert set(preset) == {"rank1", "rank2", "rank3", "rank4", "rank5", "unranked"}
        assert preset["unranked"] == (200,)
    assert GRANULARITY_PRESETS[1]["rank1"] == (0, 5, 12, 25, 40, 60, 80)
    assert GRANULARITY_PRESETS[1]["rank3"] == (0, 25, 60, 100, 150, 200)
    assert len(GRANULARITY_PRESETS[2]["rank1"]) == 11
    assert GRANULARITY_PRESETS[2]["rank1"][0] == 0
    assert GRANULARITY_PRESETS[2]["rank1"][-1] == 80
    assert len(GRANULARITY_PRESETS[2]["rank3"]) == 10
    assert GRANULARITY_PRESETS[2]["rank3"][0] == 0
    assert GRANULARITY_PRESETS[2]["rank3"][-1] == 200


def test_iter_combos_filters_non_monotonic() -> None:
    assert _iter_combos(_LEVELS) == _SURVIVORS


def test_rank_counts_buckets_by_rank() -> None:
    assignments = [
        Assignment(student_id="s1", topic_id="t1", preference_rank=1, effective_cost=0),
        Assignment(student_id="s2", topic_id="t2", preference_rank=None, effective_cost=200),
        Assignment(student_id="s3", topic_id="t3", preference_rank=5, effective_cost=102),
    ]
    assert _rank_counts(assignments) == {
        "1": 1,
        "2": 0,
        "3": 0,
        "4": 0,
        "5": 1,
        "unranked": 1,
    }


def test_summarise_front_and_recommendations_on_crafted_results() -> None:
    results = [
        _grid_result(9, 0.6),
        _grid_result(9, 0.5),
        _grid_result(6, 0.9),
        _grid_result(6, 0.9),
        _grid_result(10, 0.2, error="boom"),
        _grid_result(7, 0.4),
    ]
    report = summarise(results)
    assert report.pareto_outcomes == [[0], [2, 3]]
    assert report.pareto == [0, 2, 3]
    assert report.best_satisfaction == 0
    assert report.best_fairness == 2
    assert report.balanced in (0, 2)
    assert not hasattr(report, "best_combined")


def test_run_grid_search_small_world(small_world: dict[str, list]) -> None:
    students, topics = small_world["students"], small_world["topics"]
    coaches, departments = small_world["coaches"], small_world["departments"]
    base_config = AllocationConfig.default()
    calls: list[tuple[int, int, GridCombo]] = []

    def progress(index: int, total: int, result: GridRunResult) -> None:
        calls.append((index, total, result.combo))

    report = run_grid_search(
        students,
        topics,
        coaches,
        departments,
        base_config,
        levels=_LEVELS,
        time_limit_sec=10,
        progress=progress,
    )

    assert [result.combo for result in report.results] == _SURVIVORS
    assert [(index, total) for index, total, _ in calls] == [(0, 2), (1, 2)]
    assert [combo for _, _, combo in calls] == _SURVIVORS

    for result in report.results:
        assert result.status == "optimal"
        assert result.error is None
        assert result.n_assigned == 3
        assert result.objective is not None
        assert result.solve_time_sec >= 0.0
        assert set(result.rank_counts) == {"1", "2", "3", "4", "5", "unranked"}
        assert result.rank_counts["1"] == 3
        assert result.first_choices == 3
        assert result.n_students == 3
        assert result.first_choice_share() == pytest.approx(1.0)
        assert result.top3_share() == pytest.approx(1.0)
        assert result.fairness_score == pytest.approx(1.0)
        assert result.satisfaction_score == pytest.approx(1.0)

    assert report.scale is not None
    assert report.scale.rank_costs == (0, 1, 100, 1500, 2500)
    assert report.n_students == 3
    assert report.pareto_outcomes == [[0, 1]]
    assert report.pareto == [0, 1]
    assert report.best_satisfaction == 0
    assert report.best_fairness == 0
    assert report.balanced == 0

    assert base_config.costs.rank_costs == (0, 1, 100, 1500, 2500)
    assert base_config.costs.unranked_cost == 5000
    assert base_config.solver.time_limit_sec == 60


def test_run_grid_search_error_combo_isolated(
    small_world: dict[str, list], monkeypatch: pytest.MonkeyPatch
) -> None:
    students, topics = small_world["students"], small_world["topics"]
    coaches, departments = small_world["coaches"], small_world["departments"]
    real_solve = grid_module.solve_allocation

    def flaky_solve(students, topics, coaches, departments, cfg):
        if cfg.costs.rank_costs[2] == 150:
            raise RuntimeError("boom")
        return real_solve(students, topics, coaches, departments, cfg)

    monkeypatch.setattr(grid_module, "solve_allocation", flaky_solve)

    report = run_grid_search(
        students, topics, coaches, departments, AllocationConfig.default(), levels=_LEVELS
    )

    ok, failed = report.results
    assert ok.combo == _SURVIVORS[0]
    assert ok.status == "optimal"
    assert ok.error is None

    assert failed.combo == _SURVIVORS[1]
    assert failed.status == "error"
    assert failed.error == "boom"
    assert failed.objective is None
    assert failed.n_assigned == 0
    assert failed.satisfaction_score == 0.0
    assert failed.fairness_score == 0.0
    assert failed.rank_counts == {"1": 0, "2": 0, "3": 0, "4": 0, "5": 0, "unranked": 0}
    assert failed.solve_time_sec == 0.0

    assert report.pareto == [0]
    assert report.best_satisfaction == 0
    assert report.best_fairness == 0
    assert report.balanced == 0


def test_run_grid_search_defaults_to_preset_1(
    small_world: dict[str, list], monkeypatch: pytest.MonkeyPatch
) -> None:
    def failing_solve(*args: object) -> object:
        raise RuntimeError("skip solving")

    monkeypatch.setattr(grid_module, "solve_allocation", failing_solve)
    report = run_grid_search(
        small_world["students"],
        small_world["topics"],
        small_world["coaches"],
        small_world["departments"],
        AllocationConfig.default(),
    )

    assert len(report.results) == len(_iter_combos(GRANULARITY_PRESETS[1]))
    assert all(result.status == "error" for result in report.results)
    assert report.pareto == []
    assert report.best_satisfaction is None
    assert report.best_fairness is None
    assert report.balanced is None


def test_unplaced_students_count_at_the_floor(
    small_world: dict[str, list], monkeypatch: pytest.MonkeyPatch
) -> None:
    students, topics = small_world["students"], small_world["topics"]
    coaches, departments = small_world["coaches"], small_world["departments"]
    real_solve = grid_module.solve_allocation

    def drop_one(students, topics, coaches, departments, cfg):
        outcome = real_solve(students, topics, coaches, departments, cfg)
        if cfg.costs.rank_costs[2] == 150:
            outcome.assignments = outcome.assignments[1:]
        return outcome

    monkeypatch.setattr(grid_module, "solve_allocation", drop_one)
    report = run_grid_search(
        students, topics, coaches, departments, AllocationConfig.default(), levels=_LEVELS
    )
    full, short = report.results
    assert short.n_assigned == 2
    assert short.satisfaction_score == pytest.approx(2.05 / 3)
    assert short.first_choices == 2
    assert short.satisfaction_score < full.satisfaction_score
    assert short.fairness_score < full.fairness_score
    assert report.pareto_outcomes == [[0]]
