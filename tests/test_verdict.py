from __future__ import annotations

from types import SimpleNamespace

import pytest

from thesis_allocation.engine.config import CapacityConfig
from thesis_allocation.engine.entities import Assignment, Student, Topic
from thesis_allocation.engine.metrics import compute_metrics
from thesis_allocation.engine.results import AllocationMetrics
from thesis_allocation.engine.verdict import WORSE_RANK_FROM, allocation_findings


def test_a_clean_allocation_has_no_findings(factories: SimpleNamespace) -> None:
    students = [factories.make_student("s1", ("t1",)), factories.make_student("s2", ("t2",))]
    topics = [
        factories.make_topic("t1", "c1", capacity=2),
        factories.make_topic("t2", "c1", capacity=2),
    ]
    coaches = [factories.make_coach("c1", capacity=4)]
    departments = [factories.make_department("d1")]
    rows = [
        Assignment("s1", "t1", 1, 0, coach_id="c1"),
        Assignment("s2", "t2", 1, 0, coach_id="c1"),
    ]
    metrics = compute_metrics(students, topics, coaches, departments, rows)

    assert allocation_findings(students, topics, rows, metrics) == ()


def test_breaks_are_structured_findings_in_canonical_order(factories: SimpleNamespace) -> None:
    students = [
        factories.make_student("s1", ("t1", "t2"), forced_topic="t2"),
        factories.make_student("s2", ("t1",), banned_topics=("t1",)),
        factories.make_student("s3", ("t1",)),
    ]
    topics = [
        factories.make_topic("t1", "c1", capacity=1),
        factories.make_topic("t2", "c1", capacity=3),
    ]
    coaches = [factories.make_coach("c1", capacity=3)]
    departments = [factories.make_department("d1")]
    rows = [
        Assignment("s1", "t1", 2, 0, coach_id="c1"),
        Assignment("s2", "t1", 1, 0, coach_id="c1"),
        Assignment("ghost", "t9", 3, 0),
    ]
    metrics = compute_metrics(students, topics, coaches, departments, rows)
    found = allocation_findings(students, topics, rows, metrics)

    assert [f.kind for f in found] == [
        "topic_overfilled",
        "forced_mismatch",
        "banned_assigned",
        "missing_rows",
        "unknown_students",
        "unknown_topics",
        "worse_ranks",
        "off_preferences",
    ]
    by_kind = {f.kind: f for f in found}
    overfilled = by_kind["topic_overfilled"]
    assert (overfilled.subject, overfilled.assigned, overfilled.limit) == ("t1", 2, 1)
    forced = by_kind["forced_mismatch"]
    assert (forced.subject, forced.expected, forced.topic) == ("s1", "t2", "t1")
    banned = by_kind["banned_assigned"]
    assert (banned.subject, banned.topic) == ("s2", "t1")
    assert by_kind["missing_rows"].ids == ("s3",)
    assert by_kind["unknown_students"].ids == ("ghost",)
    assert by_kind["unknown_topics"].ids == ("t9",)
    worse = by_kind["worse_ranks"]
    assert (worse.limit, worse.amount, worse.ids) == (WORSE_RANK_FROM, 1, ("ghost",))


def test_shortfall_and_signed_target_deviation(factories: SimpleNamespace) -> None:
    students = [factories.make_student("s1", ("t1",))]
    topics = [factories.make_topic("t1", "c1", capacity=5, min_capacity=2, target=3)]
    coaches = [factories.make_coach("c1", capacity=5)]
    departments = [factories.make_department("d1")]
    rows = [Assignment("s1", "t1", 1, 0, coach_id="c1")]
    metrics = compute_metrics(students, topics, coaches, departments, rows)
    found = allocation_findings(students, topics, rows, metrics)

    shortfall = next(f for f in found if f.kind == "topic_shortfall")
    assert (shortfall.subject, shortfall.limit, shortfall.amount) == ("t1", 2, 1)
    target = next(f for f in found if f.kind == "topic_target")
    assert (target.subject, target.limit, target.amount) == ("t1", 3, -2)


def test_metrics_flags_are_read_not_recomputed(factories: SimpleNamespace) -> None:
    metrics = SimpleNamespace(
        per_topic={"t1": {"assigned": 4, "capacity": 2, "overfilled": True}},
        per_coach={},
        per_department={},
        students_off_preferences=[],
    )
    found = allocation_findings([], [], [], metrics)  # type: ignore[arg-type]

    assert [(f.kind, f.subject, f.assigned, f.limit) for f in found] == [
        ("topic_overfilled", "t1", 4, 2)
    ]


def _three_students_in_one_department(
    factories: SimpleNamespace, desired_max: int = 1
) -> tuple[list[Student], list[Topic], list[Assignment], AllocationMetrics]:
    students = [factories.make_student(f"s{i}", ("t1",)) for i in (1, 2, 3)]
    topics = [factories.make_topic("t1", "c1", capacity=5, department_id="d1")]
    coaches = [factories.make_coach("c1", capacity=5)]
    departments = [factories.make_department("d1", desired_max=desired_max)]
    rows = [Assignment(f"s{i}", "t1", 1, 0, coach_id="c1") for i in (1, 2, 3)]
    metrics = compute_metrics(students, topics, coaches, departments, rows)
    return students, topics, rows, metrics


def test_department_over_a_soft_maximum_is_a_penalised_overflow(factories: SimpleNamespace) -> None:
    students, topics, rows, metrics = _three_students_in_one_department(factories)
    soft = CapacityConfig(enforce_dept_max=True, dept_max_mode="soft", dept_overflow_penalty=1200)

    found = allocation_findings(students, topics, rows, metrics, capacity=soft)

    assert [f.kind for f in found] == ["department_soft_overflow"]
    overflow = found[0]
    assert (overflow.subject, overflow.assigned, overflow.limit) == ("d1", 3, 1)
    assert (overflow.amount, overflow.penalty) == (2, 1200)


@pytest.mark.parametrize(
    "capacity",
    [
        None,
        CapacityConfig(enforce_dept_max=True, dept_max_mode="hard"),
    ],
)
def test_department_over_a_hard_maximum_stays_a_breach(
    factories: SimpleNamespace, capacity: CapacityConfig | None
) -> None:
    students, topics, rows, metrics = _three_students_in_one_department(factories)

    found = allocation_findings(students, topics, rows, metrics, capacity=capacity)

    assert [f.kind for f in found] == ["department_above_max"]
    assert found[0].penalty is None


@pytest.mark.parametrize("mode", ["soft", "hard"])
def test_department_over_an_unenforced_maximum_is_not_a_breach(
    factories: SimpleNamespace, mode: str
) -> None:
    students, topics, rows, metrics = _three_students_in_one_department(factories)
    off = CapacityConfig(enforce_dept_max=False, dept_max_mode=mode)

    found = allocation_findings(students, topics, rows, metrics, capacity=off)

    assert [f.kind for f in found] == ["department_unenforced_overflow"]
    assert (found[0].subject, found[0].assigned, found[0].limit, found[0].amount) == ("d1", 3, 1, 2)
    assert found[0].penalty is None


def test_each_soft_overflowing_department_gets_its_own_finding(factories: SimpleNamespace) -> None:
    students = [
        factories.make_student("s1", ("t1",)),
        factories.make_student("s2", ("t1",)),
        factories.make_student("s3", ("t2",)),
    ]
    topics = [
        factories.make_topic("t1", "c1", capacity=5, department_id="d1"),
        factories.make_topic("t2", "c1", capacity=5, department_id="d2"),
    ]
    coaches = [factories.make_coach("c1", capacity=5)]
    departments = [
        factories.make_department("d1", desired_max=1),
        factories.make_department("d2", desired_max=0),
    ]
    rows = [
        Assignment("s1", "t1", 1, 0, coach_id="c1"),
        Assignment("s2", "t1", 1, 0, coach_id="c1"),
        Assignment("s3", "t2", 1, 0, coach_id="c1"),
    ]
    metrics = compute_metrics(students, topics, coaches, departments, rows)
    soft = CapacityConfig(enforce_dept_max=True, dept_max_mode="soft", dept_overflow_penalty=300)

    found = allocation_findings(students, topics, rows, metrics, capacity=soft)

    assert [(f.kind, f.subject, f.amount) for f in found] == [
        ("department_soft_overflow", "d1", 1),
        ("department_soft_overflow", "d2", 1),
    ]
    assert all(f.penalty == 300 for f in found)
