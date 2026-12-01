from __future__ import annotations

import dataclasses
import json
import math
from io import BytesIO
from types import SimpleNamespace

import pytest

from thesis_allocation.engine.config import (
    AllocationConfig,
    CapacityConfig,
    CostConfig,
    RankLimits,
    SolverConfig,
)
from thesis_allocation.engine.costs import compute_costs
from thesis_allocation.engine.solver import (
    INFEASIBLE_REASON,
    NO_ADMISSIBLE_REASON,
    solve_allocation,
)

LEGACY_DICT = {
    "costs": {"rank_costs": [0, 1, 100, 101, 102], "unranked_cost": 200},
    "capacity": {"allow_topic_overflow": True, "allow_coach_overflow": True},
    "solver": {"time_limit_sec": 30},
    "unknown_section": {"whatever": 1},
}


def test_legacy_dict_loads_with_new_defaults() -> None:
    cfg = AllocationConfig.from_dict(LEGACY_DICT)
    assert cfg.costs.allow_unranked is True
    assert cfg.rank_limits == RankLimits()
    assert cfg.solver.epsilon_suboptimal is None


def test_legacy_json_loads_with_new_defaults() -> None:
    payload = json.dumps(LEGACY_DICT).encode("utf-8")
    cfg = AllocationConfig.load_json(BytesIO(payload))
    assert cfg.costs.allow_unranked is True
    assert cfg.rank_limits == RankLimits()
    assert cfg.solver.epsilon_suboptimal is None


def test_round_trip_preserves_new_fields() -> None:
    cfg = AllocationConfig(
        costs=CostConfig(allow_unranked=False),
        solver=SolverConfig(epsilon_suboptimal=0.3),
        rank_limits=RankLimits(min_rank=2, max_rank=5, excluded=(1,)),
    )
    restored = AllocationConfig.from_dict(cfg.to_dict())
    assert restored.costs.allow_unranked is False
    assert restored.solver.epsilon_suboptimal == 0.3
    assert restored.rank_limits == RankLimits(min_rank=2, max_rank=5, excluded=(1,))
    assert cfg.to_dict()["rank_limits"] == {"min_rank": 2, "max_rank": 5, "excluded": [1]}


def test_round_trip_preserves_strict_preference_tiebreak() -> None:
    cfg = AllocationConfig(costs=CostConfig(strict_preference_tiebreak=True))
    restored = AllocationConfig.from_dict(cfg.to_dict())
    assert restored.costs.strict_preference_tiebreak is True
    assert AllocationConfig.from_dict(LEGACY_DICT).costs.strict_preference_tiebreak is False


def test_rank_limits_is_frozen() -> None:
    limits = RankLimits()
    with pytest.raises(dataclasses.FrozenInstanceError):
        limits.min_rank = 2  # type: ignore[misc]


def test_admits_default_limits_cap_at_rank_5() -> None:
    limits = RankLimits()
    assert limits.admits(1)
    assert limits.admits(5)
    assert not limits.admits(6)


def test_admits_respects_min_and_max() -> None:
    assert not RankLimits(min_rank=2).admits(1)
    assert RankLimits(min_rank=2).admits(2)
    assert not RankLimits(max_rank=3).admits(4)
    assert RankLimits(min_rank=2, max_rank=4).admits(3)


def test_admits_respects_excluded() -> None:
    limits = RankLimits(excluded=(2,))
    assert not limits.admits(2)
    assert limits.admits(1)
    assert limits.admits(3)


def test_admits_open_bounds_admit_every_rank() -> None:
    limits = RankLimits(min_rank=None, max_rank=None)
    assert all(limits.admits(rank) for rank in range(1, 6))


def test_validate_catches_bad_epsilon() -> None:
    assert AllocationConfig(solver=SolverConfig(epsilon_suboptimal=0.5)).validate() == []
    for bad in (-0.1, 0.0, 0.7):
        errors = AllocationConfig(solver=SolverConfig(epsilon_suboptimal=bad)).validate()
        assert any("epsilon_suboptimal" in e for e in errors)


def test_validate_catches_bad_rank_limits() -> None:
    errors = AllocationConfig(rank_limits=RankLimits(min_rank=6)).validate()
    assert any("min_rank" in e for e in errors)

    errors = AllocationConfig(rank_limits=RankLimits(max_rank=0)).validate()
    assert any("max_rank" in e for e in errors)

    errors = AllocationConfig(rank_limits=RankLimits(min_rank=3, max_rank=2)).validate()
    assert any("min_rank" in e and "max_rank" in e for e in errors)

    errors = AllocationConfig(rank_limits=RankLimits(excluded=(0, 6))).validate()
    assert any("excluded" in e for e in errors)

    assert AllocationConfig(rank_limits=RankLimits(min_rank=2, max_rank=4)).validate() == []


def test_validate_catches_bad_tie_cost_and_min_mode() -> None:
    errors = AllocationConfig(costs=CostConfig(tie_cost="nope")).validate()
    assert any("tie_cost" in e for e in errors)

    errors = AllocationConfig(capacity=CapacityConfig(topic_min_mode="strict")).validate()
    assert any("topic_min_mode" in e for e in errors)


def test_from_dict_rejects_invalid_new_fields() -> None:
    with pytest.raises(ValueError, match="epsilon_suboptimal"):
        AllocationConfig.from_dict({"solver": {"epsilon_suboptimal": 0.7}})
    with pytest.raises(ValueError, match="rank_limits"):
        AllocationConfig.from_dict({"rank_limits": {"min_rank": 6}})
    with pytest.raises(ValueError, match="rank_limits"):
        AllocationConfig.from_dict({"rank_limits": {"min_rank": 3, "max_rank": 2}})
    with pytest.raises(ValueError, match="excluded"):
        AllocationConfig.from_dict({"rank_limits": {"excluded": [0, 6]}})


def test_compute_costs_allow_unranked_false_omits_unranked(factories: SimpleNamespace) -> None:
    topics = {t.topic_id: t for t in (factories.make_topic("t1"), factories.make_topic("t2"))}
    student = factories.make_student("s1", preferences=("t1",))
    assert compute_costs(student, topics, CostConfig()) == {"t1": 0, "t2": 5000}
    assert compute_costs(student, topics, CostConfig(allow_unranked=False)) == {"t1": 0}


def test_allow_unranked_false_leaves_unranked_student_unassigned(
    factories: SimpleNamespace,
) -> None:
    topics = [factories.make_topic("t1", capacity=1)]
    coaches = [factories.make_coach("c1", capacity=1)]
    student = factories.make_student("s1", preferences=())

    open_cfg = AllocationConfig.default()
    result_open = solve_allocation([student], topics, coaches, [], open_cfg)
    assert [a.topic_id for a in result_open.assignments] == ["t1"]

    cfg = AllocationConfig(costs=CostConfig(allow_unranked=False))
    result = solve_allocation([student], topics, coaches, [], cfg)
    assert result.status == "optimal"
    assert result.assignments == []
    assert result.unassigned == [("s1", NO_ADMISSIBLE_REASON)]
    assert len(result.unassigned) == 1


def test_min_rank_two_blocks_first_choice_only(factories: SimpleNamespace) -> None:
    topics = [factories.make_topic("t1", capacity=1)]
    coaches = [factories.make_coach("c1", capacity=1)]
    student = factories.make_student("s1", preferences=("t1",))
    cfg = AllocationConfig(rank_limits=RankLimits(min_rank=2))

    result = solve_allocation([student], topics, coaches, [], cfg)
    assert result.status == "optimal"
    assert result.unassigned == [("s1", NO_ADMISSIBLE_REASON)]


def test_min_rank_two_pushes_student_to_second_choice(factories: SimpleNamespace) -> None:
    topics = [
        factories.make_topic("t1", capacity=1),
        factories.make_topic("t2", capacity=1),
    ]
    coaches = [factories.make_coach("c1", capacity=2)]
    student = factories.make_student("s1", preferences=("t1", "t2"))
    cfg = AllocationConfig(rank_limits=RankLimits(min_rank=2))

    result = solve_allocation([student], topics, coaches, [], cfg)
    assert result.status == "optimal"
    assert len(result.assignments) == 1
    row = result.assignments[0]
    assert (row.topic_id, row.preference_rank, row.effective_cost) == ("t2", 2, 1)


def test_min_rank_forbids_unranked_fallback(factories: SimpleNamespace) -> None:
    topics = [factories.make_topic("t1")]
    student = factories.make_student("s1", preferences=())
    cfg = AllocationConfig(rank_limits=RankLimits(min_rank=2))

    result = solve_allocation([student], topics, [factories.make_coach("c1", capacity=1)], [], cfg)
    assert result.status == "optimal"
    assert result.unassigned == [("s1", NO_ADMISSIBLE_REASON)]


def test_excluded_first_rank_blocks_assignment(factories: SimpleNamespace) -> None:
    topics = [factories.make_topic("t1", capacity=1)]
    student = factories.make_student("s1", preferences=("t1",))
    cfg = AllocationConfig(rank_limits=RankLimits(excluded=(1,)))

    result = solve_allocation([student], topics, [factories.make_coach("c1", capacity=1)], [], cfg)
    assert result.status == "optimal"
    assert result.unassigned == [("s1", NO_ADMISSIBLE_REASON)]


def test_excluded_rank_pushes_student_to_third_choice(factories: SimpleNamespace) -> None:
    topics = [
        factories.make_topic("t1", capacity=1),
        factories.make_topic("t2", capacity=1),
        factories.make_topic("t3", capacity=1),
    ]
    coaches = [factories.make_coach("c1", capacity=3)]
    students = [
        factories.make_student("s1", preferences=("t1", "t2", "t3")),
        factories.make_student("s2", preferences=("t1", "t2", "t3")),
    ]
    cfg = AllocationConfig(rank_limits=RankLimits(excluded=(2,)))

    result = solve_allocation(students, topics, coaches, [], cfg)
    assert result.status == "optimal"
    by_rank = {a.preference_rank: a for a in result.assignments}
    assert set(by_rank) == {1, 3}
    assert by_rank[3].effective_cost == 100
    assert all(a.topic_id != "t2" for a in result.assignments)


def test_forced_topic_outside_rank_limits_is_infeasible(factories: SimpleNamespace) -> None:
    topics = [factories.make_topic("t1", capacity=2)]
    students = [
        factories.make_student("s1", preferences=("t1",), forced_topic="t1"),
        factories.make_student("s2", preferences=("t1",)),
    ]
    cfg = AllocationConfig(rank_limits=RankLimits(excluded=(1,)))

    result = solve_allocation(students, topics, [factories.make_coach("c1", capacity=2)], [], cfg)
    assert result.status == "infeasible"
    assert result.assignments == []
    assert ("s1", "forced topic 't1' is outside the rank limits") in result.unassigned
    assert ("s2", INFEASIBLE_REASON) in result.unassigned


def test_personal_max_rank_never_lands_beyond_cap(factories: SimpleNamespace) -> None:
    topics = [
        factories.make_topic("t1", capacity=1),
        factories.make_topic("t2", capacity=1),
        factories.make_topic("t3", capacity=1),
    ]
    coaches = [factories.make_coach("c1", capacity=3)]
    base = dict(preferences=("t1", "t2", "t3"), banned_topics=("t1", "t2"))

    uncapped = factories.make_student("s1", **base)
    without_cap = solve_allocation([uncapped], topics, coaches, [], AllocationConfig.default())
    assert [(a.topic_id, a.preference_rank) for a in without_cap.assignments] == [("t3", 3)]

    capped = factories.make_student("s1", **base, max_rank=2)
    result = solve_allocation([capped], topics, coaches, [], AllocationConfig.default())
    assert result.status == "optimal"
    assert result.assignments == []
    assert result.unassigned == [("s1", NO_ADMISSIBLE_REASON)]


def test_stricter_of_global_and_personal_cap_binds(factories: SimpleNamespace) -> None:
    topics = [factories.make_topic(tid, capacity=1) for tid in ("t1", "t2", "t3", "t4")]
    coaches = [factories.make_coach("c1", capacity=4)]
    for personal, global_max in ((3, 4), (4, 3)):
        student = factories.make_student(
            "s1",
            preferences=("t1", "t2", "t3", "t4"),
            banned_topics=("t1", "t2"),
            max_rank=personal,
        )
        cfg = AllocationConfig(rank_limits=RankLimits(max_rank=global_max))

        result = solve_allocation([student], topics, coaches, [], cfg)

        assert result.status == "optimal"
        assert [(a.topic_id, a.preference_rank) for a in result.assignments] == [("t3", 3)]


def test_forced_topic_beyond_personal_cap_is_infeasible(factories: SimpleNamespace) -> None:
    topics = [
        factories.make_topic("t1", capacity=1),
        factories.make_topic("t2", capacity=1),
    ]
    students = [
        factories.make_student("s1", preferences=("t1", "t2"), forced_topic="t2", max_rank=1),
        factories.make_student("s2", preferences=("t1",)),
    ]

    result = solve_allocation(
        students, topics, [factories.make_coach("c1", capacity=2)], [], AllocationConfig.default()
    )

    assert result.status == "infeasible"
    assert result.assignments == []
    assert ("s1", "forced topic 't2' is outside the rank limits") in result.unassigned
    assert ("s2", INFEASIBLE_REASON) in result.unassigned


def test_personal_max_rank_does_not_block_unranked_fallback(factories: SimpleNamespace) -> None:
    topics = [
        factories.make_topic("t1", capacity=1),
        factories.make_topic("t2", capacity=1),
    ]
    coaches = [factories.make_coach("c1", capacity=2)]
    student = factories.make_student("s1", preferences=("t1",), banned_topics=("t1",), max_rank=1)

    result = solve_allocation([student], topics, coaches, [], AllocationConfig.default())
    assert result.status == "optimal"
    assert [(a.topic_id, a.preference_rank) for a in result.assignments] == [("t2", None)]

    closed_cfg = AllocationConfig(costs=CostConfig(allow_unranked=False))
    result = solve_allocation([student], topics, coaches, [], closed_cfg)
    assert result.status == "optimal"
    assert result.assignments == []
    assert result.unassigned == [("s1", NO_ADMISSIBLE_REASON)]


def test_personal_max_rank_is_tier_aware(factories: SimpleNamespace) -> None:
    topics = [factories.make_topic(tid, capacity=1) for tid in ("t1", "t2", "t3")]
    coaches = [factories.make_coach("c1", capacity=3)]
    student = factories.make_student(
        "s1",
        preferences=("t1", "t2", "t3"),
        pref_tiers=(1, 1, 2),
        forced_topic="t3",
        max_rank=2,
    )

    competition = solve_allocation([student], topics, coaches, [], AllocationConfig.default())
    assert competition.status == "infeasible"
    assert ("s1", "forced topic 't3' is outside the rank limits") in competition.unassigned

    dense_cfg = AllocationConfig(costs=CostConfig(tier_rank_mode="dense"))
    dense = solve_allocation([student], topics, coaches, [], dense_cfg)
    assert dense.status == "optimal"
    assert [(a.topic_id, a.preference_rank) for a in dense.assignments] == [("t3", 2)]


def test_epsilon_phase2_keeps_cost_within_bound(factories: SimpleNamespace) -> None:
    topics = [
        factories.make_topic("t1", capacity=2),
        factories.make_topic("t2", capacity=1),
    ]
    coaches = [factories.make_coach("c1", capacity=3)]
    students = [
        factories.make_student("s1", preferences=("t1", "t2")),
        factories.make_student("s2", preferences=("t1", "t2")),
        factories.make_student("s3", preferences=("t2", "t1")),
    ]

    plain = solve_allocation(students, topics, coaches, [], AllocationConfig.default())
    assert plain.status == "optimal"
    assert plain.objective is not None
    assert plain.epsilon_phase2 is False

    cfg = AllocationConfig(solver=SolverConfig(epsilon_suboptimal=0.3))
    eps = solve_allocation(students, topics, coaches, [], cfg)
    assert eps.status == "optimal"
    assert eps.objective is not None
    assert eps.epsilon_phase2 is True
    assert eps.objective <= math.floor(plain.objective * (1 + 0.3))


def test_epsilon_phase2_with_zero_optimum(small_world: dict[str, list]) -> None:
    cfg = AllocationConfig(solver=SolverConfig(epsilon_suboptimal=0.3))
    result = solve_allocation(
        small_world["students"],
        small_world["topics"],
        small_world["coaches"],
        small_world["departments"],
        cfg,
    )
    assert result.status == "optimal"
    assert result.epsilon_phase2 is True
    assert result.objective == 0.0


@pytest.mark.parametrize("limit", [0, -1, 0.5, 0.015, 1.5, True, "60"])
def test_time_limit_must_be_a_whole_number_of_seconds(limit: object) -> None:
    cfg = AllocationConfig.default()
    cfg.solver.time_limit_sec = limit  # type: ignore[assignment]
    assert any("solver.time_limit_sec" in e for e in cfg.validate())


@pytest.mark.parametrize("limit", [1, 60, 3600])
def test_whole_second_time_limits_are_valid(limit: int) -> None:
    cfg = AllocationConfig.default()
    cfg.solver.time_limit_sec = limit
    assert not [e for e in cfg.validate() if "time_limit" in e]
