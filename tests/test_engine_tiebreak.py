from __future__ import annotations

from types import SimpleNamespace

import pytest

from thesis_allocation.engine.config import (
    AllocationConfig,
    CostConfig,
    SolverConfig,
)
from thesis_allocation.engine.costs import compute_costs, tiebreak_offsets, tiebreak_scale
from thesis_allocation.engine.solver import (
    solve_allocation,
)


def _tied_world(factories: SimpleNamespace) -> tuple[list, list, list, list]:
    students = [
        factories.make_student("a", preferences=("t4", "t5", "t6"), pref_tiers=(1, 1, 1)),
        factories.make_student("b", preferences=("t5", "t9")),
    ]
    topics = [factories.make_topic(tid) for tid in ("t4", "t5", "t6", "t9")]
    coaches = [factories.make_coach("c1", capacity=10)]
    departments = [factories.make_department("d1")]
    return students, topics, coaches, departments


def test_tiebreak_offsets_rank_ordered_and_bounded(factories: SimpleNamespace) -> None:
    topics = {tid: factories.make_topic(tid) for tid in ("t1", "t2", "t3", "t4", "t5")}
    scale = tiebreak_scale(114)
    student = factories.make_student("s1", preferences=("t1", "t2", "t3", "t4", "t5"))
    offsets = tiebreak_offsets(student, topics, scale=scale)
    assert set(offsets) == {"t1", "t2", "t3", "t4", "t5"}
    assert offsets["t1"] < offsets["t2"] < offsets["t3"] < offsets["t4"] < offsets["t5"] < 0

    tied = factories.make_student("s2", preferences=("t1", "t2", "t3"), pref_tiers=(1, 1, 2))
    tied_offsets = tiebreak_offsets(tied, topics, scale=scale)
    assert tied_offsets["t1"] == tied_offsets["t2"] < tied_offsets["t3"]

    assert tiebreak_offsets(student, ("ghost",), scale=scale) == {}

    n = 97
    assert n * tiebreak_scale(n) == pytest.approx(0.25)
    assert n * tiebreak_scale(n) < 0.5


def test_compute_costs_unaffected_by_tiebreak_flag(factories: SimpleNamespace) -> None:
    topics = {tid: factories.make_topic(tid) for tid in ("t1", "t2", "t3")}
    student = factories.make_student("s1", preferences=("t1", "t2"), cost_overrides={"t2": 55})
    base = compute_costs(student, topics, CostConfig())
    flagged = compute_costs(student, topics, CostConfig(strict_preference_tiebreak=True))
    assert flagged == base == {"t1": 0, "t2": 55, "t3": 5000}
    assert all(isinstance(c, int) for c in flagged.values())


def test_solve_tiebreak_off_is_identical_to_default(factories: SimpleNamespace) -> None:
    base = solve_allocation(*_tied_world(factories), AllocationConfig.default())
    off = solve_allocation(
        *_tied_world(factories),
        AllocationConfig(costs=CostConfig(strict_preference_tiebreak=False)),
    )
    assert off.status == base.status == "optimal"
    assert off.assignments == base.assignments
    assert off.unassigned == base.unassigned
    assert off.objective == base.objective == 0.0
    assert off.epsilon_phase2 == base.epsilon_phase2
    assert off.diagnostics == base.diagnostics


def test_solve_tiebreak_resolves_rank_costs_zero_edge(factories: SimpleNamespace) -> None:
    cfg = AllocationConfig(
        costs=CostConfig(rank_costs=(0, 0, 100, 1500, 2500), strict_preference_tiebreak=True)
    )
    runs = [solve_allocation(*_tied_world(factories), cfg) for _ in range(3)]
    assert all(r.status == "optimal" for r in runs)
    assert all(r.objective == 0.0 for r in runs)
    first = runs[0]
    for other in runs[1:]:
        assert other.assignments == first.assignments

    placement = {a.student_id: a.topic_id for a in first.assignments}
    assert placement["b"] == "t5"
    assert placement["a"] in {"t4", "t6"}
    assert all(a.preference_rank == 1 for a in first.assignments)


def test_solve_tiebreak_never_flips_unique_optimum(factories: SimpleNamespace) -> None:
    students = [
        factories.make_student("s1", preferences=("t1", "t2")),
        factories.make_student("s2", preferences=("t1", "t3")),
    ]
    topics = [factories.make_topic(tid) for tid in ("t1", "t2", "t3")]
    coaches = [factories.make_coach("c1", capacity=10)]
    departments = [factories.make_department("d1")]
    off = solve_allocation(students, topics, coaches, departments, AllocationConfig.default())
    on = solve_allocation(
        students,
        topics,
        coaches,
        departments,
        AllocationConfig(costs=CostConfig(strict_preference_tiebreak=True)),
    )
    assert off.status == on.status == "optimal"
    assert on.assignments == off.assignments
    assert {(a.student_id, a.topic_id) for a in on.assignments} == {("s1", "t2"), ("s2", "t1")}
    assert on.objective == off.objective == 1.0
    assert all(isinstance(a.effective_cost, int) for a in on.assignments)


def test_solve_tiebreak_epsilon_bound_stays_unperturbed(factories: SimpleNamespace) -> None:
    students = [
        factories.make_student("s1", preferences=("t1",)),
        factories.make_student("s2", preferences=("t1",)),
    ]
    topics = [factories.make_topic("t1", capacity=2)]
    coaches = [factories.make_coach("c1", capacity=10)]
    departments = [factories.make_department("d1")]
    cfg = AllocationConfig(
        costs=CostConfig(strict_preference_tiebreak=True),
        solver=SolverConfig(epsilon_suboptimal=0.5),
    )
    result = solve_allocation(students, topics, coaches, departments, cfg)
    assert result.status == "optimal"
    assert result.epsilon_phase2 is True
    assert result.objective == 0.0
    assert {a.student_id: a.topic_id for a in result.assignments} == {"s1": "t1", "s2": "t1"}


def test_strict_tiebreak_with_nobody_modelled_does_not_crash() -> None:
    cfg = AllocationConfig.from_dict({"costs": {"strict_preference_tiebreak": True}})

    result = solve_allocation([], [], [], [], cfg)

    assert result.status == "optimal"
    assert result.assignments == []
