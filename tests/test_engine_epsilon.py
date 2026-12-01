from __future__ import annotations

from thesis_allocation.engine.config import (
    AllocationConfig,
    SolverConfig,
)
from thesis_allocation.engine.solver import (
    solve_allocation,
)


def test_epsilon_budget_is_exact_at_a_decimal_boundary() -> None:
    from thesis_allocation.engine.solver import epsilon_cost_bound

    assert epsilon_cost_bound(100.0, 0.15) == 115
    assert epsilon_cost_bound(100.0, 0.05) == 105
    assert epsilon_cost_bound(-100.0, 0.15) == -85
    assert epsilon_cost_bound(0.0, 0.5) == 0


def _two_by_two(factories, row: dict[str, int]):
    students = [
        factories.make_student(sid, preferences=("t1", "t2"), cost_overrides=row)
        for sid in ("s1", "s2")
    ]
    topics = [factories.make_topic("t1", capacity=2), factories.make_topic("t2", capacity=2)]
    return students, topics, [factories.make_coach("c1", capacity=2)], []


def test_epsilon_budget_reaches_its_boundary(factories) -> None:
    cfg = AllocationConfig(solver=SolverConfig(epsilon_suboptimal=0.15))
    result = solve_allocation(*_two_by_two(factories, {"t1": 50, "t2": 65}), cfg)
    assert result.epsilon_phase2 is True
    assert result.objective == 115.0
    assert sorted(a.topic_id for a in result.assignments) == ["t1", "t2"]


def test_epsilon_with_a_negative_optimum(factories) -> None:
    cfg = AllocationConfig(solver=SolverConfig(epsilon_suboptimal=0.15))
    result = solve_allocation(*_two_by_two(factories, {"t1": -50, "t2": -50}), cfg)
    assert result.epsilon_phase2 is True
    assert result.objective == -100.0
    assert sorted(a.topic_id for a in result.assignments) == ["t1", "t2"]


def test_epsilon_phase_keeps_the_strict_tiebreak(factories) -> None:
    students = [
        factories.make_student("s1", preferences=("tB",), cost_overrides={"tB": 20}),
        factories.make_student("s2", preferences=("tA", "tE"), cost_overrides={"tA": 10, "tE": 20}),
        factories.make_student("s3", preferences=("tC", "tA"), cost_overrides={"tC": 10, "tA": 0}),
        factories.make_student("s4", preferences=("tD",), cost_overrides={"tD": 0}),
    ]
    topics = [factories.make_topic(t) for t in ("tA", "tB", "tC", "tD", "tE")]
    cfg = AllocationConfig.from_dict(
        {
            "costs": {
                "rank_costs": [0, 1, 2, 3, 4],
                "allow_unranked": False,
                "strict_preference_tiebreak": True,
            },
            "solver": {"epsilon_suboptimal": 0.1},
        }
    )
    world = (students, topics, [factories.make_coach("c1", capacity=4)], [])
    result = solve_allocation(*world, cfg)
    placement = {a.student_id: a.topic_id for a in result.assignments}
    assert placement["s2"] == "tA"
    assert placement["s3"] == "tC"
