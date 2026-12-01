from __future__ import annotations

import statistics
from types import SimpleNamespace

import pytest

from thesis_allocation.engine.config import CostConfig
from thesis_allocation.engine.entities import Assignment, Student, Topic
from thesis_allocation.engine.metrics import compute_metrics
from thesis_allocation.engine.prefs import RANK_BUCKETS


def _world(factories: SimpleNamespace) -> tuple[list[Student], list[Topic], list, list]:
    students = [
        factories.make_student("s1", ("t1", "t2", "t3")),
        factories.make_student("s2", ("t2", "t1")),
        factories.make_student("s3", ("t3",)),
    ]
    topics = [
        factories.make_topic("t1", coach_ids=("c1",), department_id="d1"),
        factories.make_topic("t2", coach_ids=("c1",), department_id="d1"),
        factories.make_topic("t3", coach_ids=("c2",), department_id="d2"),
    ]
    coaches = [factories.make_coach("c1", capacity=2), factories.make_coach("c2", capacity=2)]
    departments = [
        factories.make_department("d1", desired_min=1, desired_max=3),
        factories.make_department("d2", desired_min=0),
    ]
    return students, topics, coaches, departments


def test_known_small_case_exact_numbers(factories: SimpleNamespace) -> None:
    students, topics, coaches, departments = _world(factories)
    assignments = [
        Assignment(student_id="s1", topic_id="t2", preference_rank=2, effective_cost=1),
        Assignment(student_id="s2", topic_id="t1", preference_rank=2, effective_cost=1),
        Assignment(student_id="s3", topic_id="t3", preference_rank=1, effective_cost=0),
    ]
    metrics = compute_metrics(students, topics, coaches, departments, assignments)

    assert metrics.n_students == 3
    assert metrics.n_assigned == 3
    assert metrics.n_unassigned == 0
    assert metrics.rank_distribution == {
        "1": 1,
        "2": 2,
        "3": 0,
        "4": 0,
        "5": 0,
        "unranked": 0,
    }
    assert metrics.mean_rank == pytest.approx(5 / 3)
    assert metrics.top1_pct == pytest.approx(100 / 3)
    assert metrics.top3_pct == pytest.approx(100.0)
    assert metrics.cost_mean == pytest.approx(2 / 3)
    assert metrics.cost_std == pytest.approx(statistics.stdev([1, 1, 0]))
    assert metrics.gini_effective_cost == pytest.approx(1 / 3)
    assert metrics.gini_note == ""
    assert metrics.students_off_preferences == []
    assert metrics.per_topic["t1"] == {
        "assigned": 1,
        "capacity": 1,
        "min_capacity": 0,
        "target": None,
        "shortfall": 0,
        "overfilled": False,
    }
    assert metrics.per_coach["c1"]["assigned"] == 2
    assert metrics.per_department["d1"] == {
        "assigned": 2,
        "desired_min": 1,
        "desired_max": 3,
        "target": None,
        "ok_min": True,
        "ok_max": True,
    }
    assert metrics.per_department["d2"]["assigned"] == 1


def test_stale_rank_and_cost_are_recomputed(factories: SimpleNamespace) -> None:
    students, topics, coaches, departments = _world(factories)
    assignments = [
        Assignment(student_id="s1", topic_id="t2", preference_rank=5, effective_cost=999),
        Assignment(student_id="s2", topic_id="t3", preference_rank=1, effective_cost=7),
    ]
    metrics = compute_metrics(students, topics, coaches, departments, assignments)
    assert metrics.rank_distribution["2"] == 1
    assert metrics.rank_distribution["unranked"] == 1
    assert metrics.students_off_preferences == ["s2"]
    assert metrics.cost_mean == pytest.approx((1 + 5000) / 2)


def test_negative_cost_gini_shift_note(factories: SimpleNamespace) -> None:
    students = [
        factories.make_student("s1", ("t1",), cost_overrides={"t1": -10}),
        factories.make_student("s2", ("t2",)),
    ]
    topics = [
        factories.make_topic("t1", coach_ids=("c1",), department_id="d1"),
        factories.make_topic("t2", coach_ids=("c1",), department_id="d1"),
    ]
    coaches = [factories.make_coach("c1", capacity=2)]
    departments = [factories.make_department("d1")]
    assignments = [
        Assignment(student_id="s1", topic_id="t1", preference_rank=1, effective_cost=-10),
        Assignment(student_id="s2", topic_id="t2", preference_rank=1, effective_cost=0),
    ]
    metrics = compute_metrics(students, topics, coaches, departments, assignments)
    assert metrics.gini_effective_cost == pytest.approx(0.5)
    assert "shift" in metrics.gini_note
    assert "-10" in metrics.gini_note


def test_empty_assignments_none_safe(factories: SimpleNamespace) -> None:
    students, topics, coaches, departments = _world(factories)
    metrics = compute_metrics(students, topics, coaches, departments, [])
    assert metrics.n_students == 3
    assert metrics.n_assigned == 0
    assert metrics.n_unassigned == 3
    assert metrics.rank_distribution == {
        "1": 0,
        "2": 0,
        "3": 0,
        "4": 0,
        "5": 0,
        "unranked": 0,
    }
    assert metrics.mean_rank is None
    assert metrics.top1_pct is None
    assert metrics.top3_pct is None
    assert metrics.cost_mean == 0.0
    assert metrics.cost_std == 0.0
    assert metrics.gini_effective_cost == 0.0
    assert metrics.gini_note == ""
    assert metrics.students_off_preferences == []
    assert all(entry["assigned"] == 0 for entry in metrics.per_topic.values())
    assert all(entry["assigned"] == 0 for entry in metrics.per_coach.values())
    assert all(entry["assigned"] == 0 for entry in metrics.per_department.values())
    assert metrics.per_department["d1"]["ok_min"] is False


def test_overfilled_topic_flagged(factories: SimpleNamespace) -> None:
    students, topics, coaches, departments = _world(factories)
    assignments = [
        Assignment(student_id="s1", topic_id="t1", preference_rank=1, effective_cost=0),
        Assignment(student_id="s2", topic_id="t1", preference_rank=2, effective_cost=1),
    ]
    metrics = compute_metrics(students, topics, coaches, departments, assignments)
    assert metrics.per_topic["t1"]["overfilled"] is True
    assert metrics.per_topic["t1"]["assigned"] == 2
    assert metrics.per_coach["c1"]["assigned"] == 2


def test_cost_metrics_honour_run_cost_config(factories: SimpleNamespace) -> None:
    students, topics, coaches, departments = _world(factories)
    assignments = [
        Assignment(student_id="s1", topic_id="t3", preference_rank=3, effective_cost=7),
    ]
    run_costs = CostConfig(rank_costs=(0, 10, 20, 30, 40))
    metrics = compute_metrics(students, topics, coaches, departments, assignments, costs=run_costs)
    assert metrics.cost_mean == pytest.approx(20.0)

    default_metrics = compute_metrics(students, topics, coaches, departments, assignments)
    assert default_metrics.cost_mean == pytest.approx(100.0)


def test_tied_assignment_keeps_rank_bucket_and_counts_tied(factories: SimpleNamespace) -> None:
    f = factories
    students = [
        f.make_student("s1", ("t1", "t2", "t3"), pref_tiers=(1, 1, 2)),
        f.make_student("s2", ("t1", "t2")),
    ]
    topics = [
        f.make_topic("t1", "c1", "d1"),
        f.make_topic("t2", "c1", "d1"),
        f.make_topic("t3", "c1", "d1"),
    ]
    coaches = [f.make_coach("c1", capacity=3)]
    departments = [f.make_department("d1")]
    assignments = [
        Assignment(student_id="s1", topic_id="t2", preference_rank=1, effective_cost=0),
        Assignment(student_id="s2", topic_id="t1", preference_rank=1, effective_cost=0),
    ]
    metrics = compute_metrics(students, topics, coaches, departments, assignments)
    assert metrics.rank_distribution == {
        "1": 2,
        "2": 0,
        "3": 0,
        "4": 0,
        "5": 0,
        "unranked": 0,
    }
    assert metrics.n_tied_assignments == 1
    assert metrics.tied_counts == {"1": 1, "2": 0, "3": 0, "4": 0, "5": 0, "unranked": 0}


def test_strict_world_has_no_tied_assignments(factories: SimpleNamespace) -> None:
    students, topics, coaches, departments = _world(factories)
    assignments = [
        Assignment(student_id="s1", topic_id="t2", preference_rank=2, effective_cost=1),
        Assignment(student_id="s2", topic_id="t1", preference_rank=2, effective_cost=1),
        Assignment(student_id="s3", topic_id="t3", preference_rank=1, effective_cost=0),
    ]
    metrics = compute_metrics(students, topics, coaches, departments, assignments)
    assert metrics.n_tied_assignments == 0
    assert metrics.tied_counts == dict.fromkeys(RANK_BUCKETS, 0)


def test_unranked_assignment_never_counts_as_tied(factories: SimpleNamespace) -> None:
    f = factories
    students = [f.make_student("s1", ("t1", "t2"), pref_tiers=(1, 1))]
    topics = [
        f.make_topic("t1", "c1", "d1"),
        f.make_topic("t2", "c1", "d1"),
        f.make_topic("t3", "c1", "d1"),
    ]
    coaches = [f.make_coach("c1", capacity=1)]
    departments = [f.make_department("d1")]
    assignments = [
        Assignment(student_id="s1", topic_id="t3", preference_rank=None, effective_cost=5000),
    ]
    metrics = compute_metrics(students, topics, coaches, departments, assignments)
    assert metrics.rank_distribution["unranked"] == 1
    assert metrics.n_tied_assignments == 0
    assert metrics.tied_counts["unranked"] == 0
