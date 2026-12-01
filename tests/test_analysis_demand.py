from __future__ import annotations

from types import SimpleNamespace

from analysis_test_helpers import assign

from thesis_allocation.engine.analysis import compute_analysis, compute_demand


def test_topic_demand_includes_banned_and_ignores_unknown(factories: SimpleNamespace) -> None:
    f = factories
    students = [
        f.make_student("sx", ("t2", "t3", "tX"), banned_topics=("t2",)),
        f.make_student("sy", ("t2",)),
    ]
    topics = [
        f.make_topic("t3", "c1", "d1"),
        f.make_topic("t1", "c1", "d1"),
        f.make_topic("t2", "c1", "d1"),
    ]
    coaches = [f.make_coach("c1")]
    departments = [f.make_department("d1")]
    m = compute_analysis(
        students,
        topics,
        coaches,
        departments,
        [assign("sx", "t1", None, 5), assign("sy", "t2", 1, 0)],
    )

    assert list(m.topic_demand) == ["t1", "t2", "t3"]
    assert "tX" not in m.topic_demand
    assert m.topic_demand["t2"] == {
        "first_choice": 2,
        "top3_requests": 2,
        "requests": 2,
        "assigned": 1,
        "capacity": 1,
        "first_choice_assigned": 1,
        "unmet_first_choice": 1,
    }
    assert m.topic_demand["t1"] == {
        "first_choice": 0,
        "top3_requests": 0,
        "requests": 0,
        "assigned": 1,
        "capacity": 1,
        "first_choice_assigned": 0,
        "unmet_first_choice": 0,
    }
    assert m.topic_demand["t3"] == {
        "first_choice": 0,
        "top3_requests": 1,
        "requests": 1,
        "assigned": 0,
        "capacity": 1,
        "first_choice_assigned": 0,
        "unmet_first_choice": 0,
    }


def test_compute_demand_counts_preferences_without_a_run(
    factories: SimpleNamespace,
) -> None:
    f = factories
    students = [
        f.make_student("sx", ("t2", "t3", "tX"), banned_topics=("t2",)),
        f.make_student("sy", ("t2",)),
    ]
    topics = [
        f.make_topic("t3", "c1", "d1"),
        f.make_topic("t1", "c1", "d1"),
        f.make_topic("t2", "c1", "d1"),
    ]
    coaches = [f.make_coach("c1")]
    departments = [f.make_department("d1")]

    d = compute_demand(students, topics, coaches, departments)

    assert d.topic_demand["t2"] == {
        "first_choice": 2,
        "top3_requests": 2,
        "requests": 2,
        "assigned": 0,
        "capacity": 1,
        "first_choice_assigned": 0,
        "unmet_first_choice": 2,
    }
    assert "tX" not in d.topic_demand
    assert d.coach_demand["c1"]["requests"] == 3
    assert d.coach_demand["c1"]["first_choice"] == 2
    assert d.coach_demand["c1"]["capacity"] == 3
    assert d.coach_demand["c1"]["assigned"] == 0
    assert d.department_demand["d1"]["requests"] == 3
    assert d.department_demand["d1"]["capacity"] == 3


def test_compute_demand_tiered_unmet_equals_first_choice(factories: SimpleNamespace) -> None:
    f = factories
    students = [f.make_student("sa", ("t20", "t02", "t30"), pref_tiers=(1, 1, 2))]
    topics = [
        f.make_topic("t20", "c1", "d1"),
        f.make_topic("t02", "c1", "d1"),
        f.make_topic("t30", "c1", "d1"),
    ]
    coaches = [f.make_coach("c1")]
    departments = [f.make_department("d1")]

    d = compute_demand(students, topics, coaches, departments)

    assert d.topic_demand["t20"]["first_choice"] == 1
    assert d.topic_demand["t20"]["unmet_first_choice"] == 1
    assert d.topic_demand["t02"]["first_choice"] == 1
    assert d.topic_demand["t02"]["unmet_first_choice"] == 1
