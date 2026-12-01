from __future__ import annotations

from types import SimpleNamespace

import pytest

from thesis_allocation.engine.config import (
    AllocationConfig,
    CapacityConfig,
    CostConfig,
)
from thesis_allocation.engine.fills import Fills
from thesis_allocation.engine.solver import (
    INFEASIBLE_REASON,
    NO_ADMISSIBLE_REASON,
    solve_allocation,
)
from thesis_allocation.engine.validate import validate_inputs


def test_solve_forced_assignment_honored(small_world: dict[str, list]) -> None:
    result = solve_allocation(
        small_world["students"],
        small_world["topics"],
        small_world["coaches"],
        small_world["departments"],
        AllocationConfig.default(),
    )
    assert result.status == "optimal"
    assert len(result.assignments) == 3
    forced_row = next(a for a in result.assignments if a.student_id == "s3")
    assert forced_row.topic_id == "t3"
    assert forced_row.forced is True
    assert forced_row.preference_rank == 1
    assert result.unassigned == []
    assert result.objective == 0.0


def test_solve_forced_beats_cheaper_preference(factories: SimpleNamespace) -> None:
    students = [factories.make_student("s1", preferences=("t1", "t2"), forced_topic="t2")]
    topics = [factories.make_topic("t1"), factories.make_topic("t2", coach_ids="c1")]
    coaches = [factories.make_coach("c1", capacity=5)]
    departments = [factories.make_department("d1")]
    result = solve_allocation(students, topics, coaches, departments, AllocationConfig.default())
    assert result.status == "optimal"
    row = result.assignments[0]
    assert row.student_id == "s1"
    assert row.topic_id == "t2"
    assert row.forced is True
    assert row.preference_rank == 2
    assert row.effective_cost == 1


def test_solve_banned_topic_excluded(factories: SimpleNamespace) -> None:
    students = [factories.make_student("s1", preferences=("t1", "t2"), banned_topics=("t1",))]
    topics = [factories.make_topic("t1"), factories.make_topic("t2", coach_ids="c1")]
    coaches = [factories.make_coach("c1", capacity=5)]
    departments = [factories.make_department("d1")]
    result = solve_allocation(students, topics, coaches, departments, AllocationConfig.default())
    assert result.status == "optimal"
    assert result.assignments[0].topic_id == "t2"
    assert result.assignments[0].preference_rank == 2
    assert result.assignments[0].effective_cost == 1


def test_solve_dept_soft_shortfall_penalised(factories: SimpleNamespace) -> None:
    students = [factories.make_student("s1", preferences=("t1", "t2"))]
    topics = [
        factories.make_topic("t1", department_id="d1"),
        factories.make_topic("t2", department_id="d2", coach_ids="c1"),
    ]
    coaches = [factories.make_coach("c1", capacity=5)]
    departments = [factories.make_department("d1", desired_min=5), factories.make_department("d2")]
    cfg = AllocationConfig.default()
    result = solve_allocation(students, topics, coaches, departments, cfg)
    assert result.status == "optimal"
    assert len(result.assignments) == 1
    assert result.assignments[0].topic_id == "t1"
    assert result.objective == 4000.0
    assert result.diagnostics.departments["d1"].shortfall == 4
    assert result.diagnostics.departments["d1"].assigned == 1


def test_solve_dept_hard_min_infeasible_without_crash(factories: SimpleNamespace) -> None:
    students = [factories.make_student("s1", preferences=("t1",))]
    topics = [factories.make_topic("t1", department_id="d1")]
    coaches = [factories.make_coach("c1", capacity=5)]
    departments = [factories.make_department("d1", desired_min=5)]
    cfg = AllocationConfig(capacity=CapacityConfig(dept_min_mode="hard"))
    result = solve_allocation(students, topics, coaches, departments, cfg)
    assert result.status == "infeasible"
    assert result.assignments == []
    assert result.objective is None
    assert result.unassigned == [("s1", INFEASIBLE_REASON)]


def test_solve_unranked_fallback_when_prefs_unsatisfiable(factories: SimpleNamespace) -> None:
    students = [
        factories.make_student("s1", preferences=("t1", "t2"), forced_topic="t1"),
        factories.make_student("s2", preferences=("t1",)),
    ]
    topics = [
        factories.make_topic("t1"),
        factories.make_topic("t3", coach_ids="c1"),
    ]
    coaches = [factories.make_coach("c1", capacity=5)]
    departments = [factories.make_department("d1")]
    cfg = AllocationConfig(capacity=CapacityConfig(allow_topic_overflow=False))
    result = solve_allocation(students, topics, coaches, departments, cfg)
    assert result.status == "optimal"
    row = next(a for a in result.assignments if a.student_id == "s2")
    assert row.topic_id == "t3"
    assert row.preference_rank is None
    assert row.effective_cost == 5000


def test_solve_topic_overflow_only_when_allowed(factories: SimpleNamespace) -> None:
    students = [factories.make_student(f"s{i}", preferences=("t1",)) for i in (1, 2, 3)]
    topics = [factories.make_topic("t1", capacity=1)]
    coaches = [factories.make_coach("c1", capacity=10)]
    departments = [factories.make_department("d1")]

    allowed = AllocationConfig(
        capacity=CapacityConfig(allow_topic_overflow=True, allow_coach_overflow=True)
    )
    result = solve_allocation(students, topics, coaches, departments, allowed)
    assert result.status == "optimal"
    assert len(result.assignments) == 3
    assert all(a.via_topic_overflow for a in result.assignments)
    assert result.diagnostics.topics["t1"].overfilled is True
    assert result.diagnostics.topics["t1"].assigned == 3
    assert result.objective == 1600.0

    forbidden = AllocationConfig(capacity=CapacityConfig(allow_topic_overflow=False))
    result = solve_allocation(students, topics, coaches, departments, forbidden)
    assert result.status == "infeasible"
    assert result.assignments == []


def test_solve_coach_overflow_only_when_allowed(factories: SimpleNamespace) -> None:
    students = [factories.make_student(f"s{i}", preferences=("t1",)) for i in (1, 2)]
    topics = [factories.make_topic("t1", capacity=3)]
    coaches = [factories.make_coach("c1", capacity=1)]
    departments = [factories.make_department("d1")]

    allowed = AllocationConfig(
        capacity=CapacityConfig(allow_topic_overflow=True, allow_coach_overflow=True)
    )
    result = solve_allocation(students, topics, coaches, departments, allowed)
    assert result.status == "optimal"
    assert len(result.assignments) == 2
    assert all(a.via_coach_overflow for a in result.assignments)
    assert result.diagnostics.coaches["c1"].overfilled is True

    forbidden = AllocationConfig(
        capacity=CapacityConfig(allow_topic_overflow=False, allow_coach_overflow=False)
    )
    result = solve_allocation(students, topics, coaches, departments, forbidden)
    assert result.status == "infeasible"


def test_solve_zero_admissible_student_unassigned(factories: SimpleNamespace) -> None:
    students = [
        factories.make_student("s1", preferences=("t1", "t2"), banned_topics=("t1", "t2")),
        factories.make_student("s2", preferences=("t1",)),
    ]
    topics = [factories.make_topic("t1"), factories.make_topic("t2", coach_ids="c1")]
    coaches = [factories.make_coach("c1", capacity=5)]
    departments = [factories.make_department("d1")]
    result = solve_allocation(students, topics, coaches, departments, AllocationConfig.default())
    assert result.status == "optimal"
    assert [a.student_id for a in result.assignments] == ["s2"]
    assert result.unassigned == [("s1", NO_ADMISSIBLE_REASON)]


def test_solve_forced_conflict_respects_overflow_policy(factories: SimpleNamespace) -> None:
    students = [
        factories.make_student("a", preferences=("t1",), forced_topic="t1"),
        factories.make_student("b", preferences=("t2",), forced_topic="t1"),
    ]
    topics = [
        factories.make_topic("t1"),
        factories.make_topic("t2", coach_ids="c1", department_id="d1"),
    ]
    coaches = [factories.make_coach("c1", capacity=5)]
    departments = [factories.make_department("d1")]

    allowed = AllocationConfig(
        capacity=CapacityConfig(allow_topic_overflow=True, allow_coach_overflow=True)
    )
    result = solve_allocation(students, topics, coaches, departments, allowed)
    assert result.status == "optimal"
    assert [a.topic_id for a in result.assignments] == ["t1", "t1"]
    assert all(a.forced for a in result.assignments)
    assert result.diagnostics.topics["t1"].overfilled is True
    assert result.objective == 5800.0

    strict = AllocationConfig(capacity=CapacityConfig(allow_topic_overflow=False))
    result = solve_allocation(students, topics, coaches, departments, strict)
    assert result.status == "infeasible"
    assert result.assignments == []
    assert result.unassigned == [
        ("a", INFEASIBLE_REASON),
        ("b", INFEASIBLE_REASON),
    ]


def test_solve_forced_banned_topic_is_infeasible(factories: SimpleNamespace) -> None:
    students = [
        factories.make_student("s1", preferences=("t1",), forced_topic="t1", banned_topics=("t1",)),
        factories.make_student("s2", preferences=("t1",)),
    ]
    topics = [factories.make_topic("t1")]
    coaches = [factories.make_coach("c1", capacity=5)]
    departments = [factories.make_department("d1")]
    result = solve_allocation(students, topics, coaches, departments, AllocationConfig.default())
    assert result.status == "infeasible"
    assert result.assignments == []
    assert ("s1", "forced topic 't1' is banned or unknown") in result.unassigned
    assert ("s2", INFEASIBLE_REASON) in result.unassigned


def test_solve_deterministic(factories: SimpleNamespace) -> None:
    def build_world() -> tuple[list, list, list, list]:
        students = [
            factories.make_student("s1", ("t1", "t2", "t3", "t4")),
            factories.make_student("s2", ("t2", "t3", "t1")),
            factories.make_student("s3", ("t3", "t4", "t1"), forced_topic="t3"),
            factories.make_student("s4", ("t4", "t2"), banned_topics=("t1",)),
            factories.make_student("s5", ("t2",)),
        ]
        topics = [
            factories.make_topic("t1", "c1", "d1", capacity=1),
            factories.make_topic("t2", "c1", "d1", capacity=1),
            factories.make_topic("t3", "c2", "d2", capacity=2),
            factories.make_topic("t4", "c2", "d2", capacity=1),
        ]
        coaches = [factories.make_coach("c1", capacity=3), factories.make_coach("c2", capacity=3)]
        departments = [
            factories.make_department("d1", desired_min=1, desired_max=2),
            factories.make_department("d2", desired_min=1),
        ]
        return students, topics, coaches, departments

    cfg = AllocationConfig.default()
    first = solve_allocation(*build_world(), cfg)
    second = solve_allocation(*build_world(), cfg)
    assert first.status == second.status == "optimal"
    assert first.objective == second.objective
    assert first.assignments == second.assignments
    assert first.unassigned == second.unassigned


def test_solve_diagnostics_shape(small_world: dict[str, list]) -> None:
    result = solve_allocation(
        small_world["students"],
        small_world["topics"],
        small_world["coaches"],
        small_world["departments"],
        AllocationConfig.default(),
    )
    diag = result.diagnostics
    assert set(diag.topics) == {"t1", "t2", "t3"}
    assert set(diag.coaches) == {"c1", "c2"}
    assert set(diag.departments) == {"d1", "d2"}
    assert diag.departments["d1"].capacity == 3
    assert len(result.assignments) == 3 and result.unassigned == []
    assert isinstance(result.solve_time_sec, float)


def test_solve_empty_input_is_optimal_noop() -> None:
    result = solve_allocation([], [], [], [], AllocationConfig.default())
    assert result.status == "optimal"
    assert result.assignments == []
    assert result.objective == 0.0
    assert result.diagnostics == Fills({}, {}, {})


def test_solve_dept_max_enforced_only_when_configured(factories: SimpleNamespace) -> None:
    students = [factories.make_student(f"s{i}", preferences=("t1", "t2")) for i in (1, 2)]
    topics = [
        factories.make_topic("t1", capacity=5),
        factories.make_topic("t2", department_id="d2", coach_ids="c1", capacity=5),
    ]
    coaches = [factories.make_coach("c1", capacity=10)]
    departments = [
        factories.make_department("d1", desired_min=0, desired_max=1),
        factories.make_department("d2"),
    ]

    lax = AllocationConfig(capacity=CapacityConfig(enforce_dept_max=False))
    result = solve_allocation(students, topics, coaches, departments, lax)
    assert result.status == "optimal"
    assert len(result.assignments) == 2
    assert result.diagnostics.departments["d1"].assigned == 2

    for strict in (
        AllocationConfig.default(),
        AllocationConfig(capacity=CapacityConfig(dept_max_mode="hard")),
    ):
        result = solve_allocation(students, topics, coaches, departments, strict)
        assert result.status == "optimal"
        assert result.diagnostics.departments["d1"].assigned == 1
    result = solve_allocation(students, topics, coaches, departments, strict)
    assert result.status == "optimal"
    assert len(result.assignments) == 2
    assert result.diagnostics.departments["d1"].assigned == 1
    assert result.diagnostics.departments["d2"].assigned == 1


def test_validate_then_solve_happy_path(small_world: dict[str, list]) -> None:
    report = validate_inputs(
        small_world["students"],
        small_world["topics"],
        small_world["coaches"],
        small_world["departments"],
        AllocationConfig.default(),
    )
    assert report.errors == []
    result = solve_allocation(
        small_world["students"],
        small_world["topics"],
        small_world["coaches"],
        small_world["departments"],
        AllocationConfig.default(),
    )
    assert result.status == "optimal"


def test_assignment_records_recomputed_fields(factories: SimpleNamespace) -> None:
    students = [factories.make_student("s1", ("t1", "t2"), cost_overrides={"t2": 42})]
    topics = [factories.make_topic("t1"), factories.make_topic("t2", coach_ids="c1")]
    coaches = [factories.make_coach("c1", capacity=5)]
    departments = [factories.make_department("d1")]
    cfg = AllocationConfig(costs=CostConfig(unranked_cost=999))
    result = solve_allocation(students, topics, coaches, departments, cfg)
    row = result.assignments[0]
    assert row.topic_id == "t1"
    assert row.effective_cost == 0
    assert row.preference_rank == 1
    assert not row.forced
    assert not row.via_topic_overflow


def test_an_empty_cohort_still_meets_the_minimums(factories) -> None:
    students = [factories.make_student("s1", preferences=("t1",), banned_topics=("t1",))]
    topics = [factories.make_topic("t1")]
    coaches = [factories.make_coach("c1")]
    departments = [factories.make_department("d1", desired_min=1)]
    hard = AllocationConfig.from_dict({"capacity": {"dept_min_mode": "hard"}})
    soft = AllocationConfig.default()
    assert solve_allocation(students, topics, coaches, departments, hard).status == "infeasible"
    result = solve_allocation(students, topics, coaches, departments, soft)
    assert result.status == "optimal"
    assert result.objective == float(soft.capacity.dept_shortfall_penalty)
    assert result.unassigned == [("s1", NO_ADMISSIBLE_REASON)]


def test_ids_that_differ_only_in_punctuation_solve(factories) -> None:
    students = [factories.make_student("s1", preferences=("a-b", "a_b"))]
    topics = [
        factories.make_topic("a-b", coach_ids=("c-1", "c_1")),
        factories.make_topic("a_b", coach_ids=("c-1", "c_1")),
    ]
    coaches = [factories.make_coach("c-1"), factories.make_coach("c_1")]
    result = solve_allocation(
        students, topics, coaches, [factories.make_department("d1")], AllocationConfig.default()
    )
    assert result.status == "optimal"
    assert [a.topic_id for a in result.assignments] == ["a-b"]


def test_an_optimal_run_that_placed_nobody_explains_its_objective(factories) -> None:
    from thesis_allocation.engine.results import empty_cohort_note

    cfg = AllocationConfig.default()
    departments = [factories.make_department("d1", desired_min=2)]
    world = ([factories.make_topic("t1")], [factories.make_coach("c1")], departments)
    result = solve_allocation([], *world, cfg)
    assert result.status == "optimal"
    assert result.assignments == []
    assert result.objective == 2.0 * cfg.capacity.dept_shortfall_penalty

    note = empty_cohort_note(result.status, len(result.assignments), result.objective)
    assert note == (
        "no student was eligible for a topic; the objective is the penalty for the "
        "minimums and targets that stay unmet"
    )
    assert empty_cohort_note("optimal", 0, 0.0) == "no student was eligible for a topic"
    assert empty_cohort_note("optimal", 0, None) == "no student was eligible for a topic"
    assert empty_cohort_note("optimal", 3, 10.0) is None
    assert empty_cohort_note("time_limit", 0, 10.0) is None
    assert empty_cohort_note("infeasible", 0, None) is None


@pytest.mark.parametrize(
    "solver_cfg",
    [{"leximin_phase2": True}, {"epsilon_suboptimal": 0.25}],
    ids=["leximin", "epsilon"],
)
def test_an_empty_cohort_runs_no_second_phase(factories, solver_cfg) -> None:
    cfg = AllocationConfig.from_dict({"solver": solver_cfg})
    departments = [factories.make_department("d1", desired_min=1)]
    world = ([factories.make_topic("t1")], [factories.make_coach("c1")], departments)
    result = solve_allocation([], *world, cfg)
    assert result.status == "optimal"
    assert result.assignments == []
    assert result.leximin_applied is False and result.leximin_passes == 0
    assert result.epsilon_phase2 is False
    assert result.objective == float(cfg.capacity.dept_shortfall_penalty)
