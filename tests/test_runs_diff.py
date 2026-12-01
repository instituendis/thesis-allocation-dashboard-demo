from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest

from thesis_allocation.app.runs_diff import (
    Move,
    RunAssignmentDiff,
    assignments_diff,
    run_assignment_diff,
)
from thesis_allocation.app.session import RunRecord
from thesis_allocation.engine.config import AllocationConfig, CostConfig
from thesis_allocation.engine.entities import Assignment, Student, Topic
from thesis_allocation.engine.metrics import compute_metrics


def _world(
    factories: SimpleNamespace,
) -> tuple[list[Student], dict[str, Topic], list, list]:
    students = [
        factories.make_student("s1", ("t1", "t2", "t3")),
        factories.make_student("s2", ("t1", "t2", "t3")),
        factories.make_student("s3", ("t1", "t2", "t3")),
    ]
    topics = [factories.make_topic(f"t{i}", ("c1",), "d1", capacity=5) for i in (1, 2, 3)]
    coaches = [factories.make_coach("c1", capacity=5)]
    departments = [factories.make_department("d1")]
    return students, {t.topic_id: t for t in topics}, coaches, departments


def _assignment(sid: str, topic_id: str, rank: int = 1, cost: int = 0) -> Assignment:
    return Assignment(student_id=sid, topic_id=topic_id, preference_rank=rank, effective_cost=cost)


def _record(config: AllocationConfig, assignments: list[Assignment], world: tuple) -> RunRecord:
    students, topics_by_id, coaches, departments = world
    return RunRecord(
        id=f"r-{id(assignments)}",
        label="Run",
        created="2026-11-07T00:00:00",
        config=config,
        assignments=list(assignments),
        unassigned=[],
        metrics=compute_metrics(
            students, list(topics_by_id.values()), coaches, departments, list(assignments)
        ),
        objective=0.0,
        status="optimal",
    )


def _config(mode: str = "competition") -> AllocationConfig:
    return AllocationConfig(costs=CostConfig(tier_rank_mode=mode))


def test_move_with_rank_change(factories: SimpleNamespace) -> None:
    world = _world(factories)
    students, topics_by_id, _coaches, _departments = world
    run_a = _record(_config(), [_assignment("s1", "t1", rank=1)], world)
    run_b = _record(_config(), [_assignment("s1", "t2", rank=2)], world)

    diff = run_assignment_diff(students, topics_by_id, run_a, run_b)
    assert diff.newly_assigned == () and diff.dropped == ()
    assert diff.moves == (Move("s1", "t1", "t2", 1, 2),)
    move = diff.moves[0]
    assert move.rank_delta == 1
    assert diff.is_empty is False


def test_newly_assigned_and_dropped_lists(factories: SimpleNamespace) -> None:
    world = _world(factories)
    students, topics_by_id, _coaches, _departments = world
    run_a = _record(_config(), [_assignment("s1", "t1"), _assignment("s3", "t1")], world)
    run_b = _record(_config(), [_assignment("s1", "t1"), _assignment("s2", "t1")], world)

    diff = run_assignment_diff(students, topics_by_id, run_a, run_b)
    assert diff.moves == ()
    assert diff.newly_assigned == ("s2",)
    assert diff.dropped == ("s3",)


def test_identical_runs_yield_an_empty_diff(factories: SimpleNamespace) -> None:
    world = _world(factories)
    students, topics_by_id, _coaches, _departments = world
    run_a = _record(_config(), [_assignment("s1", "t1", rank=1, cost=0)], world)
    run_b = _record(_config("dense"), [_assignment("s1", "t1", rank=4, cost=99)], world)

    diff = run_assignment_diff(students, topics_by_id, run_a, run_b)
    assert diff.moves == ()
    assert diff.newly_assigned == () and diff.dropped == ()
    assert diff.is_empty is True


def test_ranks_follow_each_run_own_tier_rank_mode(factories: SimpleNamespace) -> None:
    world = _world(factories)
    students, topics_by_id, _coaches, _departments = world
    tied = factories.make_student("s1", ("t1", "t2", "t3"), pref_tiers=(1, 1, 2))
    students = [tied, *students[1:]]

    run_a = _record(_config("competition"), [_assignment("s1", "t3")], world)
    run_b = _record(_config("dense"), [_assignment("s1", "t2")], world)
    diff = run_assignment_diff(students, topics_by_id, run_a, run_b)
    assert diff.moves == (Move("s1", "t3", "t2", 3, 1),)
    assert diff.moves[0].rank_delta == -2

    flipped = run_assignment_diff(students, topics_by_id, run_b, run_a)
    assert flipped.moves == (Move("s1", "t2", "t3", 1, 3),)
    assert flipped.moves[0].rank_delta == 2


def test_unknown_student_and_topic_rank_none(factories: SimpleNamespace) -> None:
    world = _world(factories)
    students, topics_by_id, _coaches, _departments = world
    run_a = _record(_config(), [_assignment("ghost", "t1")], world)
    run_b = _record(_config(), [_assignment("ghost", "t9")], world)
    diff = run_assignment_diff(students, topics_by_id, run_a, run_b)
    assert diff.moves == (Move("ghost", "t1", "t9", None, None),)
    assert diff.moves[0].rank_delta is None

    run_a2 = _record(_config(), [_assignment("s1", "t1")], world)
    run_b2 = _record(_config(), [_assignment("s1", "tx")], world)
    diff2 = run_assignment_diff(students, topics_by_id, run_a2, run_b2)
    assert diff2.moves == (Move("s1", "t1", "tx", 1, None),)


def test_moves_order_by_abs_delta_then_student_id(factories: SimpleNamespace) -> None:
    world = _world(factories)
    students, topics_by_id, _coaches, _departments = world
    tied = factories.make_student("s4", ("t1", "t2", "t3"), pref_tiers=(1, 1, 3))
    students = [tied, *students]
    run_a = _record(
        _config(),
        [
            _assignment("s1", "t1", rank=1),
            _assignment("s2", "t1", rank=1),
            _assignment("s3", "t2", rank=2),
            _assignment("s4", "t1", rank=1),
            _assignment("ghost", "t1"),
        ],
        world,
    )
    run_b = _record(
        _config(),
        [
            _assignment("s1", "t2", rank=2),
            _assignment("s2", "t3", rank=3),
            _assignment("s3", "t1", rank=1),
            _assignment("s4", "t2", rank=1),
            _assignment("ghost", "t2"),
        ],
        world,
    )

    diff = run_assignment_diff(students, topics_by_id, run_a, run_b)
    assert [m.student_id for m in diff.moves] == ["s2", "s1", "s3", "s4", "ghost"]
    assert [m.rank_delta for m in diff.moves] == [2, 1, -1, 0, None]


def test_newly_and_dropped_sorted_by_student_id(factories: SimpleNamespace) -> None:
    world = _world(factories)
    students, topics_by_id, _coaches, _departments = world
    run_a = _record(
        _config(),
        [_assignment("s1", "t1"), _assignment("s9", "t1"), _assignment("s3", "t1")],
        world,
    )
    run_b = _record(
        _config(),
        [_assignment("s1", "t1"), _assignment("s10", "t1"), _assignment("s2", "t1")],
        world,
    )
    diff = run_assignment_diff(students, topics_by_id, run_a, run_b)
    assert diff.moves == ()
    assert diff.newly_assigned == ("s10", "s2")
    assert diff.dropped == ("s3", "s9")


def test_result_dataclasses_are_frozen() -> None:
    move = Move("s1", "t1", "t2", 1, 2)
    diff = RunAssignmentDiff((move,), (), ())
    with pytest.raises(dataclasses.FrozenInstanceError):
        move.from_rank = 3  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        diff.moves = ()  # type: ignore[misc]


def test_assignments_diff_move_with_per_side_modes(factories: SimpleNamespace) -> None:
    world = _world(factories)
    students, topics_by_id, _coaches, _departments = world
    tied = factories.make_student("s1", ("t1", "t2", "t3"), pref_tiers=(1, 1, 2))
    students = [tied, *students[1:]]
    side_a = [_assignment("s1", "t3")]
    side_b = [_assignment("s1", "t2")]

    diff = assignments_diff(
        students, topics_by_id, side_a, side_b, mode_a="competition", mode_b="dense"
    )
    assert diff.newly_assigned == () and diff.dropped == ()
    assert diff.moves == (Move("s1", "t3", "t2", 3, 1),)
    assert diff.moves[0].rank_delta == -2

    run_a = _record(_config("competition"), side_a, world)
    run_b = _record(_config("dense"), side_b, world)
    assert run_assignment_diff(students, topics_by_id, run_a, run_b) == diff


def test_assignments_diff_missing_and_extra_students(factories: SimpleNamespace) -> None:
    world = _world(factories)
    students, topics_by_id, _coaches, _departments = world
    side_a = [_assignment("s1", "t1"), _assignment("s3", "t1")]
    side_b = [_assignment("s1", "t1"), _assignment("s2", "t1"), _assignment("s9", "tx")]

    diff = assignments_diff(students, topics_by_id, side_a, side_b)
    assert diff.moves == ()
    assert diff.dropped == ("s3",)
    assert diff.newly_assigned == ("s2", "s9")
    assert diff.is_empty is False
