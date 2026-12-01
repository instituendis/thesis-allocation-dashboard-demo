from __future__ import annotations

import math
import statistics
from types import SimpleNamespace

import pytest
from analysis_test_helpers import assign

from thesis_allocation.engine.analysis import compute_analysis
from thesis_allocation.engine.entities import UNCONSTRAINED_CAPACITY
from thesis_allocation.engine.metrics import _gini, gini


def test_public_gini_delegates_to_private() -> None:
    assert gini([]) == 0.0
    assert gini([4.0]) == 0.0
    assert gini([0.0, 0.0]) == 0.0
    assert gini((1, 2, 3)) == pytest.approx(2 / 9)
    assert gini((1, 2, 3)) == pytest.approx(_gini([1.0, 2.0, 3.0]))


def test_small_world_full_allocation_exact_numbers(small_world: dict[str, list]) -> None:
    m = compute_analysis(
        small_world["students"],
        small_world["topics"],
        small_world["coaches"],
        small_world["departments"],
        [
            assign("s1", "t1", 1, 1),
            assign("s2", "t2", 1, 2),
            assign("s3", "t3", 1, 3, forced=True),
        ],
    )

    s = m.satisfaction
    assert s.n_assigned == 3
    assert s.n_unassigned == 0
    assert s.forced == 1
    assert s.rank_counts == {"1": 3, "2": 0, "3": 0, "4": 0, "5": 0, "unranked": 0}
    assert s.top1_pct == pytest.approx(100.0)
    assert s.top2_pct == pytest.approx(100.0)
    assert s.top3_pct == pytest.approx(100.0)
    assert s.ranked_pct == pytest.approx(100.0)
    assert s.unranked_pct == pytest.approx(0.0)
    assert s.mean_rank == pytest.approx(1.0)
    assert s.median_rank == pytest.approx(1.0)

    assert m.cost.mean == pytest.approx(2.0)
    assert m.cost.median == pytest.approx(2.0)
    assert m.cost.std == pytest.approx(statistics.stdev([1, 2, 3]))
    assert m.cost.cv == pytest.approx(0.5)
    assert m.cost.minimum == 1
    assert m.cost.maximum == 3
    assert m.cost.gini == pytest.approx(2 / 9)

    f = m.fairness
    assert f.gini_cost == pytest.approx(2 / 9)
    assert f.gini_topic_load == pytest.approx(0.0)
    assert f.balance_topic == pytest.approx(1.0)
    assert f.gini_coach_load == pytest.approx(1 / 6)
    assert f.gini_dept_load == pytest.approx(1 / 6)
    assert f.balance_coach == pytest.approx(1.0 - math.sqrt(2) / 3)
    assert f.balance_dept == pytest.approx(1.0 - math.sqrt(2) / 3)
    assert f.preference_fairness == pytest.approx(1.0)
    expected_overall = (
        0.15 * (1.0 - 2 / 9)
        + 0.30 * 1.0
        + 0.20 * 1.0
        + 0.15 * (1.0 - math.sqrt(2) / 3)
        + 0.20 * (1.0 - math.sqrt(2) / 3)
    )
    assert f.overall_score == pytest.approx(expected_overall)
    assert 0.0 <= f.overall_score <= 1.0

    assert m.per_topic["t1"].assigned == 1
    assert m.per_topic["t1"].capacity == 1
    assert m.per_topic["t1"].utilization_pct == pytest.approx(100.0)
    assert m.per_topic["t1"].overflow == 0
    assert m.per_topic["t1"].shortfall == 0
    assert m.per_coach["c1"].assigned == 2
    assert m.per_coach["c1"].utilization_pct == pytest.approx(100.0)
    assert m.per_coach["c2"].utilization_pct == pytest.approx(50.0)
    assert m.per_department["d1"].assigned == 2
    assert m.per_department["d1"].capacity == 3
    assert m.per_department["d1"].utilization_pct == pytest.approx(200 / 3)
    assert m.per_department["d1"].overflow == 0
    assert m.per_department["d1"].shortfall == 0
    assert m.per_department["d2"].shortfall == 0

    assert m.per_department_ranks == {
        "d1": {"1": 2, "2": 0, "3": 0, "4": 0, "5": 0, "unranked": 0},
        "d2": {"1": 1, "2": 0, "3": 0, "4": 0, "5": 0, "unranked": 0},
    }

    assert m.topic_demand["t1"] == {
        "first_choice": 1,
        "top3_requests": 3,
        "requests": 3,
        "assigned": 1,
        "capacity": 1,
        "first_choice_assigned": 1,
        "unmet_first_choice": 0,
    }
    assert m.topic_demand["t3"]["assigned"] == 1

    assert list(m.per_topic) == ["t1", "t2", "t3"]
    assert list(m.per_coach) == ["c1", "c2"]
    assert list(m.per_department) == ["d1", "d2"]
    assert list(m.per_department_ranks) == ["d1", "d2"]
    assert list(m.topic_demand) == ["t1", "t2", "t3"]


def test_mixed_ranks_forced_and_unranked(factories: SimpleNamespace) -> None:
    f = factories
    students = [
        f.make_student("s1", ("t1", "t2", "t3")),
        f.make_student("s2", ("t1", "t2")),
        f.make_student("s3", ("t1", "t2", "t3"), forced_topic="t3"),
        f.make_student("s4", ("t1",)),
    ]
    topics = [
        f.make_topic("t1", "c1", "d1", capacity=2),
        f.make_topic("t2", "c1", "d1"),
        f.make_topic("t3", "c1", "d1"),
    ]
    coaches = [f.make_coach("c1", capacity=5)]
    departments = [f.make_department("d1", desired_min=0, desired_max=5)]
    assignments = [
        assign("s1", "t1", 1, 0),
        assign("s2", "t2", None, 5),
        assign("s3", "t3", 3, 2, forced=True),
    ]

    m = compute_analysis(students, topics, coaches, departments, assignments)

    s = m.satisfaction
    assert s.n_assigned == 3
    assert s.n_unassigned == 1
    assert s.forced == 1
    assert s.rank_counts == {"1": 1, "2": 0, "3": 1, "4": 0, "5": 0, "unranked": 1}
    assert s.top1_pct == pytest.approx(100 / 3)
    assert s.top2_pct == pytest.approx(100 / 3)
    assert s.top3_pct == pytest.approx(200 / 3)
    assert s.ranked_pct == pytest.approx(200 / 3)
    assert s.unranked_pct == pytest.approx(100 / 3)
    assert s.mean_rank == pytest.approx(2.0)
    assert s.median_rank == pytest.approx(2.0)

    assert m.cost.mean == pytest.approx(7 / 3)
    assert m.cost.median == pytest.approx(2.0)
    assert m.cost.std == pytest.approx(statistics.stdev([0, 5, 2]))
    assert m.cost.cv == pytest.approx(statistics.stdev([0, 5, 2]) / (7 / 3))
    assert m.cost.minimum == 0
    assert m.cost.maximum == 5
    assert m.cost.gini == pytest.approx(10 / 21)

    fstat = m.fairness
    assert fstat.gini_cost == pytest.approx(10 / 21)
    assert fstat.gini_topic_load == pytest.approx(0.0)
    assert fstat.gini_coach_load == pytest.approx(0.0)
    assert fstat.gini_dept_load == pytest.approx(0.0)
    assert fstat.balance_topic == pytest.approx(1.0)
    assert fstat.balance_coach == pytest.approx(1.0)
    assert fstat.balance_dept == pytest.approx(1.0)
    assert fstat.preference_fairness == pytest.approx(2 / 3)
    expected_overall = 0.15 * (1.0 - 10 / 21) + 0.30 * (2 / 3) + 0.20 + 0.15 + 0.20
    assert fstat.overall_score == pytest.approx(expected_overall)
    assert 0.0 <= fstat.overall_score <= 1.0

    assert m.per_department_ranks == {
        "d1": {"1": 1, "2": 0, "3": 1, "4": 0, "5": 0, "unranked": 1},
    }


def test_empty_assignments_none_safe(small_world: dict[str, list]) -> None:
    m = compute_analysis(
        small_world["students"],
        small_world["topics"],
        small_world["coaches"],
        small_world["departments"],
        [],
    )

    s = m.satisfaction
    assert s.n_assigned == 0
    assert s.n_unassigned == 3
    assert s.forced == 0
    assert s.rank_counts == {"1": 0, "2": 0, "3": 0, "4": 0, "5": 0, "unranked": 0}
    assert s.top1_pct == 0.0
    assert s.top2_pct == 0.0
    assert s.top3_pct == 0.0
    assert s.ranked_pct == 0.0
    assert s.unranked_pct == 0.0
    assert s.mean_rank is None
    assert s.median_rank is None

    assert m.cost.mean == 0.0
    assert m.cost.median == 0.0
    assert m.cost.std == 0.0
    assert m.cost.cv == 0.0
    assert m.cost.minimum == 0
    assert m.cost.maximum == 0
    assert m.cost.gini == 0.0

    f = m.fairness
    assert f.gini_cost == 0.0
    assert f.gini_topic_load == 0.0
    assert f.gini_coach_load == 0.0
    assert f.gini_dept_load == 0.0
    assert f.balance_topic == 1.0
    assert f.balance_coach == 1.0
    assert f.balance_dept == 1.0
    assert f.preference_fairness == 0.0
    assert f.overall_score == pytest.approx(0.70)

    assert m.per_topic["t1"].assigned == 0
    assert m.per_topic["t1"].utilization_pct == 0.0
    assert m.per_topic["t1"].overflow == 0
    assert m.per_department["d1"].assigned == 0
    assert m.per_department["d1"].shortfall == 1
    assert m.per_department["d2"].shortfall == 0

    assert m.per_department_ranks["d1"] == {
        "1": 0,
        "2": 0,
        "3": 0,
        "4": 0,
        "5": 0,
        "unranked": 0,
    }

    assert m.topic_demand["t1"]["requests"] == 3
    assert m.topic_demand["t1"]["assigned"] == 0
    assert m.topic_demand["t2"]["first_choice"] == 1


def test_single_student_balance_is_one(factories: SimpleNamespace) -> None:
    f = factories
    m = compute_analysis(
        [f.make_student("s1", ("t1",))],
        [f.make_topic("t1")],
        [f.make_coach("c1")],
        [f.make_department("d1", desired_min=0, desired_max=1)],
        [assign("s1", "t1", 1, 0)],
    )

    assert m.fairness.gini_topic_load == 0.0
    assert m.fairness.balance_topic == 1.0
    assert m.fairness.balance_coach == 1.0
    assert m.fairness.balance_dept == 1.0
    assert m.fairness.preference_fairness == 1.0
    assert m.fairness.overall_score == pytest.approx(1.0)
    assert 0.0 <= m.fairness.overall_score <= 1.0


def test_zero_capacity_and_unconstrained_guards(factories: SimpleNamespace) -> None:
    f = factories
    students = [f.make_student("s1", ("t1",)), f.make_student("s2", ("t2",))]
    topics = [
        f.make_topic("t1", "c1", "d1", capacity=0),
        f.make_topic("t2", "c2", "d2"),
    ]
    coaches = [
        f.make_coach("c1", capacity=UNCONSTRAINED_CAPACITY),
        f.make_coach("c2", capacity=1),
    ]
    departments = [
        f.make_department("d1", desired_min=0, desired_max=None),
        f.make_department("d2", desired_min=2, desired_max=2),
    ]
    m = compute_analysis(
        students,
        topics,
        coaches,
        departments,
        [assign("s1", "t1", 1, 0), assign("s2", "t2", 1, 0)],
    )

    assert m.per_topic["t1"].assigned == 1
    assert m.per_topic["t1"].capacity == 0
    assert m.per_topic["t1"].utilization_pct is None
    assert m.per_topic["t1"].overflow == 1
    assert m.per_topic["t1"].shortfall == 0
    assert m.per_topic["t2"].utilization_pct == pytest.approx(100.0)

    assert m.per_coach["c1"].assigned == 1
    assert m.per_coach["c1"].capacity is None
    assert m.per_coach["c1"].utilization_pct is None
    assert m.per_coach["c1"].overflow == 0
    assert m.per_coach["c2"].utilization_pct == pytest.approx(100.0)

    assert m.per_department["d1"].assigned == 1
    assert m.per_department["d1"].capacity is None
    assert m.per_department["d1"].utilization_pct is None
    assert m.per_department["d1"].overflow == 0
    assert m.per_department["d1"].shortfall == 0
    assert m.per_department["d2"].shortfall == 1
    assert m.per_department["d2"].overflow == 0


def test_overall_score_matches_weighted_formula_exactly(small_world: dict[str, list]) -> None:
    assignments = [
        assign("s1", "t2", 2, 1),
        assign("s2", "t1", 2, 1),
        assign("s3", "t3", 1, 0, forced=True),
    ]
    for rows in (assignments, []):
        m = compute_analysis(
            small_world["students"],
            small_world["topics"],
            small_world["coaches"],
            small_world["departments"],
            rows,
        )
        f = m.fairness
        assert f.overall_score == pytest.approx(
            0.15 * (1.0 - f.gini_cost)
            + 0.30 * f.preference_fairness
            + 0.20 * f.balance_topic
            + 0.15 * f.balance_coach
            + 0.20 * f.balance_dept
        )
        assert 0.0 <= f.overall_score <= 1.0
