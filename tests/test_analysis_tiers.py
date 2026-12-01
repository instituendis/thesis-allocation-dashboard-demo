from __future__ import annotations

from types import SimpleNamespace

from analysis_test_helpers import assign

from thesis_allocation.engine.analysis import compute_analysis
from thesis_allocation.engine.prefs import RANK_BUCKETS


def test_tiered_first_choice_both_served_no_unmet(factories: SimpleNamespace) -> None:
    f = factories
    students = [
        f.make_student("sa", ("t20", "t02", "t30"), pref_tiers=(1, 1, 2)),
        f.make_student("sb", ("t02", "t20", "t30"), pref_tiers=(1, 1, 2)),
    ]
    topics = [
        f.make_topic("t20", "c1", "d1"),
        f.make_topic("t02", "c1", "d1"),
        f.make_topic("t30", "c1", "d1"),
    ]
    coaches = [f.make_coach("c1", capacity=2)]
    departments = [f.make_department("d1")]

    m = compute_analysis(
        students,
        topics,
        coaches,
        departments,
        [
            assign("sa", "t20", 1, 1),
            assign("sb", "t02", 1, 2),
        ],
    )

    assert m.topic_demand["t20"]["first_choice"] == 2
    assert m.topic_demand["t20"]["unmet_first_choice"] == 0
    assert m.topic_demand["t02"]["first_choice"] == 2
    assert m.topic_demand["t02"]["unmet_first_choice"] == 0
    assert m.bottlenecks == ()


def test_tiered_first_choice_one_seat_unmet_per_topic(factories: SimpleNamespace) -> None:
    f = factories
    students = [
        f.make_student("sa", ("t20", "t02", "t30"), pref_tiers=(1, 1, 2)),
        f.make_student("sb", ("t02", "t20", "t30"), pref_tiers=(1, 1, 2)),
    ]
    topics = [
        f.make_topic("t20", "c1", "d1"),
        f.make_topic("t02", "c1", "d1"),
        f.make_topic("t30", "c1", "d1"),
    ]
    coaches = [f.make_coach("c1", capacity=1)]
    departments = [f.make_department("d1")]

    m = compute_analysis(
        students,
        topics,
        coaches,
        departments,
        [
            assign("sa", "t20", 1, 1),
            assign("sb", "t30", 3, 2),
        ],
    )

    assert m.topic_demand["t20"]["unmet_first_choice"] == 1
    assert m.topic_demand["t02"]["unmet_first_choice"] == 1
    assert m.coach_demand["c1"]["unmet_first_choice"] == 1


def test_strict_order_unmet_preserved(factories: SimpleNamespace) -> None:
    f = factories
    students = [
        f.make_student("sa", ("t1", "t2", "t3")),
        f.make_student("sb", ("t1", "t2", "t3")),
    ]
    topics = [
        f.make_topic("t1", "c1", "d1"),
        f.make_topic("t2", "c1", "d1"),
        f.make_topic("t3", "c1", "d1"),
    ]
    coaches = [f.make_coach("c1", capacity=2)]
    departments = [f.make_department("d1")]

    m = compute_analysis(
        students,
        topics,
        coaches,
        departments,
        [
            assign("sa", "t2", 2, 1),
            assign("sb", "t2", 2, 2),
        ],
    )

    assert m.topic_demand["t1"]["first_choice"] == 2
    assert m.topic_demand["t1"]["unmet_first_choice"] == 2


def test_satisfaction_stats_carry_tied_breakdown(factories: SimpleNamespace) -> None:
    f = factories
    students = [
        f.make_student("sa", ("t1", "t2", "t3"), pref_tiers=(1, 1, 2)),
        f.make_student("sb", ("t1", "t2")),
        f.make_student("sc", ("t1",)),
    ]
    topics = [
        f.make_topic("t1", "c1", "d1"),
        f.make_topic("t2", "c1", "d1"),
        f.make_topic("t3", "c1", "d1"),
    ]
    coaches = [f.make_coach("c1", capacity=3)]
    departments = [f.make_department("d1")]
    assignments = [
        assign("sa", "t2", 1, 0),
        assign("sb", "t1", 1, 0),
        assign("sc", "t9", None, 5),
    ]

    m = compute_analysis(students, topics, coaches, departments, assignments)

    assert m.satisfaction.rank_counts == {"1": 2, "2": 0, "3": 0, "4": 0, "5": 0, "unranked": 1}
    assert m.satisfaction.n_tied_assignments == 1
    assert m.satisfaction.tied_counts == {"1": 1, "2": 0, "3": 0, "4": 0, "5": 0, "unranked": 0}

    strict = compute_analysis(students, topics, coaches, departments, [assign("sb", "t1", 1, 0)])
    assert strict.satisfaction.n_tied_assignments == 0
    assert strict.satisfaction.tied_counts == dict.fromkeys(RANK_BUCKETS, 0)
