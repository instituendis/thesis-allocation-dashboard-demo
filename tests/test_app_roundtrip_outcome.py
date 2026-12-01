from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest

from thesis_allocation.app.attribution_notes import attribution_note
from thesis_allocation.app.roundtrip_outcome import RoundTripOutcome, evaluate_roundtrip
from thesis_allocation.engine.attribution import INFERRED_COACH, NOT_SUPERVISING, AttributionWarning
from thesis_allocation.engine.config import AllocationConfig
from thesis_allocation.engine.entities import Assignment, Student
from thesis_allocation.io.allocation_ods import RoundTripData
from thesis_allocation.io.overrides import OverridesData
from thesis_allocation.io.topics import TopicsData

NAMES = {"c1": "Ann", "c2": "Bob"}


def _world(f: SimpleNamespace) -> tuple[list[Student], TopicsData]:
    students = [f.make_student(f"s{i}", ("t1", "t2")) for i in (1, 2, 3)]
    td = TopicsData(
        topics=[
            f.make_topic("t1", "c1", capacity=2),
            f.make_topic("t2", ("c1", "c2"), capacity=2),
        ],
        coaches=[f.make_coach("c1", capacity=2), f.make_coach("c2", capacity=2)],
        departments=[f.make_department("d1")],
    )
    return students, td


def _run(
    students: list[Student],
    td: TopicsData,
    *,
    shown: list[Assignment],
    recovered: list[Assignment],
    topics_data: TopicsData | None = None,
    errors: list[str] | None = None,
) -> RoundTripOutcome:
    costs = AllocationConfig().costs
    round_trip = RoundTripData(
        assignments=recovered,
        topics_data=topics_data,
        adjustments=OverridesData(),
        errors=errors or [],
    )
    return evaluate_roundtrip(
        students=students,
        td=td,
        coach_names=NAMES,
        shown=shown,
        active_costs=costs,
        costs=costs,
        round_trip=round_trip,
        topics_header=[],
    )


def test_unchanged_workbook_has_no_changes_and_only_the_unassigned_warning(
    factories: SimpleNamespace,
) -> None:
    students, td = _world(factories)
    rows = [
        Assignment("s1", "t1", 1, 0, coach_id="c1"),
        Assignment("s2", "t2", 1, 0, coach_id="c2"),
    ]
    outcome = _run(students, td, shown=rows, recovered=list(rows))

    assert not outcome.has_changes
    assert outcome.moves.is_empty
    assert outcome.blockers == ()
    assert outcome.warnings == ("1 student(s) unassigned in the uploaded workbook.",)
    assert outcome.edited_metrics is not None
    assert outcome.capacities_note is None


def test_moves_against_the_shown_allocation_are_counted(factories: SimpleNamespace) -> None:
    students, td = _world(factories)
    shown = [Assignment("s1", "t1", 1, 0, coach_id="c1")]
    recovered = [Assignment("s1", "t2", 2, 1, coach_id="c2")]
    outcome = _run(students, td, shown=shown, recovered=recovered)

    assert outcome.has_changes
    assert len(outcome.moves.moves) == 1
    assert outcome.sheet_changes == 1
    assert len(outcome.move_rows) == 1
    assert outcome.move_rows[0]["Move"] == "T1 → T2"


def test_wrong_coach_is_a_note_and_a_warning(factories: SimpleNamespace) -> None:
    students, td = _world(factories)
    recovered = [Assignment("s1", "t1", 1, 0, coach_id="c2")]
    outcome = _run(students, td, shown=list(recovered), recovered=recovered)

    assert len(outcome.wrong_coach_notes) == 1
    assert "does not supervise it" in outcome.wrong_coach_notes[0]
    assert outcome.wrong_coach_notes[0] in outcome.warnings
    assert outcome.ods_warnings == outcome.wrong_coach_notes


def test_workbook_tone_wording_names_the_workbook() -> None:
    wrong = AttributionWarning(NOT_SUPERVISING, "s4", "t1", "c2", "c1")
    inferred = AttributionWarning(INFERRED_COACH, "s3", "t2", None, "c1")
    names = {"c1": "Ann", "c2": "Bob"}
    students = {"s4": "Dee", "s3": "Cy"}
    topics = {"t1": "T1", "t2": "T2"}
    assert attribution_note(
        wrong, coach_names=names, student_names=students, topic_labels=topics, tone="workbook"
    ) == (
        "Dee: the workbook records coach Bob on T1, who does not supervise it — "
        "treated as a blank coach, counted for Ann."
    )
    assert attribution_note(
        inferred, coach_names=names, student_names=students, topic_labels=topics, tone="workbook"
    ) == ("Cy on T2: no coach recorded — counted for Ann (first supervising coach with room).")


def test_inferred_coach_is_informational_only(factories: SimpleNamespace) -> None:
    students, td = _world(factories)
    recovered = [Assignment("s1", "t2", 1, 0)]
    outcome = _run(students, td, shown=list(recovered), recovered=recovered)

    assert len(outcome.inferred_coach_notes) == 1
    assert outcome.wrong_coach_notes == ()
    assert not any("no coach recorded" in w for w in outcome.warnings)


def test_overfilled_topic_and_unknown_student_are_warnings(factories: SimpleNamespace) -> None:
    students, td = _world(factories)
    recovered = [
        Assignment("s1", "t1", 1, 0, coach_id="c1"),
        Assignment("s2", "t1", 1, 0, coach_id="c1"),
        Assignment("s3", "t1", 1, 0, coach_id="c1"),
        Assignment("ghost", "t2", 1, 0, coach_id="c2"),
    ]
    small_t1 = dataclasses.replace(td.topics[0], capacity=1)
    td_small = dataclasses.replace(td, topics=[small_t1, td.topics[1]])
    outcome = _run(students, td_small, shown=[], recovered=recovered)

    assert "Topic **T1** overfilled: 3 assigned, capacity 1." in outcome.warnings
    assert outcome.warnings[-1] == "Unknown student id in workbook: ghost."


def test_workbook_capacities_win_for_the_validation(factories: SimpleNamespace) -> None:
    students, td = _world(factories)
    workbook_coaches = [
        factories.make_coach("c1", capacity=1),
        factories.make_coach("c2", capacity=2),
    ]
    workbook_td = TopicsData(topics=td.topics, coaches=workbook_coaches, departments=td.departments)
    recovered = [
        Assignment("s1", "t1", 1, 0, coach_id="c1"),
        Assignment("s2", "t1", 1, 0, coach_id="c1"),
    ]
    outcome = _run(
        students, td, shown=list(recovered), recovered=recovered, topics_data=workbook_td
    )

    assert outcome.capacities_note is not None
    assert "Ann: workbook max 1" in outcome.capacities_note
    assert "Coach **Ann** over capacity: 2 assigned, capacity 1." in outcome.warnings
    assert td.coaches[0].capacity == 2


def test_read_errors_block_the_verdict(factories: SimpleNamespace) -> None:
    students, td = _world(factories)
    recovered = [Assignment("s1", "t1", 1, 0, coach_id="c1")]
    outcome = _run(students, td, shown=list(recovered), recovered=recovered, errors=["bad sheet"])

    assert outcome.blockers == ("bad sheet",)


def test_no_recovered_assignments_gives_no_metrics(factories: SimpleNamespace) -> None:
    students, td = _world(factories)
    outcome = _run(students, td, shown=[], recovered=[])

    assert outcome.edited_metrics is None
    assert outcome.warnings == ()
    assert outcome.recovered == ()


def test_outcome_is_frozen(factories: SimpleNamespace) -> None:
    students, td = _world(factories)
    outcome = _run(students, td, shown=[], recovered=[])
    with pytest.raises(dataclasses.FrozenInstanceError):
        outcome.has_changes = True  # type: ignore[misc]
