from __future__ import annotations

import time

import pulp
import pytest

from thesis_allocation.engine.config import AllocationConfig, SolverConfig
from thesis_allocation.engine.solver import _solve_leximin_phase2, solve_allocation

LEGACY_DICT = {"solver": {"time_limit_sec": 30}}


def _tied_world(factories) -> tuple[list, list, list, list]:
    students = [
        factories.make_student("s1", preferences=("t1", "t2"), cost_overrides={"t1": 2}),
        factories.make_student("s2", preferences=("t2", "t1")),
    ]
    topics = [factories.make_topic("t1", capacity=1), factories.make_topic("t2", capacity=1)]
    coaches = [factories.make_coach("c1", capacity=2)]
    departments = [factories.make_department("d1")]
    return students, topics, coaches, departments


def test_default_config_has_leximin_off() -> None:
    assert SolverConfig().leximin_phase2 is False
    assert AllocationConfig(solver=SolverConfig(leximin_phase2=False)).validate() == []


def test_leximin_picks_the_egalitarian_optimum(factories) -> None:
    plain = solve_allocation(*_tied_world(factories), AllocationConfig.default())
    assert plain.status == "optimal"
    assert plain.objective == 2.0

    result = solve_allocation(
        *_tied_world(factories), AllocationConfig(solver=SolverConfig(leximin_phase2=True))
    )
    assert result.status == "optimal"
    placement = {a.student_id: a.topic_id for a in result.assignments}
    assert placement == {"s1": "t2", "s2": "t1"}
    assert all(a.effective_cost == 1 for a in result.assignments)
    assert result.leximin_applied is True
    assert result.leximin_passes in (1, 2)


def test_leximin_protects_the_worst_off_student(factories) -> None:
    big = 10
    students = [
        factories.make_student(
            "s1", preferences=("t1", "t2", "t3"), cost_overrides={"t1": 1, "t2": 0, "t3": big}
        ),
        factories.make_student(
            "s2", preferences=("t2", "t3", "t1"), cost_overrides={"t1": big, "t2": 1, "t3": 3}
        ),
        factories.make_student(
            "s3", preferences=("t3", "t1", "t2"), cost_overrides={"t1": 3, "t2": big, "t3": 4}
        ),
    ]
    topics = [factories.make_topic(t, capacity=1) for t in ("t1", "t2", "t3")]
    coaches = [factories.make_coach("c1", capacity=3)]
    departments = [factories.make_department("d1")]
    world = (students, topics, coaches, departments)

    plain = solve_allocation(*world, AllocationConfig.default())
    assert plain.status == "optimal"
    assert plain.objective == 6.0

    result = solve_allocation(*world, AllocationConfig(solver=SolverConfig(leximin_phase2=True)))
    assert result.status == "optimal"
    assert result.leximin_applied is True
    assert result.objective == 6.0
    assert {a.student_id: a.topic_id for a in result.assignments} == {
        "s1": "t2",
        "s2": "t3",
        "s3": "t1",
    }
    assert max(a.effective_cost for a in result.assignments) == 3


def test_leximin_never_increases_the_total(factories) -> None:
    plain = solve_allocation(*_tied_world(factories), AllocationConfig.default())
    on = solve_allocation(
        *_tied_world(factories), AllocationConfig(solver=SolverConfig(leximin_phase2=True))
    )
    assert on.objective == plain.objective == 2.0


def test_leximin_off_is_identical_to_default(factories) -> None:
    base = solve_allocation(*_tied_world(factories), AllocationConfig.default())
    off = solve_allocation(
        *_tied_world(factories), AllocationConfig(solver=SolverConfig(leximin_phase2=False))
    )
    assert off.status == base.status == "optimal"
    assert off.assignments == base.assignments
    assert off.unassigned == base.unassigned
    assert off.objective == base.objective
    assert off.diagnostics == base.diagnostics
    assert off.epsilon_phase2 == base.epsilon_phase2
    assert off.leximin_applied is False
    assert off.leximin_passes == 0


def test_leximin_no_room_to_improve_keeps_zero_passes(factories) -> None:
    students = [
        factories.make_student("s1", preferences=("t1", "t2")),
        factories.make_student("s2", preferences=("t2", "t1")),
    ]
    topics = [factories.make_topic("t1", capacity=1), factories.make_topic("t2", capacity=1)]
    coaches = [factories.make_coach("c1", capacity=2)]
    departments = [factories.make_department("d1")]
    plain = solve_allocation(students, topics, coaches, departments, AllocationConfig.default())
    result = solve_allocation(
        students,
        topics,
        coaches,
        departments,
        AllocationConfig(solver=SolverConfig(leximin_phase2=True)),
    )
    assert result.status == "optimal"
    assert result.leximin_applied is True
    assert result.leximin_passes == 0
    assert result.objective == plain.objective == 0.0
    assert {a.student_id: a.topic_id for a in result.assignments} == {
        "s1": "t1",
        "s2": "t2",
    }


def test_validate_rejects_leximin_with_epsilon() -> None:
    errors = AllocationConfig(
        solver=SolverConfig(epsilon_suboptimal=0.25, leximin_phase2=True)
    ).validate()
    assert any("leximin_phase2" in e and "epsilon_suboptimal" in e for e in errors)
    assert AllocationConfig(solver=SolverConfig(leximin_phase2=True)).validate() == []


def test_from_dict_rejects_leximin_with_epsilon() -> None:
    with pytest.raises(ValueError, match="leximin_phase2"):
        AllocationConfig.from_dict({"solver": {"epsilon_suboptimal": 0.25, "leximin_phase2": True}})


def test_round_trip_preserves_leximin_phase2() -> None:
    cfg = AllocationConfig(solver=SolverConfig(leximin_phase2=True))
    restored = AllocationConfig.from_dict(cfg.to_dict())
    assert restored.solver.leximin_phase2 is True
    assert AllocationConfig.from_dict(LEGACY_DICT).solver.leximin_phase2 is False


def test_failed_pass_restores_phase1_values() -> None:
    x1 = pulp.LpVariable("x1", cat="Binary")
    x2 = pulp.LpVariable("x2", cat="Binary")
    model = pulp.LpProblem("leximin_rollback", pulp.LpMinimize)
    cost_expr = x1 + 2 * x2
    model += (x1 + x2 == 1, "one_topic")
    x1.varValue = 0.0
    x2.varValue = 1.0
    applied, passes = _solve_leximin_phase2(
        model=model,
        x={("s", "t1"): x1, ("s", "t2"): x2},
        slacks=[],
        cost_expr=cost_expr,
        cost_bound=0.0,
        student_costs={"s": {"t1": 1, "t2": 2}},
        deadline=time.perf_counter() + 10,
    )
    assert (applied, passes) == (False, 0)
    assert (x1.varValue, x2.varValue) == (0.0, 1.0)


def _matrix_world(factories, matrix: list[list[int]], capacities: list[int] | None = None):
    tids = [f"t{j + 1}" for j in range(len(matrix[0]))]
    caps = capacities or [1] * len(tids)
    students = [
        factories.make_student(
            f"s{i + 1}", preferences=tuple(tids), cost_overrides=dict(zip(tids, row, strict=True))
        )
        for i, row in enumerate(matrix)
    ]
    topics = [factories.make_topic(t, capacity=c) for t, c in zip(tids, caps, strict=True)]
    coaches = [factories.make_coach("c1", capacity=len(matrix))]
    departments = [factories.make_department("d1")]
    return students, topics, coaches, departments


def _sorted_costs(result) -> list[int]:
    return sorted((a.effective_cost for a in result.assignments), reverse=True)


def test_leximin_also_protects_the_second_worst_student(factories) -> None:
    world = _matrix_world(factories, [[6, 6, 5], [4, 6, 6], [3, 6, 4]])
    result = solve_allocation(*world, AllocationConfig(solver=SolverConfig(leximin_phase2=True)))
    assert result.status == "optimal"
    assert result.leximin_applied is True
    assert result.objective == 14.0
    assert _sorted_costs(result) == [6, 4, 4]


def _fourteen_student_world(factories):
    prefs = {
        "s0": ("t2", "t3", "t0", "t1", "t5"),
        "s1": ("t1", "t6", "t4"),
        "s2": ("t5", "t1", "t0"),
        "s3": ("t4", "t2", "t0"),
        "s4": ("t0",),
        "s5": ("t6", "t4", "t1", "t2", "t0"),
        "s6": ("t1", "t2", "t5", "t4", "t3"),
        "s7": ("t3",),
        "s8": ("t1", "t5"),
        "s9": ("t5", "t6", "t1", "t3", "t4"),
        "s10": ("t1", "t4"),
        "s11": ("t4", "t6", "t2", "t0"),
        "s12": ("t4", "t3", "t6"),
        "s13": ("t6", "t4", "t0"),
    }
    caps = {"t0": 4, "t1": 4, "t2": 3, "t3": 1, "t4": 2, "t5": 1, "t6": 1}
    students = [factories.make_student(sid, preferences=p) for sid, p in prefs.items()]
    topics = [factories.make_topic(t, capacity=c) for t, c in caps.items()]
    coaches = [factories.make_coach("c1", capacity=1000)]
    departments = [factories.make_department("d1")]
    return students, topics, coaches, departments


def test_leximin_never_worsens_the_sorted_cost_vector(factories) -> None:
    costs = {"rank_costs": [0, 10, 20, 30, 40]}
    plain = solve_allocation(
        *_fourteen_student_world(factories), AllocationConfig.from_dict({"costs": costs})
    )
    result = solve_allocation(
        *_fourteen_student_world(factories),
        AllocationConfig.from_dict({"costs": costs, "solver": {"leximin_phase2": True}}),
    )
    assert result.status == plain.status == "optimal"
    assert result.objective == plain.objective
    assert _sorted_costs(result) <= _sorted_costs(plain)


def test_leximin_keeps_phase1_when_nothing_improves(factories) -> None:
    ov = {"tA": 10, "tB": 40, "tC": 40}
    students = [
        factories.make_student("s1", preferences=("tA", "tB"), cost_overrides=ov),
        factories.make_student("s2", preferences=("tA", "tB"), cost_overrides=ov),
        factories.make_student("s3", preferences=("tA", "tC"), cost_overrides=ov),
        factories.make_student("s4", preferences=("tA", "tC"), cost_overrides=ov),
    ]
    topics = [
        factories.make_topic("tA", capacity=2),
        factories.make_topic("tB", capacity=1),
        factories.make_topic("tC", capacity=1),
    ]
    world = (students, topics, [factories.make_coach("c1", capacity=4)], [])
    plain = solve_allocation(*world, AllocationConfig.default())
    result = solve_allocation(*world, AllocationConfig(solver=SolverConfig(leximin_phase2=True)))
    assert result.leximin_applied is True
    assert result.assignments == plain.assignments


def test_leximin_never_raises_the_students_cost_total(factories) -> None:
    tids = ("t1", "t2", "t3")
    students = [
        factories.make_student(
            "s1", preferences=tids, cost_overrides=dict(zip(tids, (0, 4, 99), strict=True))
        ),
        factories.make_student(
            "s2", preferences=tids, cost_overrides=dict(zip(tids, (4, 99, 6), strict=True))
        ),
    ]
    topics = [
        factories.make_topic("t1"),
        factories.make_topic("t2"),
        factories.make_topic("t3", department_id="d2"),
    ]
    departments = [factories.make_department("d1"), factories.make_department("d2", desired_max=0)]
    capacity = {"enforce_dept_max": True, "dept_max_mode": "soft", "dept_overflow_penalty": 2}
    world = (students, topics, [factories.make_coach("c1", capacity=2)], departments)
    plain = solve_allocation(*world, AllocationConfig.from_dict({"capacity": capacity}))
    result = solve_allocation(
        *world,
        AllocationConfig.from_dict({"capacity": capacity, "solver": {"leximin_phase2": True}}),
    )
    assert plain.objective == result.objective == 8.0
    assert sum(a.effective_cost for a in result.assignments) == 6


def test_leximin_handles_ids_that_differ_only_in_punctuation(factories) -> None:
    students = [
        factories.make_student("s-1", preferences=("t1", "t2")),
        factories.make_student("s_1", preferences=("t1", "t2")),
    ]
    topics = [factories.make_topic("t1"), factories.make_topic("t2")]
    result = solve_allocation(
        students,
        topics,
        [factories.make_coach("c1", capacity=2)],
        [factories.make_department("d1")],
        AllocationConfig(solver=SolverConfig(leximin_phase2=True)),
    )
    assert result.status == "optimal"
    assert len(result.assignments) == 2


def test_leximin_matches_brute_force_on_small_worlds(factories) -> None:
    import itertools
    import random

    gen = random.Random(619)
    for trial in range(40):
        n = 3 + trial % 2
        matrix = [[gen.randint(0, 6) for _ in range(n)] for _ in range(n)]
        options = [
            [matrix[i][perm[i]] for i in range(n)] for perm in itertools.permutations(range(n))
        ]
        best_total = min(sum(o) for o in options)
        best_vector = min(sorted(o, reverse=True) for o in options if sum(o) == best_total)
        result = solve_allocation(
            *_matrix_world(factories, matrix),
            AllocationConfig(solver=SolverConfig(leximin_phase2=True)),
        )
        assert result.objective == best_total, matrix
        assert _sorted_costs(result) == best_vector, matrix
