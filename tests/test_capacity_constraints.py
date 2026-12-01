from __future__ import annotations

from types import SimpleNamespace

import pytest

from thesis_allocation.engine.bounds import max_students_within_rank
from thesis_allocation.engine.config import AllocationConfig, CapacityConfig
from thesis_allocation.engine.entities import UNCONSTRAINED_CAPACITY
from thesis_allocation.engine.solver import solve_allocation
from thesis_allocation.engine.validate import validate_inputs


def _split_world(factories: SimpleNamespace):
    students = [
        factories.make_student(f"s{i}", ("t1", "t2"), cost_overrides={"t2": 100}) for i in range(5)
    ]
    topics = [
        factories.make_topic("t1", coach_ids=("c1", "c2"), department_id="d1", capacity=4),
        factories.make_topic("t2", "c3", "d1", capacity=5),
    ]
    coaches = [
        factories.make_coach("c1", capacity=2),
        factories.make_coach("c2", capacity=2),
        factories.make_coach("c3", capacity=5),
    ]
    departments = [factories.make_department("d1")]
    return students, topics, coaches, departments


def test_shared_topic_splits_across_coaches(factories: SimpleNamespace) -> None:
    world = _split_world(factories)
    cfg = AllocationConfig(
        capacity=CapacityConfig(allow_topic_overflow=False, allow_coach_overflow=False)
    )
    result = solve_allocation(*world, cfg)

    assert result.status == "optimal"
    on_shared = [a for a in result.assignments if a.topic_id == "t1"]
    assert len(on_shared) == 4
    assert len(result.assignments) == 5

    chosen = [a.coach_id for a in on_shared]
    assert set(chosen) == {"c1", "c2"}
    assert chosen.count("c1") == 2 and chosen.count("c2") == 2

    fills = result.diagnostics.coaches
    assert fills["c1"].assigned == 2 and fills["c2"].assigned == 2
    assert fills["c1"].overfilled is False and fills["c2"].overfilled is False


def test_shared_topic_coach_capacity_overflow_applies_to_split(
    factories: SimpleNamespace,
) -> None:
    students, topics, coaches, departments = _split_world(factories)
    topics[0] = factories.make_topic("t1", coach_ids=("c1", "c2"), department_id="d1", capacity=5)
    cfg = AllocationConfig(
        capacity=CapacityConfig(allow_topic_overflow=False, allow_coach_overflow=False)
    )
    tight = solve_allocation(students, topics, coaches, departments, cfg)
    assert sum(1 for a in tight.assignments if a.topic_id == "t1") == 4

    coaches[0] = factories.make_coach("c1", capacity=3)
    loose_cfg = AllocationConfig(
        capacity=CapacityConfig(
            allow_topic_overflow=False, allow_coach_overflow=True, coach_overflow_penalty=50
        )
    )
    loose = solve_allocation(students, topics, coaches, departments, loose_cfg)
    assert len(loose.assignments) == 5


def _min_world(factories: SimpleNamespace):
    students = [
        factories.make_student(f"s{i}", ("t1", "t2"), cost_overrides={"t1": 10, "t2": 0})
        for i in range(4)
    ]
    topics = [
        factories.make_topic("t1", "c1", "d1", capacity=4),
        factories.make_topic("t2", "c2", "d1", capacity=4),
    ]
    coaches = [
        factories.make_coach("c1", capacity=4),
        factories.make_coach("c2", capacity=4),
    ]
    departments = [factories.make_department("d1")]
    return students, topics, coaches, departments


def test_topic_min_soft_pulls_students_in(factories: SimpleNamespace) -> None:
    students, topics, coaches, departments = _min_world(factories)
    topics[0] = factories.make_topic("t1", "c1", "d1", capacity=4, min_capacity=2)
    cfg = AllocationConfig(capacity=CapacityConfig(topic_min_mode="soft"))
    result = solve_allocation(students, topics, coaches, departments, cfg)

    assert result.status == "optimal"
    fill = result.diagnostics.topics["t1"]
    assert fill.assigned == 2
    assert fill.min_capacity == 2 and fill.shortfall == 0


def test_topic_min_hard_enforces_lower_bound(factories: SimpleNamespace) -> None:
    students, topics, coaches, departments = _min_world(factories)
    topics[0] = factories.make_topic("t1", "c1", "d1", capacity=4, min_capacity=2)
    cfg = AllocationConfig(capacity=CapacityConfig(topic_min_mode="hard"))
    result = solve_allocation(students, topics, coaches, departments, cfg)

    assert result.diagnostics.topics["t1"].assigned == 2


def test_topic_min_soft_pays_shortfall_when_too_costly(factories: SimpleNamespace) -> None:
    students, topics, coaches, departments = _min_world(factories)
    students = [
        factories.make_student(f"s{i}", ("t1", "t2"), cost_overrides={"t1": 5000, "t2": 0})
        for i in range(4)
    ]
    topics[0] = factories.make_topic("t1", "c1", "d1", capacity=4, min_capacity=2)
    cfg = AllocationConfig(capacity=CapacityConfig(topic_min_mode="soft"))
    result = solve_allocation(students, topics, coaches, departments, cfg)

    fill = result.diagnostics.topics["t1"]
    assert fill.assigned == 0 and fill.shortfall == 2


def test_topic_min_hard_makes_model_infeasible(factories: SimpleNamespace) -> None:
    students, topics, coaches, departments = _min_world(factories)
    students = students[:2]
    topics[0] = factories.make_topic("t1", "c1", "d1", capacity=4, min_capacity=3)
    cfg = AllocationConfig(capacity=CapacityConfig(topic_min_mode="hard"))
    result = solve_allocation(students, topics, coaches, departments, cfg)

    assert result.status == "infeasible"
    assert result.assignments == []
    assert len(result.unassigned) == 2


def test_coach_min_soft_and_hard(factories: SimpleNamespace) -> None:
    students, topics, coaches, departments = _min_world(factories)
    coaches[0] = factories.make_coach("c1", capacity=4, min_capacity=2)

    soft = AllocationConfig(capacity=CapacityConfig(coach_min_mode="soft"))
    result = solve_allocation(students, topics, coaches, departments, soft)
    fill = result.diagnostics.coaches["c1"]
    assert fill.assigned == 2
    assert fill.min_capacity == 2 and fill.shortfall == 0

    hard = AllocationConfig(capacity=CapacityConfig(coach_min_mode="hard"))
    result = solve_allocation(students, topics, coaches, departments, hard)
    assert result.diagnostics.coaches["c1"].assigned == 2


def test_topic_target_pulls_toward_target(factories: SimpleNamespace) -> None:
    students, topics, coaches, departments = _min_world(factories)
    topics[0] = factories.make_topic("t1", "c1", "d1", capacity=4, target=2)
    cfg = AllocationConfig()
    result = solve_allocation(students, topics, coaches, departments, cfg)

    fill = result.diagnostics.topics["t1"]
    assert fill.assigned == 2
    assert fill.target == 2


def test_coach_and_dept_targets_shape_the_solution(factories: SimpleNamespace) -> None:
    students, topics, coaches, departments = _min_world(factories)
    coaches[0] = factories.make_coach("c1", capacity=4, target=2)
    departments = [factories.make_department("d1", desired_min=0, desired_max=None, target=4)]
    cfg = AllocationConfig()
    result = solve_allocation(students, topics, coaches, departments, cfg)

    fill = result.diagnostics.coaches["c1"]
    assert fill.assigned == 2 and fill.target == 2
    assert result.diagnostics.departments["d1"].target == 4
    assert result.diagnostics.departments["d1"].assigned == 4


def test_sentinel_topic_capacity_is_unbounded(factories: SimpleNamespace) -> None:
    students = [factories.make_student(f"s{i}", ("t1",)) for i in range(3)]
    topics = [factories.make_topic("t1", "c1", "d1", capacity=UNCONSTRAINED_CAPACITY)]
    coaches = [factories.make_coach("c1", capacity=UNCONSTRAINED_CAPACITY)]
    departments = [factories.make_department("d1")]
    cfg = AllocationConfig(
        capacity=CapacityConfig(allow_topic_overflow=False, allow_coach_overflow=False)
    )
    result = solve_allocation(students, topics, coaches, departments, cfg)

    assert result.status == "optimal"
    assert len(result.assignments) == 3
    fill = result.diagnostics.topics["t1"]
    assert fill.assigned == 3 and fill.overfilled is False

    assert max_students_within_rank(students, topics, coaches, 1) == 3


def test_validate_min_above_capacity_is_error(factories: SimpleNamespace) -> None:
    students = [factories.make_student("s1", ("t1",))]
    topics = [factories.make_topic("t1", "c1", "d1", capacity=2, min_capacity=3)]
    coaches = [factories.make_coach("c1", capacity=1, min_capacity=2)]
    departments = [factories.make_department("d1")]
    report = validate_inputs(students, topics, coaches, departments, AllocationConfig.default())
    assert any("Topic 't1': min_capacity (3)" in e for e in report.errors)
    assert any("Coach 'c1': min_capacity (2)" in e for e in report.errors)


def test_validate_target_outside_bounds_warns(factories: SimpleNamespace) -> None:
    students = [factories.make_student("s1", ("t1", "t2"))]
    topics = [
        factories.make_topic("t1", "c1", "d1", capacity=2, min_capacity=0, target=5),
        factories.make_topic("t2", "c2", "d1", capacity=2, min_capacity=2, target=1),
    ]
    coaches = [factories.make_coach("c1", capacity=2, target=9)]
    departments = [
        factories.make_department("d1", desired_min=0, desired_max=1, target=4),
    ]
    report = validate_inputs(students, topics, coaches, departments, AllocationConfig.default())
    assert any("Topic 't1': target (5)" in w for w in report.warnings)
    assert any("Topic 't2': target (1)" in w for w in report.warnings)
    assert any("Coach 'c1': target (9)" in w for w in report.warnings)
    assert any("Department 'd1': target (4)" in w for w in report.warnings)


def test_validate_sentinel_capacity_accepts_any_target(factories: SimpleNamespace) -> None:
    students = [factories.make_student("s1", ("t1",))]
    topics = [factories.make_topic("t1", "c1", "d1", capacity=UNCONSTRAINED_CAPACITY, target=7)]
    coaches = [factories.make_coach("c1", capacity=2)]
    departments = [factories.make_department("d1", desired_min=0, desired_max=None, target=7)]
    report = validate_inputs(students, topics, coaches, departments, AllocationConfig.default())
    assert not any("target" in w for w in report.warnings)


def test_validate_summed_minima_warn(factories: SimpleNamespace) -> None:
    students = [factories.make_student("s1", ("t1",))]
    topics = [factories.make_topic("t1", "c1", "d1", capacity=5, min_capacity=3)]
    coaches = [factories.make_coach("c1", capacity=5, min_capacity=3)]
    departments = [factories.make_department("d1")]
    report = validate_inputs(students, topics, coaches, departments, AllocationConfig.default())
    assert any("Summed topic minima (3)" in w for w in report.warnings)
    assert any("Summed coach minima (3)" in w for w in report.warnings)


def test_balance_topics_uses_explicit_target(factories: SimpleNamespace) -> None:
    from thesis_allocation.engine.config import SolverConfig

    students, topics, coaches, departments = _min_world(factories)
    topics[0] = factories.make_topic("t1", "c1", "d1", capacity=4, target=2)
    cfg = AllocationConfig(solver=SolverConfig(epsilon_suboptimal=0.5, balance_target="topics"))
    result = solve_allocation(students, topics, coaches, departments, cfg)
    assert result.status == "optimal"
    assert result.epsilon_phase2 in (True, False)
    assert len(result.assignments) == 4


@pytest.mark.parametrize("mode", ["soft", "hard"])
def test_min_modes_agree_when_satisfiable(factories: SimpleNamespace, mode: str) -> None:
    students, topics, coaches, departments = _min_world(factories)
    topics[0] = factories.make_topic("t1", "c1", "d1", capacity=4, min_capacity=2)
    coaches[0] = factories.make_coach("c1", capacity=4, min_capacity=2)
    cfg = AllocationConfig(capacity=CapacityConfig(topic_min_mode=mode, coach_min_mode=mode))
    result = solve_allocation(students, topics, coaches, departments, cfg)
    assert result.status == "optimal"
    assert result.diagnostics.topics["t1"].assigned == 2
    assert result.diagnostics.coaches["c1"].assigned == 2
