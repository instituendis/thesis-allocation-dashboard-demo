from __future__ import annotations

import json
from dataclasses import replace
from types import SimpleNamespace

import pytest

from thesis_allocation.app.session import DashboardState, PageState
from thesis_allocation.app.snapshot import parse_snapshot, snapshot_state
from thesis_allocation.engine.analysis import (
    compute_analysis,
    compute_demand,
    equal_claims,
    justified_envy,
)
from thesis_allocation.engine.bounds import satisfaction_ceilings
from thesis_allocation.engine.config import (
    TIER_RANK_MODES,
    AllocationConfig,
    CostConfig,
    RankLimits,
)
from thesis_allocation.engine.costs import compute_costs
from thesis_allocation.engine.entities import Assignment, Coach, Department, Student, Topic
from thesis_allocation.engine.explain import explain_allocation
from thesis_allocation.engine.metrics import compute_metrics
from thesis_allocation.engine.prefs import (
    TIER_RANK_MODES as PREFS_TIER_RANK_MODES,
)
from thesis_allocation.engine.prefs import (
    preference_ranks,
    rank_cost,
    rank_of,
    ranked_topics,
    tie_slots,
)
from thesis_allocation.engine.solver import solve_allocation

_COSTS = (0, 1, 100, 1500, 2500)


def _student(tiers: tuple[int, ...] = ()) -> Student:
    return Student(
        student_id="s1",
        response_id="r1",
        first_name="A",
        last_name="B",
        email="",
        student_number="1",
        thesis_year="",
        wants_thesis_this_year=True,
        preferences=("a", "b", "c", "d", "e"),
        comment="",
        forced_topic=None,
        banned_topics=(),
        cost_overrides={},
        pref_tiers=tiers,
    )


def _topics(topic_ids: tuple[str, ...], capacity: int = 5) -> dict[str, Topic]:
    return {
        t: Topic(
            topic_id=t,
            survey_code=t.upper(),
            title=t,
            department_id="d",
            coach_ids=("c",),
            profile="",
            capacity=capacity,
        )
        for t in topic_ids
    }


def test_tier_rank_modes_constant() -> None:
    assert TIER_RANK_MODES == ("competition", "dense")
    assert PREFS_TIER_RANK_MODES is TIER_RANK_MODES


def test_competition_is_the_default_and_explicit() -> None:
    s = _student((1, 1, 2, 3, 4))
    assert preference_ranks(s) == preference_ranks(s, mode="competition") == (1, 1, 3, 4, 5)
    assert rank_of(s, "c") == 3 and rank_of(s, "c", mode="competition") == 3


def test_dense_compresses_post_tie_ranks() -> None:
    s = _student((1, 1, 2, 3, 4))
    assert preference_ranks(s, mode="dense") == (1, 1, 2, 3, 4)
    assert ranked_topics(s, mode="dense") == [(1, "a"), (1, "b"), (2, "c"), (3, "d"), (4, "e")]
    assert tie_slots(s, 1, mode="dense") == tie_slots(s, 1) == 2
    assert tie_slots(s, 2, mode="dense") == tie_slots(s, 3) == 1


def test_tie_free_students_identical_under_both_modes() -> None:
    strict = _student()
    assert preference_ranks(strict, mode="dense") == preference_ranks(strict) == (1, 2, 3, 4, 5)
    short = replace(_student((1, 1, 2, 3, 4)), preferences=("a", "b"))
    assert preference_ranks(short, mode="dense") == preference_ranks(short) == (1, 2)


def test_invalid_mode_raises() -> None:
    with pytest.raises(ValueError, match="competition"):
        preference_ranks(_student(), mode="ordinal")
    with pytest.raises(ValueError):
        rank_of(_student(), "a", mode="")


def test_rank_cost_dense_keeps_tied_group_slots() -> None:
    s = _student((1, 1, 2, 3, 4))
    assert rank_cost(s, 1, _COSTS, "worst", mode="dense") == rank_cost(s, 1, _COSTS, "worst") == 1
    assert rank_cost(s, 3, _COSTS, "best") == 100
    assert rank_cost(s, 2, _COSTS, "best", mode="dense") == 1


def test_default_mode_is_competition() -> None:
    assert CostConfig().tier_rank_mode == "competition"
    assert AllocationConfig.default().costs.tier_rank_mode == "competition"


def test_validate_rejects_bad_mode() -> None:
    errors = AllocationConfig(costs=CostConfig(tier_rank_mode="ordinal")).validate()
    assert errors == ["costs.tier_rank_mode must be 'competition' or 'dense'"]
    with pytest.raises(ValueError, match="tier_rank_mode"):
        AllocationConfig.from_dict({"costs": {"tier_rank_mode": "ordinal"}})


def test_round_trip_preserves_dense_and_legacy_defaults() -> None:
    dense = AllocationConfig(costs=CostConfig(tier_rank_mode="dense"))
    restored = AllocationConfig.from_dict(dense.to_dict())
    assert restored.costs.tier_rank_mode == "dense"
    wire = json.loads(json.dumps(dense.to_dict()))
    assert wire["costs"]["tier_rank_mode"] == "dense"
    legacy = {"costs": {"rank_costs": [0, 1, 100, 101, 102], "unranked_cost": 200}}
    assert AllocationConfig.from_dict(legacy).costs.tier_rank_mode == "competition"


def test_compute_costs_price_post_tie_topic_at_dense_rank() -> None:
    s = _student((1, 1, 2, 3, 4))
    topics = _topics(("a", "b", "c"))
    competition = compute_costs(s, topics, CostConfig(rank_costs=_COSTS))
    dense = compute_costs(s, topics, CostConfig(rank_costs=_COSTS, tier_rank_mode="dense"))
    assert (competition["a"], competition["b"], competition["c"]) == (0, 0, 100)
    assert (dense["a"], dense["b"], dense["c"]) == (0, 0, 1)


def _dense_world(factories: SimpleNamespace) -> tuple[list, list, list, list]:
    students = [
        factories.make_student("x", ("t1", "t2", "t3"), pref_tiers=(1, 1, 2)),
        factories.make_student("y", ("t1",)),
        factories.make_student("z", ("t2",)),
    ]
    topics = [factories.make_topic(tid, capacity=1) for tid in ("t1", "t2", "t3")]
    coaches = [factories.make_coach("c1", capacity=10)]
    departments = [factories.make_department("d1")]
    return students, topics, coaches, departments


def _row(runs, sid: str) -> Assignment:
    return next(a for a in runs.assignments if a.student_id == sid)


def test_solve_dense_makes_post_tie_placement_cheaper(factories: SimpleNamespace) -> None:
    comp = solve_allocation(*_dense_world(factories), AllocationConfig.default())
    dense = solve_allocation(
        *_dense_world(factories), AllocationConfig(costs=CostConfig(tier_rank_mode="dense"))
    )
    assert comp.status == dense.status == "optimal"
    placement = {a.student_id: a.topic_id for a in comp.assignments}
    assert placement == {"x": "t3", "y": "t1", "z": "t2"}
    assert {a.student_id: a.topic_id for a in dense.assignments} == placement
    assert (_row(comp, "x").preference_rank, _row(comp, "x").effective_cost) == (3, 100)
    assert (_row(dense, "x").preference_rank, _row(dense, "x").effective_cost) == (2, 1)
    assert comp.objective == 100.0 and dense.objective == 1.0
    strict = [(a.student_id, a.topic_id, a.effective_cost) for a in comp.assignments]
    assert [row for row in strict if row[0] != "x"] == [("y", "t1", 0), ("z", "t2", 0)]


def test_solve_rank_limits_follow_the_mode(factories: SimpleNamespace) -> None:
    students, topics, coaches, departments = _dense_world(factories)
    x = next(s for s in students if s.student_id == "x")
    x = replace(x, banned_topics=("t1", "t2"))
    students = [x, *[s for s in students if s.student_id != "x"]]
    topics.append(factories.make_topic("t9", capacity=5))
    comp = solve_allocation(
        students, topics, coaches, departments, AllocationConfig(rank_limits=RankLimits(max_rank=2))
    )
    dense = solve_allocation(
        students,
        topics,
        coaches,
        departments,
        AllocationConfig(
            costs=CostConfig(tier_rank_mode="dense"), rank_limits=RankLimits(max_rank=2)
        ),
    )
    assert comp.status == dense.status == "optimal"
    assert _row(comp, "x").topic_id == "t9" and _row(comp, "x").preference_rank is None
    assert _row(dense, "x").topic_id == "t3" and _row(dense, "x").preference_rank == 2
    assert _row(comp, "x").effective_cost == 5000 and _row(dense, "x").effective_cost == 1


def test_metrics_rank_distribution_follows_mode() -> None:
    tied = replace(_student((1, 1, 2, 3, 4)), student_id="s1")
    post_tie = replace(_student((1, 1, 2, 3, 4)), student_id="s2")
    students = [tied, post_tie]
    topics = list(_topics(("a", "b", "c")).values())
    coaches = [Coach(coach_id="c", name="C", capacity=5)]
    departments = [Department(department_id="d", desired_min=0, desired_max=None)]
    rows = [
        Assignment(student_id="s1", topic_id="a", preference_rank=1, effective_cost=0),
        Assignment(student_id="s2", topic_id="c", preference_rank=3, effective_cost=100),
    ]
    comp = compute_metrics(students, topics, coaches, departments, rows, costs=CostConfig())
    dense = compute_metrics(
        students, topics, coaches, departments, rows, costs=CostConfig(tier_rank_mode="dense")
    )
    assert comp.rank_distribution["3"] == 1 and dense.rank_distribution["3"] == 0
    assert dense.rank_distribution["2"] == 1 and comp.rank_distribution["2"] == 0
    assert comp.n_tied_assignments == dense.n_tied_assignments == 1
    assert dense.tied_counts["1"] == 1 and comp.tied_counts["1"] == 1


def test_demand_top3_follows_mode(factories: SimpleNamespace) -> None:
    student = factories.make_student("x", ("ta", "tb", "tc", "td"), pref_tiers=(1, 1, 1, 2))
    students = [student]
    topics = [factories.make_topic(tid) for tid in ("ta", "tb", "tc", "td")]
    coaches = [factories.make_coach("c1", capacity=10)]
    departments = [factories.make_department("d1")]
    comp = compute_demand(students, topics, coaches, departments)
    dense = compute_demand(
        students, topics, coaches, departments, costs=CostConfig(tier_rank_mode="dense")
    )
    assert comp.topic_demand["td"]["top3_requests"] == 0
    assert dense.topic_demand["td"]["top3_requests"] == 1
    assert comp.topic_demand["tc"]["first_choice"] == dense.topic_demand["tc"]["first_choice"]


def test_equal_claims_follow_the_recorded_scale(factories: SimpleNamespace) -> None:
    claimant = factories.make_student("a", ("t1", "t2", "tc"), pref_tiers=(1, 1, 2))
    holder = factories.make_student("b", ("t9", "tc", "t8"), pref_tiers=(1, 2, 2))
    students = [claimant, holder]
    assignments = [Assignment(student_id="b", topic_id="tc", preference_rank=2, effective_cost=1)]
    assert equal_claims(students, assignments, mode="competition") == (0, 0)
    assert equal_claims(students, assignments, mode="dense") == (1, 1)
    topics = [factories.make_topic(tid) for tid in ("t1", "t2", "tc", "t8", "t9")]
    coaches = [factories.make_coach("c1", capacity=10)]
    departments = [factories.make_department("d1")]
    dense_analysis = compute_analysis(
        students,
        topics,
        coaches,
        departments,
        assignments,
        costs=CostConfig(tier_rank_mode="dense"),
    )
    comp_analysis = compute_analysis(students, topics, coaches, departments, assignments)
    assert dense_analysis.fairness.equal_claim_pairs == 1
    assert comp_analysis.fairness.equal_claim_pairs == 0


def test_justified_envy_within_student_comparisons_mode_invariant(
    factories: SimpleNamespace,
) -> None:
    envier = factories.make_student("a", ("t1", "t2"))
    holder = factories.make_student("b", ("t2", "t1"))
    students = [envier, holder]
    assignments = [Assignment(student_id="b", topic_id="t1", preference_rank=2, effective_cost=1)]
    assert justified_envy(students, assignments, mode="competition") == (1, 1)
    assert justified_envy(students, assignments, mode="dense") == (1, 1)


def test_ceilings_follow_the_mode(factories: SimpleNamespace) -> None:
    students = [
        factories.make_student("x1", ("t1", "t2", "t3"), pref_tiers=(1, 1, 2)),
        factories.make_student("x2", ("t2", "t1", "t3"), pref_tiers=(1, 1, 2)),
        factories.make_student("x3", ("t1", "t2", "t3", "t4"), pref_tiers=(1, 1, 2, 3)),
    ]
    topics = [factories.make_topic(tid, capacity=1) for tid in ("t1", "t2", "t3")]
    coaches = [factories.make_coach("c1", capacity=10)]
    comp = satisfaction_ceilings(students, topics, coaches, [], thresholds=(2,))[0]
    dense = satisfaction_ceilings(students, topics, coaches, [], thresholds=(2,), mode="dense")[0]
    assert comp.achievable == 2 and dense.achievable == 3


def test_explain_rank_limit_blocker_follows_mode(factories: SimpleNamespace) -> None:
    student = factories.make_student("x", ("t1", "t2", "t3"), pref_tiers=(1, 1, 2))
    students = [student]
    topics = [factories.make_topic(tid) for tid in ("t1", "t2", "t3")]
    coaches = [factories.make_coach("c1", capacity=10)]
    departments = [factories.make_department("d1")]
    comp_cfg = AllocationConfig(rank_limits=RankLimits(max_rank=2))
    dense_cfg = AllocationConfig(
        costs=CostConfig(tier_rank_mode="dense"), rank_limits=RankLimits(max_rank=2)
    )
    comp = explain_allocation(students, topics, coaches, departments, [], comp_cfg)["x"]
    dense = explain_allocation(students, topics, coaches, departments, [], dense_cfg)["x"]
    assert {b.topic_id: b.reason for b in comp.blocked}["t3"] == "rank_limit"
    assert {b.topic_id: b.reason for b in dense.blocked}["t3"] == "trade_off"


def test_snapshot_carries_tier_rank_mode() -> None:
    state = DashboardState(config=AllocationConfig(costs=CostConfig(tier_rank_mode="dense")))
    restored, _pages, report = parse_snapshot(snapshot_state(state, PageState()))
    assert not report.errors
    assert restored.config.costs.tier_rank_mode == "dense"


def test_old_snapshot_restores_default_competition() -> None:
    state = DashboardState(config=AllocationConfig(costs=CostConfig(tier_rank_mode="dense")))
    payload = json.loads(snapshot_state(state, PageState()).decode("utf-8"))
    del payload["state"]["config"]["costs"]["tier_rank_mode"]
    data = json.dumps(payload).encode("utf-8")
    restored, _pages, report = parse_snapshot(data)
    assert not report.errors
    assert restored.config.costs.tier_rank_mode == "competition"
