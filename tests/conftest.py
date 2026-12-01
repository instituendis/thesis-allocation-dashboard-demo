from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pytest

from thesis_allocation.engine.entities import Assignment, Coach, Department, Student, Topic
from thesis_allocation.engine.results import AllocationMetrics


@pytest.fixture(autouse=True)
def _demo_mode_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("THESIS_ALLOCATION_DEMO", "0")


def make_student(
    sid: str = "s1",
    preferences: tuple[str, ...] = ("t1", "t2", "t3", "t4", "t5"),
    **overrides: object,
) -> Student:
    fields: dict[str, object] = {
        "student_id": sid,
        "response_id": f"R_{sid}",
        "first_name": "First",
        "last_name": f"Last-{sid}",
        "email": f"{sid}@example.edu",
        "student_number": "",
        "thesis_year": "cohort-b",
        "wants_thesis_this_year": True,
        "preferences": preferences,
        "comment": "",
        "forced_topic": None,
        "banned_topics": (),
        "cost_overrides": {},
    }
    fields.update(overrides)
    return Student(**fields)  # type: ignore[arg-type]


def make_topic(
    tid: str = "t1",
    coach_ids: str | tuple[str, ...] = "c1",
    department_id: str = "d1",
    **overrides: object,
) -> Topic:
    coaches = (coach_ids,) if isinstance(coach_ids, str) else tuple(coach_ids)
    fields: dict[str, object] = {
        "topic_id": tid,
        "survey_code": tid.upper(),
        "title": f"Topic {tid}",
        "coach_ids": coaches,
        "department_id": department_id,
        "profile": "",
        "capacity": 1,
    }
    fields.update(overrides)
    return Topic(**fields)  # type: ignore[arg-type]


def make_coach(cid: str = "c1", **overrides: object) -> Coach:
    fields: dict[str, object] = {"coach_id": cid, "name": f"Coach {cid}", "capacity": 3}
    fields.update(overrides)
    return Coach(**fields)  # type: ignore[arg-type]


def make_department(did: str = "d1", **overrides: object) -> Department:
    fields: dict[str, object] = {"department_id": did, "desired_min": 0, "desired_max": None}
    fields.update(overrides)
    return Department(**fields)  # type: ignore[arg-type]


@pytest.fixture
def small_world() -> dict[str, list]:
    return {
        "students": [
            make_student("s1", ("t1", "t2", "t3")),
            make_student("s2", ("t2", "t1", "t3")),
            make_student("s3", ("t3", "t1", "t2"), forced_topic="t3"),
        ],
        "topics": [
            make_topic("t1", "c1", "d1"),
            make_topic("t2", "c1", "d1"),
            make_topic("t3", "c2", "d2"),
        ],
        "coaches": [make_coach("c1", capacity=2), make_coach("c2", capacity=2)],
        "departments": [
            make_department("d1", desired_min=1, desired_max=3),
            make_department("d2", desired_min=0, desired_max=2),
        ],
    }


@pytest.fixture
def factories() -> SimpleNamespace:
    return SimpleNamespace(
        make_student=make_student,
        make_topic=make_topic,
        make_coach=make_coach,
        make_department=make_department,
    )


def make_assignment(**overrides: object) -> Assignment:
    fields: dict[str, object] = {
        "student_id": "s1",
        "topic_id": "t1",
        "preference_rank": 1,
        "effective_cost": 0,
    }
    fields.update(overrides)
    return Assignment(**fields)  # type: ignore[arg-type]


def make_metrics(rank_distribution: dict[str, int]) -> AllocationMetrics:
    return AllocationMetrics(
        n_students=3,
        n_assigned=2,
        n_unassigned=1,
        rank_distribution=rank_distribution,
        mean_rank=1.0,
        top1_pct=50.0,
        top3_pct=50.0,
        cost_mean=100.0,
        cost_std=100.0,
        gini_effective_cost=0.0,
        gini_note="",
        per_department={},
        per_topic={},
        per_coach={},
    )


def ods_world(small_world: dict[str, list]) -> tuple[list, list, list, list]:
    students = list(small_world["students"])
    topics = [
        replace(t, title="=SUM(A1)") if t.topic_id == "t3" else t for t in small_world["topics"]
    ]
    return students, topics, list(small_world["coaches"]), list(small_world["departments"])


def ods_scenario(small_world: dict[str, list]) -> tuple[tuple[list, list, list, list], list, dict]:
    world = ods_world(small_world)
    students = world[0]
    students[1] = replace(students[1], comment="-; DROP TABLE students")
    assignments = [
        make_assignment(
            student_id="s1", topic_id="t1", preference_rank=1, effective_cost=0, coach_id="c1"
        ),
        make_assignment(
            student_id="s2",
            topic_id="t1",
            preference_rank=None,
            effective_cost=200,
            via_topic_overflow=True,
            coach_id="c1",
        ),
    ]
    metrics = make_metrics({"1": 1, "2": 0, "3": 0, "4": 0, "5": 0, "unranked": 1})
    return world, assignments, metrics
