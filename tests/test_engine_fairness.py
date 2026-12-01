from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from thesis_allocation.engine.analysis import compute_analysis, equal_claims, justified_envy
from thesis_allocation.engine.config import (
    BALANCE_TARGETS,
    AllocationConfig,
    CapacityConfig,
    CostConfig,
    SolverConfig,
)
from thesis_allocation.engine.entities import UNCONSTRAINED_CAPACITY, Assignment
from thesis_allocation.engine.fills import Fill
from thesis_allocation.engine.solver import solve_allocation


def _assign(
    sid: str, tid: str, rank: int | None, cost: int = 0, forced: bool = False
) -> Assignment:
    return Assignment(
        student_id=sid, topic_id=tid, preference_rank=rank, effective_cost=cost, forced=forced
    )


def test_config_new_fields_default_and_round_trip() -> None:
    cfg = AllocationConfig.default()
    assert cfg.capacity.enforce_dept_max is True
    assert cfg.capacity.dept_max_mode == "soft"
    assert cfg.capacity.dept_overflow_penalty == 6000
    assert cfg.solver.balance_target == "topics"
    cfg = AllocationConfig(
        capacity=CapacityConfig(
            enforce_dept_max=True, dept_max_mode="soft", dept_overflow_penalty=50
        ),
        solver=SolverConfig(epsilon_suboptimal=0.1, balance_target="coaches"),
    )
    restored = AllocationConfig.from_dict(json.loads(json.dumps(cfg.to_dict())))
    assert restored == cfg


def test_config_validates_new_fields() -> None:
    bad = AllocationConfig(
        capacity=CapacityConfig(dept_max_mode="maybe", dept_overflow_penalty=-1),
        solver=SolverConfig(balance_target="students"),
    )
    errors = " ".join(bad.validate())
    assert "capacity.dept_max_mode" in errors
    assert "capacity.dept_overflow_penalty" in errors
    assert "solver.balance_target" in errors
    assert all(target in errors for target in BALANCE_TARGETS)
    with pytest.raises(ValueError):
        AllocationConfig.from_dict({"solver": {"balance_target": "students"}})


def _dept_max_world(factories: SimpleNamespace):
    students = [factories.make_student(f"s{i}", preferences=("t1", "t2")) for i in (1, 2)]
    topics = [
        factories.make_topic("t1", capacity=5),
        factories.make_topic("t2", department_id="d2", coach_ids=("c1",), capacity=5),
    ]
    coaches = [factories.make_coach("c1", capacity=10)]
    departments = [
        factories.make_department("d1", desired_min=0, desired_max=1),
        factories.make_department("d2"),
    ]
    return students, topics, coaches, departments


def test_soft_dept_max_overflows_when_cheaper(factories: SimpleNamespace) -> None:
    world = _dept_max_world(factories)
    cfg = AllocationConfig(
        costs=CostConfig(rank_costs=(0, 10, 100, 101, 102)),
        capacity=CapacityConfig(
            enforce_dept_max=True, dept_max_mode="soft", dept_overflow_penalty=1
        ),
    )
    result = solve_allocation(*world, cfg)
    assert result.status == "optimal"
    fill = result.diagnostics.departments["d1"]
    assert fill.assigned == 2 and fill.overflow == 1
    assert result.objective == pytest.approx(1.0)


def test_soft_dept_max_holds_when_penalty_is_large(factories: SimpleNamespace) -> None:
    world = _dept_max_world(factories)
    cfg = AllocationConfig(
        capacity=CapacityConfig(
            enforce_dept_max=True, dept_max_mode="soft", dept_overflow_penalty=1000
        )
    )
    result = solve_allocation(*world, cfg)
    fills = result.diagnostics.departments
    assert fills["d1"].assigned == 1 and fills["d1"].overflow == 0
    assert fills["d2"].assigned == 1 and fills["d2"].overflow == 0
    assert result.objective == pytest.approx(1.0)


def test_hard_dept_max_has_zero_overflow_key(factories: SimpleNamespace) -> None:
    world = _dept_max_world(factories)
    cfg = AllocationConfig(capacity=CapacityConfig(enforce_dept_max=True))
    result = solve_allocation(*world, cfg)
    assert result.diagnostics.departments["d1"] == Fill(
        assigned=1, capacity=1, min_capacity=0, target=None
    )


def _balance_world(factories: SimpleNamespace):
    students = [
        factories.make_student(f"s{i}", preferences=("t1", "t2"), cost_overrides={"t1": 0, "t2": 0})
        for i in range(4)
    ]
    topics = [
        factories.make_topic("t1", "c1", "d1", capacity=4),
        factories.make_topic("t2", "c2", "d1", capacity=4),
    ]
    coaches = [factories.make_coach("c1", capacity=1), factories.make_coach("c2", capacity=3)]
    departments = [factories.make_department("d1")]
    return students, topics, coaches, departments


@pytest.mark.parametrize("target", BALANCE_TARGETS)
def test_balance_targets_run_and_keep_cost_bound(factories: SimpleNamespace, target: str) -> None:
    world = _balance_world(factories)
    cfg = AllocationConfig(solver=SolverConfig(epsilon_suboptimal=0.5, balance_target=target))
    result = solve_allocation(*world, cfg)
    assert result.status == "optimal"
    assert len(result.assignments) == 4
    assert result.objective == pytest.approx(0.0)


def test_zero_cost_optimum_without_slack_reports_objective_and_balances(
    factories: SimpleNamespace,
) -> None:
    world = _balance_world(factories)
    cfg = AllocationConfig(
        capacity=CapacityConfig(allow_topic_overflow=False, allow_coach_overflow=False),
        solver=SolverConfig(epsilon_suboptimal=0.5, balance_target="coaches"),
    )
    result = solve_allocation(*world, cfg)
    assert result.status == "optimal"
    assert result.objective == pytest.approx(0.0)
    assert result.epsilon_phase2 is True


def test_balance_coaches_spreads_proportionally(factories: SimpleNamespace) -> None:
    world = _balance_world(factories)
    cfg = AllocationConfig(solver=SolverConfig(epsilon_suboptimal=0.5, balance_target="coaches"))
    result = solve_allocation(*world, cfg)
    assert result.epsilon_phase2 is True
    fills = result.diagnostics.coaches
    assert fills["c1"].assigned == 1 and fills["c2"].assigned == 3


def test_balance_coaches_with_no_constrained_coach_keeps_phase1(
    factories: SimpleNamespace,
) -> None:
    students, topics, _, departments = _balance_world(factories)
    coaches = [factories.make_coach(c, capacity=UNCONSTRAINED_CAPACITY) for c in ("c1", "c2")]
    cfg = AllocationConfig(solver=SolverConfig(epsilon_suboptimal=0.5, balance_target="coaches"))
    result = solve_allocation(students, topics, coaches, departments, cfg)
    assert result.status == "optimal"
    assert result.epsilon_phase2 is False


def test_justified_envy_counts_stronger_claims(factories: SimpleNamespace) -> None:
    f = factories
    students = [
        f.make_student("a", ("t1", "t2")),
        f.make_student("b", ("t3", "t1")),
        f.make_student("c", ("t1", "t3")),
        f.make_student("d", ("t1",)),
    ]
    assignments = [_assign("a", "t2", 2), _assign("b", "t1", 2), _assign("c", "t1", 1)]
    assert justified_envy(students, assignments) == (2, 2)
    assert equal_claims(students, assignments) == (2, 2)

    forced = [_assign("a", "t2", 2), _assign("b", "t1", 2, forced=True), _assign("c", "t1", 1)]
    assert justified_envy(students, forced) == (0, 0)
    assert equal_claims(students, forced) == (2, 2)

    banned = [f.make_student("a", ("t1", "t2"), banned_topics=("t1",))]
    assert justified_envy(banned + students[1:], assignments) == (1, 1)
    assert equal_claims(banned + students[1:], assignments) == (1, 1)


def test_fairness_worst_off_and_envy_in_analysis(factories: SimpleNamespace) -> None:
    f = factories
    students = [
        f.make_student("a", ("t1", "t2", "t3", "t4", "t5")),
        f.make_student("b", ("t1", "t2")),
        f.make_student("c", ("t9",)),
    ]
    topics = [f.make_topic(t, capacity=2) for t in ("t1", "t2", "t3", "t4", "t5", "t9")]
    m = compute_analysis(
        students,
        topics,
        [f.make_coach("c1", capacity=9)],
        [f.make_department()],
        [_assign("a", "t4", 4), _assign("b", "t2", 2), _assign("c", "t1", None)],
    )
    assert m.fairness.worst_rank == 4
    assert m.fairness.n_bottom == 2
    assert m.fairness.envy_students == 2
    assert m.fairness.envy_pairs == 2
    assert (m.fairness.equal_claim_students, m.fairness.equal_claim_pairs) == (1, 1)


def test_equal_claims_report_the_squeeze_case(factories: SimpleNamespace) -> None:
    f = factories
    students = [
        f.make_student("a", ("t4", "t5", "t6"), pref_tiers=(1, 1, 1)),
        f.make_student("b", ("t5", "t9")),
    ]
    assignments = [_assign("a", "t5", 1), _assign("b", "t9", 2)]
    assert justified_envy(students, assignments) == (0, 0)
    assert equal_claims(students, assignments) == (1, 1)

    topics = [f.make_topic(t, capacity=1) for t in ("t4", "t5", "t6", "t9")]
    m = compute_analysis(
        students, topics, [f.make_coach("c1", capacity=4)], [f.make_department()], assignments
    )
    assert (m.fairness.envy_students, m.fairness.envy_pairs) == (0, 0)
    assert (m.fairness.equal_claim_students, m.fairness.equal_claim_pairs) == (1, 1)


def test_equal_claims_stay_zero_when_ranks_differ(factories: SimpleNamespace) -> None:
    f = factories
    students = [
        f.make_student("x", ("t1", "t2")),
        f.make_student("y", ("t3", "t1")),
    ]
    assignments = [_assign("x", "t2", 2), _assign("y", "t1", 2)]
    assert justified_envy(students, assignments) == (1, 1)
    assert equal_claims(students, assignments) == (0, 0)

    topics = [f.make_topic(t, capacity=1) for t in ("t1", "t2", "t3")]
    m = compute_analysis(
        students, topics, [f.make_coach("c1", capacity=2)], [f.make_department()], assignments
    )
    assert (m.fairness.envy_students, m.fairness.envy_pairs) == (1, 1)
    assert (m.fairness.equal_claim_students, m.fairness.equal_claim_pairs) == (0, 0)


def test_equal_claims_skip_forced_holders_and_banned_topics(factories: SimpleNamespace) -> None:
    f = factories
    students = [f.make_student("s1", ("t1",)), f.make_student("s2", ("t1",))]
    free = [_assign("s2", "t1", 1)]
    assert equal_claims(students, free) == (1, 1)

    forced = [_assign("s2", "t1", 1, forced=True)]
    assert justified_envy(students, forced) == (0, 0)
    assert equal_claims(students, forced) == (0, 0)

    banned = [f.make_student("s1", ("t1",), banned_topics=("t1",)), students[1]]
    assert equal_claims(banned, free) == (0, 0)


def test_per_coach_ranks_and_demand_aggregates(factories: SimpleNamespace) -> None:
    f = factories
    students = [
        f.make_student("s1", ("t1", "t2")),
        f.make_student("s2", ("t1", "t3")),
        f.make_student("s3", ("t2", "t1")),
    ]
    topics = [
        f.make_topic("t1", "c1", "d1", capacity=1),
        f.make_topic("t2", "c1", "d1", capacity=2),
        f.make_topic("t3", "c2", "d2", capacity=2),
    ]
    coaches = [f.make_coach("c1", capacity=2), f.make_coach("c2", capacity=UNCONSTRAINED_CAPACITY)]
    departments = [f.make_department("d1"), f.make_department("d2")]
    m = compute_analysis(
        students,
        topics,
        coaches,
        departments,
        [_assign("s1", "t1", 1), _assign("s2", "t3", 2), _assign("s3", "t2", 1)],
    )
    assert m.per_coach_ranks == {
        "c1": {"1": 2, "2": 0, "3": 0, "4": 0, "5": 0, "unranked": 0},
        "c2": {"1": 0, "2": 1, "3": 0, "4": 0, "5": 0, "unranked": 0},
    }
    assert m.coach_demand["c1"] == {
        "first_choice": 3,
        "top3_requests": 5,
        "requests": 5,
        "first_choice_assigned": 2,
        "unmet_first_choice": 1,
        "assigned": 2,
        "n_topics": 2,
        "capacity": 2,
    }
    assert m.coach_demand["c2"]["capacity"] is None
    assert m.department_demand["d1"]["capacity"] == 3
    assert m.department_demand["d2"] == {
        "first_choice": 0,
        "top3_requests": 1,
        "requests": 1,
        "first_choice_assigned": 0,
        "unmet_first_choice": 0,
        "assigned": 1,
        "n_topics": 1,
        "capacity": 2,
    }
    assert [
        (b.kind, b.entity_id, b.assigned, b.capacity, b.unmet_first_choice) for b in m.bottlenecks
    ] == [("coach", "c1", 2, 2, 1), ("topic", "t1", 1, 1, 1)]


def test_no_bottlenecks_when_capacity_is_free(small_world: dict[str, list]) -> None:
    m = compute_analysis(
        small_world["students"],
        small_world["topics"],
        small_world["coaches"],
        small_world["departments"],
        [_assign("s1", "t1", 1), _assign("s2", "t2", 1), _assign("s3", "t3", 1, forced=True)],
    )
    assert m.bottlenecks == ()
    assert m.fairness.envy_students == 0
    assert (m.fairness.equal_claim_students, m.fairness.equal_claim_pairs) == (0, 0)
    assert m.fairness.worst_rank == 1
    assert m.fairness.n_bottom == 0
