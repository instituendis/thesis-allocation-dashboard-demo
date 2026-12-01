from __future__ import annotations

from thesis_allocation.engine.analysis import compute_analysis
from thesis_allocation.engine.entities import (
    UNCONSTRAINED_CAPACITY,
    Assignment,
    Coach,
    Department,
    Student,
    Topic,
)
from thesis_allocation.engine.metrics import compute_metrics


def _student(sid: str, prefs: tuple[str, ...] = ()) -> Student:
    return Student(
        student_id=sid,
        response_id=f"r_{sid}",
        first_name=sid,
        last_name=sid.upper(),
        email=f"{sid}@example.org",
        student_number="",
        thesis_year="",
        wants_thesis_this_year=True,
        preferences=prefs,
        comment="",
        forced_topic=None,
        banned_topics=(),
        cost_overrides={},
    )


def _topic(
    tid: str,
    coaches: tuple[str, ...],
    capacity: int = 5,
    min_capacity: int = 0,
    target: int | None = None,
    department: str = "d1",
) -> Topic:
    return Topic(
        topic_id=tid,
        survey_code=tid.upper(),
        title=f"Topic {tid}",
        coach_ids=coaches,
        department_id=department,
        profile="",
        capacity=capacity,
        min_capacity=min_capacity,
        target=target,
    )


def _coach(cid: str, capacity: int = 10, min_capacity: int = 0, target: int | None = None) -> Coach:
    return Coach(
        coach_id=cid,
        name=f"Coach {cid}",
        capacity=capacity,
        min_capacity=min_capacity,
        target=target,
    )


def _dept(
    did: str, desired_min: int = 0, desired_max: int | None = None, target: int | None = None
) -> Department:
    return Department(
        department_id=did, desired_min=desired_min, desired_max=desired_max, target=target
    )


def _assign(sid: str, tid: str, coach_id: str | None = None, rank: int = 1) -> Assignment:
    return Assignment(
        student_id=sid, topic_id=tid, preference_rank=rank, effective_cost=0, coach_id=coach_id
    )


def test_metrics_per_topic_carries_min_target_shortfall() -> None:
    topics = [_topic("t1", ("c1",), capacity=2, min_capacity=1, target=2)]
    coaches = [_coach("c1")]
    departments = [_dept("d1")]
    metrics = compute_metrics([], topics, coaches, departments, [_assign("s1", "t1")])
    entry = metrics.per_topic["t1"]
    assert entry["assigned"] == 1
    assert entry["capacity"] == 2
    assert entry["min_capacity"] == 1
    assert entry["target"] == 2
    assert entry["shortfall"] == 0
    assert entry["overfilled"] is False


def test_metrics_shortfall_and_sentinel_overfilled_false() -> None:
    topics = [
        _topic("t1", ("c1",), capacity=UNCONSTRAINED_CAPACITY, min_capacity=2),
        _topic("t2", ("c2",), capacity=UNCONSTRAINED_CAPACITY, min_capacity=2),
    ]
    coaches = [
        _coach("c1", capacity=UNCONSTRAINED_CAPACITY),
        _coach("c2", capacity=UNCONSTRAINED_CAPACITY, target=1),
    ]
    departments = [_dept("d1", target=3)]
    assignments = [
        _assign("s1", "t1"),
        _assign("s2", "t1"),
        _assign("s3", "t1"),
    ]
    metrics = compute_metrics([], topics, coaches, departments, assignments)
    assert metrics.per_topic["t1"]["shortfall"] == 0
    assert metrics.per_topic["t1"]["overfilled"] is False
    assert metrics.per_topic["t2"]["shortfall"] == 2
    assert metrics.per_topic["t2"]["target"] is None
    assert metrics.per_coach["c1"]["overfilled"] is False
    assert metrics.per_coach["c1"]["target"] is None
    assert metrics.per_coach["c2"]["target"] == 1
    assert metrics.per_department["d1"]["target"] == 3


def test_metrics_multi_coach_attribution_via_assignment_coach() -> None:
    topics = [_topic("t1", ("c1", "c2"))]
    coaches = [_coach("c1"), _coach("c2")]
    departments = [_dept("d1")]
    assignments = [
        _assign("s1", "t1", coach_id="c1"),
        _assign("s2", "t1", coach_id="c2"),
    ]
    metrics = compute_metrics([], topics, coaches, departments, assignments)
    assert metrics.per_coach["c1"]["assigned"] == 1
    assert metrics.per_coach["c2"]["assigned"] == 1


def test_analysis_utilization_min_target_and_sentinel() -> None:
    topics = [
        _topic("t1", ("c1",), capacity=UNCONSTRAINED_CAPACITY, min_capacity=1, target=2),
        _topic("t2", ("c2",), capacity=4, target=1),
    ]
    coaches = [
        _coach("c1", capacity=UNCONSTRAINED_CAPACITY),
        _coach("c2", capacity=4, min_capacity=1, target=1),
    ]
    departments = [_dept("d1", desired_min=1, desired_max=5, target=2)]
    assignments = [_assign("s1", "t1")]
    analysis = compute_analysis(
        [_student("s1", ("t1", "t2"))], topics, coaches, departments, assignments
    )

    t1 = analysis.per_topic["t1"]
    assert t1.capacity is None
    assert t1.utilization_pct is None
    assert t1.min_capacity == 1
    assert t1.target == 2
    assert t1.shortfall == 0

    t2 = analysis.per_topic["t2"]
    assert t2.capacity == 4
    assert t2.utilization_pct == 0.0
    assert t2.target == 1
    assert t2.shortfall == 0

    assert analysis.per_coach["c1"].capacity is None
    assert analysis.per_coach["c1"].utilization_pct is None
    assert analysis.per_coach["c2"].min_capacity == 1
    assert analysis.per_coach["c2"].shortfall == 1

    dept = analysis.per_department["d1"]
    assert dept.capacity == 5
    assert dept.min_capacity == 1
    assert dept.target == 2
    assert dept.shortfall == 0


def test_analysis_demand_capacity_none_and_no_sentinel_bottleneck() -> None:
    topics = [_topic("t1", ("c1",), capacity=UNCONSTRAINED_CAPACITY)]
    coaches = [_coach("c1", capacity=UNCONSTRAINED_CAPACITY)]
    departments = [_dept("d1")]
    students = [_student("s1", ("t1",)), _student("s2", ("t1",))]
    assignments = [_assign("s1", "t1")]
    analysis = compute_analysis(students, topics, coaches, departments, assignments)

    assert analysis.topic_demand["t1"]["capacity"] is None
    assert analysis.coach_demand["c1"]["capacity"] is None
    assert analysis.bottlenecks == ()


def test_analysis_real_capacity_bottleneck_still_detected() -> None:
    topics = [_topic("t1", ("c1",), capacity=1)]
    coaches = [_coach("c1", capacity=1)]
    departments = [_dept("d1")]
    students = [_student("s1", ("t1",)), _student("s2", ("t1",))]
    assignments = [_assign("s1", "t1")]
    analysis = compute_analysis(students, topics, coaches, departments, assignments)
    kinds = {(b.kind, b.entity_id) for b in analysis.bottlenecks}
    assert ("topic", "t1") in kinds
    assert ("coach", "c1") in kinds


def test_analysis_department_demand_sentinel_capacity_is_none() -> None:
    topics = [
        _topic("t1", ("c1",), capacity=2, department="d1"),
        _topic("t2", ("c2",), capacity=UNCONSTRAINED_CAPACITY, department="d1"),
    ]
    coaches = [_coach("c1"), _coach("c2")]
    departments = [_dept("d1")]
    analysis = compute_analysis([], topics, coaches, departments, [])
    assert analysis.department_demand["d1"]["capacity"] is None


def test_analysis_multi_coach_load_attribution() -> None:
    topics = [_topic("t1", ("c1", "c2"))]
    coaches = [_coach("c1"), _coach("c2")]
    departments = [_dept("d1")]
    students = [_student("s1", ("t1",)), _student("s2", ("t1",))]
    assignments = [
        _assign("s1", "t1", coach_id="c1"),
        _assign("s2", "t1", coach_id="c2"),
    ]
    analysis = compute_analysis(students, topics, coaches, departments, assignments)
    assert analysis.per_coach["c1"].assigned == 1
    assert analysis.per_coach["c2"].assigned == 1
    assert analysis.per_coach_ranks["c1"]["1"] == 1
    assert analysis.per_coach_ranks["c2"]["1"] == 1
    assert analysis.coach_demand["c1"]["n_topics"] == 1
    assert analysis.coach_demand["c1"]["assigned"] == 1
    assert analysis.coach_demand["c2"]["assigned"] == 1


def test_analysis_multi_coach_fallback_without_assignment_coach() -> None:
    topics = [_topic("t1", ("c1", "c2"))]
    coaches = [_coach("c1"), _coach("c2")]
    departments = [_dept("d1")]
    analysis = compute_analysis([], topics, coaches, departments, [_assign("s1", "t1")])
    assert analysis.per_coach["c1"].assigned == 1
    assert analysis.per_coach["c2"].assigned == 0
