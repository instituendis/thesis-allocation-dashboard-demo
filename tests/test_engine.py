from __future__ import annotations

from types import SimpleNamespace

from thesis_allocation.engine.config import (
    AllocationConfig,
    CapacityConfig,
    CostConfig,
)
from thesis_allocation.engine.costs import compute_costs
from thesis_allocation.engine.entities import UNCONSTRAINED_CAPACITY
from thesis_allocation.engine.labels import capacity_display
from thesis_allocation.engine.validate import validate_inputs


def test_compute_costs_rank_unranked_banned_override(factories: SimpleNamespace) -> None:
    topics = {tid: factories.make_topic(tid) for tid in ("t1", "t2", "t3", "t4", "t5")}
    student = factories.make_student(
        "s1",
        preferences=("t1", "t2", "t3"),
        banned_topics=("t4",),
        cost_overrides={"t2": 55},
    )
    costs = compute_costs(student, topics, CostConfig())
    assert costs == {"t1": 0, "t2": 55, "t3": 100, "t5": 5000}


def test_compute_costs_forced_topic_does_not_change_cost(factories: SimpleNamespace) -> None:
    topics = {tid: factories.make_topic(tid) for tid in ("t1", "t2")}
    student = factories.make_student("s1", preferences=(), forced_topic="t1")
    assert compute_costs(student, topics, CostConfig()) == {"t1": 5000, "t2": 5000}


def test_compute_costs_unknown_topics_skipped(factories: SimpleNamespace) -> None:
    topics = {tid: factories.make_topic(tid) for tid in ("t1", "t2")}
    student = factories.make_student(
        "s1",
        preferences=("t1", "ghost"),
        cost_overrides={"phantom": 7},
    )
    costs = compute_costs(student, topics, CostConfig())
    assert costs == {"t1": 0, "t2": 5000}


def test_capacity_display_sentinel_none_and_int() -> None:
    assert capacity_display(UNCONSTRAINED_CAPACITY) == "∞"
    assert capacity_display(None) == "—"
    assert capacity_display(3) == "3"
    assert capacity_display(0) == "0"


def test_validate_clean_small_world(small_world: dict[str, list]) -> None:
    report = validate_inputs(
        small_world["students"],
        small_world["topics"],
        small_world["coaches"],
        small_world["departments"],
        AllocationConfig.default(),
    )
    assert report.errors == []
    assert len(report.warnings) == 3
    assert all("preference" in w for w in report.warnings)
    assert any("s3" in w for w in report.warnings)


def test_validate_unknown_topic_ids_name_student_and_code(factories: SimpleNamespace) -> None:
    students = [
        factories.make_student(
            "s1",
            preferences=("t99",),
            forced_topic="t98",
            banned_topics=("t97",),
            cost_overrides={"t96": 3},
        )
    ]
    report = validate_inputs(students, [], [], [], AllocationConfig.default())
    unknown = [e for e in report.errors if "unknown topic" in e]
    assert len(unknown) == 4
    for code in ("t99", "t98", "t97", "t96"):
        assert any(code in e and "s1" in e for e in unknown)


def test_validate_duplicates_and_capacities(factories: SimpleNamespace) -> None:
    students = [factories.make_student("s1"), factories.make_student("s1")]
    topics = [factories.make_topic("t1"), factories.make_topic("t1", capacity=0)]
    coaches = [factories.make_coach("c1"), factories.make_coach("c1", capacity=0)]
    departments = [factories.make_department("d1"), factories.make_department("d1")]
    report = validate_inputs(students, topics, coaches, departments, AllocationConfig.default())
    errors = "\n".join(report.errors)
    assert "Duplicate student_id 's1'" in errors
    assert "Duplicate topic_id 't1'" in errors
    assert "Duplicate coach_id 'c1'" in errors
    assert "Duplicate department_id 'd1'" in errors
    assert "Topic 't1': capacity must be positive" in errors
    assert "Coach 'c1': capacity must be positive" in errors


def test_validate_capacity_and_dept_bounds(factories: SimpleNamespace) -> None:
    students = [factories.make_student(f"s{i}", preferences=("t1",)) for i in (1, 2)]
    topics = [factories.make_topic("t1", department_id="d1", capacity=1)]
    coaches = [factories.make_coach("c1", capacity=5)]
    departments = [
        factories.make_department("d1", desired_min=3, desired_max=2),
    ]
    report = validate_inputs(students, topics, coaches, departments, AllocationConfig.default())
    errors = "\n".join(report.errors)
    warnings = "\n".join(report.warnings)
    assert "desired_min (3) exceeds the total capacity of its topics (1)" in errors
    assert "desired_max (2) is below desired_min (3)" in errors
    assert "2 students exceed the total topic capacity (1 places)" in warnings


def test_validate_no_admissible_topics_warning(factories: SimpleNamespace) -> None:
    students = [factories.make_student("s1", preferences=("t1", "t2"), banned_topics=("t1", "t2"))]
    report = validate_inputs(students, [], [], [], AllocationConfig.default())
    assert any("no admissible topics" in w for w in report.warnings)


def test_validate_max_rank_without_admissible_ranked_topic_errors(
    factories: SimpleNamespace,
) -> None:
    students = [
        factories.make_student("s1", preferences=("t1", "t2"), max_rank=1, banned_topics=("t1",))
    ]
    topics = [factories.make_topic("t1"), factories.make_topic("t2")]
    report = validate_inputs(students, topics, [], [], AllocationConfig.default())
    errors = [e for e in report.errors if "max_rank" in e]
    assert len(errors) == 1
    assert "s1" in errors[0]
    assert "no admissible ranked topic" in errors[0]


def test_validate_max_rank_respects_tier_rank_mode(factories: SimpleNamespace) -> None:
    students = [
        factories.make_student(
            "s1",
            preferences=("t1", "t2", "t3"),
            pref_tiers=(1, 1, 2),
            banned_topics=("t1", "t2"),
            max_rank=2,
        )
    ]
    topics = [factories.make_topic(tid) for tid in ("t1", "t2", "t3")]

    report = validate_inputs(students, topics, [], [], AllocationConfig.default())
    assert any("max_rank" in e for e in report.errors)

    dense = validate_inputs(
        students, topics, [], [], AllocationConfig(costs=CostConfig(tier_rank_mode="dense"))
    )
    assert not any("max_rank" in e for e in dense.errors)


def test_validate_max_rank_above_preferences_warns(factories: SimpleNamespace) -> None:
    students = [factories.make_student("s1", preferences=("t1",), max_rank=4)]
    report = validate_inputs(
        students, [factories.make_topic("t1")], [], [], AllocationConfig.default()
    )
    warnings = [w for w in report.warnings if "max_rank" in w]
    assert len(warnings) == 1
    assert "never binds" in warnings[0]
    assert not any("max_rank" in e for e in report.errors)


def test_validate_max_rank_within_preferences_is_clean(factories: SimpleNamespace) -> None:
    students = [factories.make_student("s1", preferences=("t1", "t2"), max_rank=2)]
    topics = [factories.make_topic("t1"), factories.make_topic("t2")]
    report = validate_inputs(students, topics, [], [], AllocationConfig.default())
    assert report.errors == []
    assert not any("max_rank" in w for w in report.warnings)


def test_validate_pref_tiers_length_mismatch_warns(factories: SimpleNamespace) -> None:
    students = [
        factories.make_student("s1", preferences=("t1", "t2", "t3"), pref_tiers=(1, 1)),
        factories.make_student("s2", preferences=("t1", "t2", "t3"), pref_tiers=(1, 1, 2)),
        factories.make_student("s3", preferences=("t1", "t2", "t3"), pref_tiers=()),
    ]
    report = validate_inputs(students, [], [], [], AllocationConfig.default())
    tier_warnings = [w for w in report.warnings if "pref_tiers" in w]
    assert len(tier_warnings) == 1
    assert "s1" in tier_warnings[0]
    assert "ignored" in tier_warnings[0]


def test_validate_surfaces_config_errors(factories: SimpleNamespace) -> None:
    cfg = AllocationConfig(
        costs=CostConfig(unranked_cost=-5),
        capacity=CapacityConfig(dept_min_mode="bogus"),
    )
    report = validate_inputs([], [], [], [], cfg)
    assert len(report.errors) == 2
    assert all(e.startswith("Config: ") for e in report.errors)
