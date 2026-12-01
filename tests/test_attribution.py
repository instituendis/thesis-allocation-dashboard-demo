from __future__ import annotations

from thesis_allocation.engine.attribution import (
    INFERRED_COACH,
    NOT_SUPERVISING,
    coach_loads,
    coach_with_room,
    primary_coach,
    resolve_supervision,
    supervising_coaches,
)
from thesis_allocation.engine.entities import UNCONSTRAINED_CAPACITY, Assignment, Topic

CO = Topic("t1", "T01", "x", ("c1", "c2"), "d1", "", 5)
SOLO = Topic("t2", "T02", "x", ("c3",), "d1", "", 5)


def test_coach_with_room_rule() -> None:
    assert coach_with_room(("c1", "c2"), {"c1": 2, "c2": 1}, {"c1": 1, "c2": 1}) == "c2"
    assert coach_with_room(("c1", "c2"), {"c1": 2, "c2": 2}, {"c1": 1, "c2": 1}) == "c1"
    assert coach_with_room(("c1", "c2"), {"c1": 9}, {"c1": UNCONSTRAINED_CAPACITY}) == "c1"
    assert coach_with_room(("c1", "c2"), {"c1": 9}, {}) == "c1"
    assert coach_with_room((), {}, {}) is None


def test_recorded_valid_coach_wins_and_is_counted_once() -> None:
    row = Assignment("s1", "t1", 1, 0, coach_id="c2")
    assert supervising_coaches(row, CO) == ("c2",)
    assert primary_coach(row, CO) == "c2"
    assert resolve_supervision([row], [CO]).warnings == ()


def test_load_free_fallback_is_the_first_coach() -> None:
    blank = Assignment("s1", "t1", 1, 0)
    wrong = Assignment("s2", "t1", 1, 0, coach_id="c3")
    assert supervising_coaches(blank, CO) == ("c1",)
    assert supervising_coaches(wrong, CO) == ("c1",)
    assert supervising_coaches(blank, Topic("t9", "T9", "x", (), "d1", "", 5)) == ()
    assert primary_coach(blank, None) is None
    assert primary_coach(Assignment("s1", "tX", 1, 0, coach_id="c9"), None) == "c9"


def test_resolution_uses_loads_and_the_supervision_matches_supervising_coaches() -> None:
    rows = [
        Assignment("s1", "t1", 1, 0, coach_id="c1"),
        Assignment("s2", "t1", 1, 0),
        Assignment("s3", "t2", 1, 0),
    ]
    supervision = resolve_supervision(rows, [CO, SOLO], {"c1": 1, "c2": 5})
    assert supervising_coaches(rows[1], CO, supervision) == ("c2",)
    assert supervising_coaches(rows[2], SOLO, supervision) == ("c3",)
    assert [(w.kind, w.student_id) for w in supervision.warnings] == [(INFERRED_COACH, "s2")]


def test_invalid_recorded_coach_is_a_not_supervising_warning() -> None:
    rows = [
        Assignment("s1", "t1", 1, 0, coach_id="c3"),
        Assignment("s2", "t2", 1, 0, coach_id="c1"),
    ]
    supervision = resolve_supervision(rows, [CO, SOLO])
    assert [(w.kind, w.recorded_coach_id, w.resolved_coach_id) for w in supervision.warnings] == [
        (NOT_SUPERVISING, "c3", "c1"),
        (NOT_SUPERVISING, "c1", "c3"),
    ]


def test_unknown_topics_are_skipped_and_loads_count_one_coach_each() -> None:
    rows = [
        Assignment("s1", "t1", 1, 0),
        Assignment("s2", "t1", 1, 0),
        Assignment("s3", "ghost", 1, 0),
    ]
    assert coach_loads(rows, [CO], {"c1": 1, "c2": 5}) == {"c1": 1, "c2": 1}
