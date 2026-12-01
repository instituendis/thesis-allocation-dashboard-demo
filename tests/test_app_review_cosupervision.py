from __future__ import annotations

from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from streamlit.testing.v1 import AppTest

from thesis_allocation.app import session as sess
from thesis_allocation.app.session import DashboardState, RunRecord
from thesis_allocation.engine.entities import Assignment
from thesis_allocation.engine.metrics import compute_metrics
from thesis_allocation.io.allocation_ods import (
    DASHBOARD_SHEET,
    STUDENTS_SHEET,
    TOPICS_SHEET,
    write_allocation_ods_bytes,
)
from thesis_allocation.io.ods import OdsCell, OdsSheet, read_ods_rows, write_ods
from thesis_allocation.io.survey_export import student_labels
from thesis_allocation.io.topics import TopicsData

APP_DIR = Path(__file__).resolve().parents[1] / "src" / "thesis_allocation" / "app"
ODS_MIME = "application/vnd.oasis.opendocument.spreadsheet"


def _state(f: SimpleNamespace) -> DashboardState:
    prefs = ("t1", "t2", "t4")
    students = [f.make_student(f"s{i}", prefs) for i in (1, 2, 3, 4)]
    topics = [
        f.make_topic("t1", "c3", capacity=5),
        f.make_topic("t2", ("c1", "c2"), capacity=5),
        f.make_topic("t4", ("c2", "c3"), capacity=5),
    ]
    coaches = [f.make_coach("c1", capacity=1), f.make_coach("c2"), f.make_coach("c3", capacity=5)]
    departments = [f.make_department("d1")]
    assignments = [
        Assignment("s1", "t1", 1, 0),
        Assignment("s2", "t2", 2, 1, coach_id="c2"),
        Assignment("s3", "t1", 1, 0),
        Assignment("s4", "t4", 3, 2, coach_id="c3"),
    ]
    state = DashboardState()
    state.students = students
    state.topics_data = TopicsData(topics=topics, coaches=coaches, departments=departments)
    record = RunRecord(
        id=sess.run_id(),
        label="Hand-built run",
        created=datetime.now().isoformat(timespec="seconds"),
        config=sess.copy_config(state.config),
        assignments=assignments,
        unassigned=[],
        metrics=compute_metrics(students, topics, coaches, departments, assignments),
        objective=0.0,
        status="optimal",
    )
    state.runs.append(record)
    state.active_run = record.id
    return state


def _page(state: DashboardState) -> AppTest:
    at = AppTest.from_file(str(APP_DIR / "pages" / "review.py"), default_timeout=60)
    at.session_state["ta"] = state
    at.run()
    assert not at.exception
    return at


def _edits_by_student(state: DashboardState) -> dict[str, Assignment]:
    assert state.manual_edits is not None
    return {a.student_id: a for a in state.manual_edits}


def _selectbox_keys(at: AppTest) -> list[str]:
    return [w.key for w in at.selectbox]


def test_move_picker_defaults_to_the_coach_with_room_and_records_the_pick(
    factories: SimpleNamespace,
) -> None:
    state = _state(factories)
    at = _page(state)
    at.selectbox(key="ta_review_student").set_value("s1").run()
    at.selectbox(key="ta_review_topic").set_value("t2").run()
    assert not at.exception

    picker = at.selectbox(key="ta_review_move_coach:s1:t2")
    assert picker.options == ["Coach c1", "Coach c2"]
    assert picker.value == "c1"
    assert "supervising: Coach c1." in " ".join(e.value for e in at.caption)

    picker.set_value("c2").run()
    assert not at.exception
    assert "supervising: Coach c2." in " ".join(e.value for e in at.caption)
    at.button(key="ta_review_apply").click().run()
    assert not at.exception
    moved = _edits_by_student(state)["s1"]
    assert (moved.topic_id, moved.coach_id) == ("t2", "c2")


def test_move_without_touching_the_picker_records_the_auto_coach(
    factories: SimpleNamespace,
) -> None:
    state = _state(factories)
    at = _page(state)
    at.selectbox(key="ta_review_student").set_value("s1").run()
    at.selectbox(key="ta_review_topic").set_value("t2").run()
    at.button(key="ta_review_apply").click().run()
    assert not at.exception
    assert _edits_by_student(state)["s1"].coach_id == "c1"


def test_move_to_a_solo_topic_shows_no_picker(factories: SimpleNamespace) -> None:
    state = _state(factories)
    at = _page(state)
    at.selectbox(key="ta_review_student").set_value("s2").run()
    at.selectbox(key="ta_review_topic").set_value("t1").run()
    assert not at.exception
    assert not [k for k in _selectbox_keys(at) if k.startswith("ta_review_move_coach")]
    at.button(key="ta_review_apply").click().run()
    assert _edits_by_student(state)["s2"].coach_id == "c3"


def test_move_pick_over_capacity_warns(factories: SimpleNamespace) -> None:
    state = _state(factories)
    state.runs[0].assignments[2] = Assignment("s3", "t2", 2, 1, coach_id="c1")
    at = _page(state)
    at.selectbox(key="ta_review_student").set_value("s1").run()
    at.selectbox(key="ta_review_topic").set_value("t2").run()
    picker = at.selectbox(key="ta_review_move_coach:s1:t2")
    assert picker.value == "c2"
    picker.set_value("c1").run()
    assert any("Chosen coach Coach c1" in w.value for w in at.warning)


def test_swap_shows_a_picker_per_co_supervised_side_only(factories: SimpleNamespace) -> None:
    state = _state(factories)
    at = _page(state)
    at.radio(key="ta_review_adjust_mode").set_value("Swap").run()
    at.selectbox(key="ta_review_swap_a").set_value("s1").run()
    at.selectbox(key="ta_review_swap_b").set_value("s2").run()
    assert not at.exception
    keys = _selectbox_keys(at)
    assert "ta_review_swap_coach_a:s1:t2" in keys
    assert not [k for k in keys if k.startswith("ta_review_swap_coach_b")]
    picker = at.selectbox(key="ta_review_swap_coach_a:s1:t2")
    assert picker.value == "c1"
    picker.set_value("c2").run()
    assert not at.exception
    at.button(key="ta_review_apply_swap").click().run()
    assert not at.exception
    edits = _edits_by_student(state)
    assert (edits["s1"].topic_id, edits["s1"].coach_id) == ("t2", "c2")
    assert (edits["s2"].topic_id, edits["s2"].coach_id) == ("t1", "c3")


def test_swap_between_two_co_supervised_topics_picks_both_sides(
    factories: SimpleNamespace,
) -> None:
    state = _state(factories)
    at = _page(state)
    at.radio(key="ta_review_adjust_mode").set_value("Swap").run()
    at.selectbox(key="ta_review_swap_a").set_value("s2").run()
    at.selectbox(key="ta_review_swap_b").set_value("s4").run()
    assert not at.exception
    pick_a = at.selectbox(key="ta_review_swap_coach_a:s2:t4")
    pick_b = at.selectbox(key="ta_review_swap_coach_b:s4:t2")
    assert pick_a.value == "c2" and pick_b.value == "c1"
    pick_a.set_value("c3").run()
    at.selectbox(key="ta_review_swap_coach_b:s4:t2").set_value("c2").run()
    assert not at.exception
    at.button(key="ta_review_apply_swap").click().run()
    assert not at.exception
    edits = _edits_by_student(state)
    assert (edits["s2"].topic_id, edits["s2"].coach_id) == ("t4", "c3")
    assert (edits["s4"].topic_id, edits["s4"].coach_id) == ("t2", "c2")


def _hand_edited(src: Path, dest: Path, edits: dict[int, str]) -> None:
    grids = {
        name: read_ods_rows(src, name) for name in (DASHBOARD_SHEET, TOPICS_SHEET, STUDENTS_SHEET)
    }
    for row, value in edits.items():
        grids[DASHBOARD_SHEET][row][2] = value
    write_ods(
        dest,
        [
            OdsSheet(name=name, rows=[[OdsCell(value=cell) for cell in grid] for grid in rows])
            for name, rows in grids.items()
        ],
    )


def test_workbook_coach_that_does_not_supervise_the_topic_is_a_warning(
    factories: SimpleNamespace, tmp_path: Path
) -> None:
    state = _state(factories)
    td = state.topics_data
    assert td is not None and state.students is not None
    record = sess.active_record(state)
    assert record is not None
    src = tmp_path / "export.ods"
    src.write_bytes(
        write_allocation_ods_bytes(
            state.students,
            td.topics,
            td.coaches,
            td.departments,
            record.assignments,
            record.metrics,
            state.config,
        )
    )
    labels = student_labels(state.students)
    rows = read_ods_rows(src, DASHBOARD_SHEET)
    row_of = {
        sid: next(i for i, r in enumerate(rows) if r and r[0] == lab) for sid, lab in labels.items()
    }
    hand = tmp_path / "hand.ods"
    _hand_edited(src, hand, {row_of["s2"]: "c3", row_of["s4"]: ""})

    at = _page(state)
    at = (
        at.file_uploader(key="ta_review_ods")
        .set_value(("hand.ods", hand.read_bytes(), ODS_MIME))
        .run()
    )
    assert not at.exception

    warning_texts = [w.value for w in at.warning]
    assert any("who does not supervise it" in t and "Coach c3" in t for t in warning_texts)
    assert any("ODS warnings (1)" in e.label for e in at.expander)
    assert any("Inferred coaches (1)" in e.label for e in at.expander)
    assert any("Usable, but review the warnings" in t for t in warning_texts)
    assert not any("no coach recorded" in t for t in warning_texts)
