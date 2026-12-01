from __future__ import annotations

from types import SimpleNamespace

import pytest

from thesis_allocation.engine.config import AllocationConfig, CapacityConfig, RankLimits
from thesis_allocation.engine.entities import (
    UNCONSTRAINED_CAPACITY,
    Assignment,
    Coach,
    Department,
    Student,
    Topic,
)
from thesis_allocation.engine.explain import (
    REASONS,
    explain_allocation,
    explanation_rows,
    ordinal,
)


def _assign(
    sid: str, tid: str, rank: int | None, cost: int = 0, forced: bool = False
) -> Assignment:
    return Assignment(
        student_id=sid, topic_id=tid, preference_rank=rank, effective_cost=cost, forced=forced
    )


def test_ordinal_labels() -> None:
    assert [ordinal(r) for r in (1, 2, 3, 4, 5, 7)] == ["1st", "2nd", "3rd", "4th", "5th", "7th"]


def test_first_choice_has_no_blocked_preferences(factories: SimpleNamespace) -> None:
    f = factories
    students = [f.make_student("s1", ("t1", "t2"))]
    topics = [f.make_topic("t1"), f.make_topic("t2")]
    out = explain_allocation(
        students, topics, [f.make_coach("c1")], [f.make_department()], [_assign("s1", "t1", 1)]
    )
    exp = out["s1"]
    assert exp.topic_id == "t1" and exp.rank == 1 and not exp.forced
    assert exp.blocked == ()
    assert exp.summary == "Got the 1st choice, T1."


def test_full_topic_then_coach_then_dept_then_trade_off(factories: SimpleNamespace) -> None:
    f = factories
    students = [
        f.make_student("s1", ("t1", "t2", "t3", "t4", "t5")),
        f.make_student("s2", ("t1",)),
        f.make_student("s3", ("t2",)),
        f.make_student("s4", ("t3",)),
    ]
    topics = [
        f.make_topic("t1", coach_ids=("c1",), department_id="d1", capacity=1),
        f.make_topic("t2", coach_ids=("c2",), department_id="d1", capacity=5),
        f.make_topic("t3", coach_ids=("c3",), department_id="d2", capacity=5),
        f.make_topic("t4", coach_ids=("c4",), department_id="d3", capacity=5),
        f.make_topic("t5", coach_ids=("c4",), department_id="d3", capacity=5),
    ]
    coaches = [
        f.make_coach("c1", capacity=5),
        f.make_coach("c2", capacity=1),
        f.make_coach("c3", capacity=5),
        f.make_coach("c4", capacity=UNCONSTRAINED_CAPACITY),
    ]
    departments = [
        f.make_department("d1"),
        f.make_department("d2", desired_max=1),
        f.make_department("d3"),
    ]
    cfg = AllocationConfig(capacity=CapacityConfig(enforce_dept_max=True, dept_max_mode="hard"))
    assignments = [
        _assign("s1", "t5", 5, 102),
        _assign("s2", "t1", 1),
        _assign("s3", "t2", 1),
        _assign("s4", "t3", 1),
    ]
    out = explain_allocation(students, topics, coaches, departments, assignments, cfg)
    exp = out["s1"]
    assert exp.rank == 5
    assert [b.reason for b in exp.blocked] == [
        "topic_full",
        "coach_full",
        "dept_full",
        "trade_off",
    ]
    assert [b.rank for b in exp.blocked] == [1, 2, 3, 4]
    assert "was full (1/1 seats)" in exp.blocked[0].detail
    assert "coach Coach c2 was at capacity (1/1)" in exp.blocked[1].detail
    assert "department d2 was at its maximum (1/1)" in exp.blocked[2].detail
    assert "had free seats" in exp.blocked[3].detail
    assert exp.summary.startswith("Got the 5th choice, T5. 1st choice T1 was full")
    assert all(reason in REASONS for reason in (b.reason for b in exp.blocked))

    lax = AllocationConfig(capacity=CapacityConfig(enforce_dept_max=False))
    out = explain_allocation(students, topics, coaches, departments, assignments, lax)
    assert out["s1"].blocked[2].reason == "trade_off"


def test_banned_forced_rank_limit_and_override_reasons(factories: SimpleNamespace) -> None:
    f = factories
    topics = [f.make_topic(t, capacity=9) for t in ("t1", "t2", "t3", "t4")]
    coaches = [f.make_coach("c1", capacity=99)]
    departments = [f.make_department()]

    banned = f.make_student("sb", ("t1", "t2"), banned_topics=("t1",))
    out = explain_allocation([banned], topics, coaches, departments, [_assign("sb", "t2", 2)])
    assert out["sb"].blocked[0].reason == "banned"

    forced = f.make_student("sf", ("t1", "t2"), forced_topic="t2")
    out = explain_allocation(
        [forced], topics, coaches, departments, [_assign("sf", "t2", 2, forced=True)]
    )
    assert out["sf"].forced
    assert out["sf"].blocked[0].reason == "forced_elsewhere"
    assert out["sf"].summary == "Forced assignment to T2 (administrative override)."

    limited = f.make_student("sl", ("t1", "t2"))
    cfg = AllocationConfig(rank_limits=RankLimits(min_rank=2))
    out = explain_allocation([limited], topics, coaches, departments, [_assign("sl", "t2", 2)], cfg)
    assert out["sl"].blocked[0].reason == "rank_limit"

    overridden = f.make_student("so", ("t1", "t2"), cost_overrides={"t1": 500})
    out = explain_allocation(
        [overridden], topics, coaches, departments, [_assign("so", "t2", 2, cost=1)]
    )
    assert out["so"].blocked[0].reason == "cost_override"
    assert "(500)" in out["so"].blocked[0].detail


def test_personal_max_rank_cap_keeps_rank_limit_reason(factories: SimpleNamespace) -> None:
    f = factories
    students = [f.make_student("s1", ("t1", "t2"), max_rank=1)]
    topics = [f.make_topic(t, capacity=9) for t in ("t1", "t2", "t3")]
    coaches = [f.make_coach("c1", capacity=99)]
    departments = [f.make_department()]
    out = explain_allocation(students, topics, coaches, departments, [_assign("s1", "t3", None)])

    blocked = [(b.topic_id, b.reason) for b in out["s1"].blocked]
    assert blocked == [("t1", "trade_off"), ("t2", "rank_limit")]


def test_unranked_and_unassigned_students(factories: SimpleNamespace) -> None:
    f = factories
    students = [f.make_student("s1", ("t1", "tX")), f.make_student("s2", ("t1",))]
    topics = [f.make_topic("t1", capacity=1), f.make_topic("t9", capacity=3)]
    coaches = [f.make_coach("c1", capacity=9)]
    departments = [f.make_department()]
    out = explain_allocation(
        students,
        topics,
        coaches,
        departments,
        [_assign("s1", "t9", None, 200), _assign("s2", "t1", 1)],
    )
    off = out["s1"]
    assert off.rank is None and off.topic_id == "t9"
    assert [b.reason for b in off.blocked] == ["topic_full", "unknown"]
    assert off.summary.startswith("Assigned off-list to T9")

    out = explain_allocation(students, topics, coaches, departments, [_assign("s2", "t1", 1)])
    missing = out["s1"]
    assert missing.topic_id is None and missing.rank is None
    assert missing.summary.startswith("Not assigned. 1st choice T1 was full")
    assert len(out) == 2


def test_explanation_rows_follow_student_order(factories: SimpleNamespace) -> None:
    f = factories
    students = [f.make_student("s2", ("t1",)), f.make_student("s1", ("t1",))]
    topics = [f.make_topic("t1", capacity=1)]
    out = explain_allocation(
        students, topics, [f.make_coach()], [f.make_department()], [_assign("s1", "t1", 1)]
    )
    rows = explanation_rows(out, students, topics)
    assert [r["student_id"] for r in rows] == ["s2", "s1"]
    assert rows[0]["topic"] == "" and rows[0]["rank"] == "" and rows[0]["blocked"] == 1
    assert rows[1]["topic"] == "T1" and rows[1]["rank"] == 1 and rows[1]["title"] == "Topic t1"
    assert rows[1]["explanation"] == "Got the 1st choice, T1."


def test_blank_coach_does_not_load_every_coach_of_a_co_supervised_topic(
    factories: SimpleNamespace,
) -> None:
    f = factories
    students = [
        f.make_student("s1", ("t1",)),
        f.make_student("s2", ("t1", "t3")),
    ]
    topics = [
        f.make_topic("t1", coach_ids=("c1", "c2"), department_id="d1", capacity=5),
        f.make_topic("t3", coach_ids=("c3",), department_id="d1", capacity=5),
    ]
    coaches = [
        f.make_coach("c1", capacity=1),
        f.make_coach("c2", capacity=1),
        f.make_coach("c3", capacity=5),
    ]
    out = explain_allocation(
        students,
        topics,
        coaches,
        [f.make_department("d1")],
        [_assign("s1", "t1", 1), _assign("s2", "t3", 2)],
    )
    assert [b.reason for b in out["s2"].blocked] == ["trade_off"]


def _full_department_world(
    f: SimpleNamespace,
) -> tuple[list[Student], list[Topic], list[Coach], list[Department], list[Assignment]]:
    students = [f.make_student("s1", ("t3", "t4")), f.make_student("s4", ("t3",))]
    topics = [
        f.make_topic("t3", coach_ids=("c3",), department_id="d2", capacity=5),
        f.make_topic("t4", coach_ids=("c4",), department_id="d3", capacity=5),
    ]
    coaches = [f.make_coach("c3", capacity=5), f.make_coach("c4", capacity=5)]
    departments = [f.make_department("d2", desired_max=1), f.make_department("d3")]
    assignments = [_assign("s1", "t4", 2), _assign("s4", "t3", 1)]
    return students, topics, coaches, departments, assignments


def test_hard_department_maximum_reason_is_unchanged(factories: SimpleNamespace) -> None:
    students, topics, coaches, departments, assignments = _full_department_world(factories)
    cfg = AllocationConfig(capacity=CapacityConfig(enforce_dept_max=True, dept_max_mode="hard"))

    out = explain_allocation(students, topics, coaches, departments, assignments, cfg)

    (blocked,) = out["s1"].blocked
    assert blocked.reason == "dept_full"
    assert blocked.detail == "1st choice T3 had seats, but department d2 was at its maximum (1/1)"


def test_soft_department_maximum_names_the_penalty_of_a_seat_above_it(
    factories: SimpleNamespace,
) -> None:
    students, topics, coaches, departments, assignments = _full_department_world(factories)
    soft = CapacityConfig(enforce_dept_max=True, dept_max_mode="soft", dept_overflow_penalty=1200)
    cfg = AllocationConfig(capacity=soft)

    out = explain_allocation(students, topics, coaches, departments, assignments, cfg)

    (blocked,) = out["s1"].blocked
    assert blocked.reason == "dept_full"
    assert blocked.detail == (
        "1st choice T3 had seats, but department d2 was at its maximum (1/1)"
        " and a seat above it costs 1200"
    )
    assert "impossible" not in blocked.detail


@pytest.mark.parametrize(
    ("phases", "expected"),
    [
        ({}, "the overall optimum placed the student elsewhere"),
        ({"epsilon_phase2": True}, "the epsilon balance phase placed the student elsewhere"),
        ({"leximin_applied": True}, "the leximin fairness phase placed the student elsewhere"),
        (
            {"epsilon_phase2": True, "leximin_applied": True},
            "the second phases (epsilon balance and leximin fairness) placed the student elsewhere",
        ),
    ],
)
def test_trade_off_names_the_second_phase_that_produced_the_result(
    factories: SimpleNamespace, phases: dict[str, bool], expected: str
) -> None:
    f = factories
    students = [f.make_student("s1", ("t1", "t2"))]
    topics = [
        f.make_topic("t1", coach_ids=("c1",), department_id="d1", capacity=5),
        f.make_topic("t2", coach_ids=("c1",), department_id="d1", capacity=5),
    ]
    out = explain_allocation(
        students,
        topics,
        [f.make_coach("c1", capacity=5)],
        [f.make_department("d1")],
        [_assign("s1", "t2", 2)],
        **phases,
    )

    (blocked,) = out["s1"].blocked
    assert blocked.reason == "trade_off"
    assert blocked.detail.startswith(f"1st choice T1 had free seats; {expected}")
    assert ("equal costs" in blocked.detail) == (not phases)
