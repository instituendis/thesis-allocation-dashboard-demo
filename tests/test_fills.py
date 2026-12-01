from thesis_allocation.engine.attribution import INFERRED_COACH, NOT_SUPERVISING
from thesis_allocation.engine.entities import (
    UNCONSTRAINED_CAPACITY,
    Assignment,
    Coach,
    Topic,
)
from thesis_allocation.engine.fills import Fill, compute_fills


def test_fill_derived_fields():
    f = Fill(assigned=3, capacity=2, min_capacity=5)
    assert (f.overflow, f.overfilled, f.shortfall) == (1, True, 2)
    assert not f.meets_minimum and not f.within_maximum


def test_fill_unconstrained_never_overflows():
    f = Fill(assigned=99, capacity=UNCONSTRAINED_CAPACITY)
    assert not f.bounded and f.overflow == 0 and not f.overfilled
    assert Fill(1, None).within_maximum


def _coaches(**capacities: int) -> list[Coach]:
    return [Coach(cid, cid, cap) for cid, cap in capacities.items()]


def test_compute_fills_blank_coach_counts_for_exactly_one_supervisor():
    topic = Topic("t1", "T01", "x", ("c1", "c2"), "d1", "", 5)
    row = Assignment("s1", "t1", 1, 0)
    fills = compute_fills([topic], _coaches(c1=5, c2=5), [], [row])
    assert fills.topics["t1"].assigned == 1
    assert (fills.coaches["c1"].assigned, fills.coaches["c2"].assigned) == (1, 0)
    assert [(w.kind, w.student_id, w.resolved_coach_id) for w in fills.warnings] == [
        (INFERRED_COACH, "s1", "c1")
    ]


def test_blank_coaches_take_the_first_coach_with_room_in_coach_order():
    topic = Topic("t1", "T01", "x", ("c1", "c2"), "d1", "", 5)
    rows = [Assignment(f"s{i}", "t1", 1, 0) for i in (1, 2, 3)]
    fills = compute_fills([topic], _coaches(c1=2, c2=5), [], rows)
    assert (fills.coaches["c1"].assigned, fills.coaches["c2"].assigned) == (2, 1)
    assert len(fills.warnings) == 3


def test_explicit_coaches_fix_the_loads_blank_rows_are_resolved_against():
    topic = Topic("t1", "T01", "x", ("c1", "c2"), "d1", "", 5)
    rows = [
        Assignment("s1", "t1", 1, 0),
        Assignment("s2", "t1", 1, 0, coach_id="c1"),
    ]
    fills = compute_fills([topic], _coaches(c1=1, c2=5), [], rows)
    assert (fills.coaches["c1"].assigned, fills.coaches["c2"].assigned) == (1, 1)
    assert [w.student_id for w in fills.warnings] == ["s1"]


def test_blank_coach_falls_back_to_the_first_coach_when_nobody_has_room():
    topic = Topic("t1", "T01", "x", ("c1", "c2"), "d1", "", 5)
    rows = [
        Assignment("s1", "t1", 1, 0, coach_id="c1"),
        Assignment("s2", "t1", 1, 0, coach_id="c2"),
    ]
    rows.append(Assignment("s3", "t1", 1, 0))
    fills = compute_fills([topic], _coaches(c1=1, c2=1), [], rows)
    assert (fills.coaches["c1"].assigned, fills.coaches["c2"].assigned) == (2, 1)


def test_blank_coach_resolution_does_not_depend_on_row_order():
    topic = Topic("t1", "T01", "x", ("c1", "c2"), "d1", "", 5)
    rows = [Assignment(sid, "t1", 1, 0) for sid in ("s3", "s1", "s2")]
    coaches = _coaches(c1=1, c2=1)
    forward = compute_fills([topic], coaches, [], rows)
    backward = compute_fills([topic], coaches, [], list(reversed(rows)))
    assert forward.coaches == backward.coaches
    assert {w.student_id: w.resolved_coach_id for w in forward.warnings} == {
        w.student_id: w.resolved_coach_id for w in backward.warnings
    }
    assert {w.student_id: w.resolved_coach_id for w in forward.warnings} == {
        "s1": "c1",
        "s2": "c2",
        "s3": "c1",
    }


def test_sole_coach_topic_attributes_silently():
    topic = Topic("t1", "T01", "x", ("c1",), "d1", "", 5)
    fills = compute_fills([topic], _coaches(c1=5), [], [Assignment("s1", "t1", 1, 0)])
    assert fills.coaches["c1"].assigned == 1
    assert fills.warnings == ()


def test_recorded_coach_who_does_not_supervise_the_topic_counts_for_nobody_wrong():
    t1 = Topic("t1", "T01", "x", ("c1", "c2"), "d1", "", 5)
    t2 = Topic("t2", "T02", "x", ("c3",), "d1", "", 5)
    rows = [
        Assignment("s1", "t1", 1, 0, coach_id="c3"),
        Assignment("s2", "t2", 1, 0, coach_id="c1"),
        Assignment("s3", "t1", 1, 0, coach_id="ghost"),
    ]
    fills = compute_fills([t1, t2], _coaches(c1=5, c2=5, c3=5), [], rows)
    assert fills.coaches["c3"].assigned == 1
    assert fills.coaches["c1"].assigned + fills.coaches["c2"].assigned == 2
    warned = {
        w.student_id: (w.kind, w.recorded_coach_id, w.resolved_coach_id) for w in fills.warnings
    }
    assert warned == {
        "s1": (NOT_SUPERVISING, "c3", "c1"),
        "s2": (NOT_SUPERVISING, "c1", "c3"),
        "s3": (NOT_SUPERVISING, "ghost", "c1"),
    }
    assert all("does not supervise" in w.message for w in fills.warnings)


def test_metrics_surface_the_attribution_warnings():
    topic = Topic("t1", "T01", "x", ("c1", "c2"), "d1", "", 5)
    fills = compute_fills([topic], _coaches(c1=5, c2=5), [], [Assignment("s1", "t1", 1, 0)])
    assert [w.message for w in fills.warnings] == [
        "Student s1 on co-supervised topic t1 has no recorded coach; counted for coach c1 "
        "(first supervising coach with room)."
    ]
