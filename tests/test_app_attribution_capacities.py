from __future__ import annotations

from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from streamlit.testing.v1 import AppTest

from thesis_allocation.app import session as sess
from thesis_allocation.app.attribution_notes import attribution_note
from thesis_allocation.app.session import DashboardState, RunRecord
from thesis_allocation.app.workbook_capacities import (
    has_cosupervisor_column,
    merge_note,
    merge_workbook_coaches,
)
from thesis_allocation.engine.attribution import (
    INFERRED_COACH,
    NOT_SUPERVISING,
    AttributionWarning,
)
from thesis_allocation.engine.entities import UNCONSTRAINED_CAPACITY, Assignment
from thesis_allocation.engine.metrics import compute_metrics
from thesis_allocation.io.allocation_ods import (
    DASHBOARD_SHEET,
    STUDENTS_SHEET,
    TOPICS_SHEET,
    read_allocation_ods,
    write_allocation_ods_bytes,
)
from thesis_allocation.io.ods import OdsCell, OdsSheet, read_ods_rows, write_ods
from thesis_allocation.io.topics import TopicsData

APP_DIR = Path(__file__).resolve().parents[1] / "src" / "thesis_allocation" / "app"
ODS_MIME = "application/vnd.oasis.opendocument.spreadsheet"
NAMES = {"c1": "Ann", "c2": "Bob", "c3": "Cy"}


def _state(f: SimpleNamespace, assignments: list[Assignment]) -> DashboardState:
    prefs = ("t1", "t2", "t4")
    students = [f.make_student(f"s{i}", prefs) for i in (1, 2, 3, 4)]
    topics = [
        f.make_topic("t1", "c3", capacity=5),
        f.make_topic("t2", ("c1", "c2"), capacity=5),
        f.make_topic("t4", ("c2", "c3"), capacity=5),
    ]
    coaches = [
        f.make_coach("c1", capacity=1),
        f.make_coach("c2"),
        f.make_coach("c3", capacity=5),
    ]
    departments = [f.make_department("d1")]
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


def _clean() -> list[Assignment]:
    return [
        Assignment("s1", "t1", 1, 0),
        Assignment("s2", "t2", 2, 1, coach_id="c2"),
        Assignment("s3", "t1", 1, 0),
        Assignment("s4", "t4", 3, 2, coach_id="c3"),
    ]


def _with_problems() -> list[Assignment]:
    return [
        Assignment("s1", "t1", 1, 0),
        Assignment("s2", "t2", 2, 1, coach_id="c2"),
        Assignment("s3", "t2", 2, 1),
        Assignment("s4", "t4", 3, 2, coach_id="c1"),
    ]


def _page(name: str, state: DashboardState) -> AppTest:
    at = AppTest.from_file(str(APP_DIR / "pages" / f"{name}.py"), default_timeout=60)
    at.session_state["ta"] = state
    at.run()
    assert not at.exception
    return at


def _attribution_expanders(at: AppTest) -> list[str]:
    return [e.label for e in at.expander if "Coach attribution warnings" in e.label]


def test_attribution_note_names_student_topic_and_coaches() -> None:
    wrong = AttributionWarning(NOT_SUPERVISING, "s4", "t4", "c1", "c2")
    text = attribution_note(
        wrong, coach_names=NAMES, student_names={"s4": "Dee"}, topic_labels={"t4": "T4"}
    )
    assert text == "Dee on T4: recorded coach Ann does not supervise this topic — counted for Bob."
    inferred = AttributionWarning(INFERRED_COACH, "s9", "t2", None, None)
    text = attribution_note(inferred, coach_names=NAMES, student_names={}, topic_labels={})
    assert text.startswith("s9 on co-supervised t2: no coach recorded — counted for no coach")


def test_analysis_lists_attribution_warnings(factories: SimpleNamespace) -> None:
    at = _page("analysis", _state(factories, _with_problems()))
    assert _attribution_expanders(at) == ["⚠️ Coach attribution warnings (2)"]
    warnings = [w.value for w in at.warning]
    assert any("(s4) on " in t and "Coach c1 does not supervise" in t for t in warnings)
    captions = " ".join(c.value for c in at.caption)
    assert "no coach recorded — counted for Coach c1" in captions


def test_analysis_shows_nothing_without_warnings(factories: SimpleNamespace) -> None:
    at = _page("analysis", _state(factories, _clean()))
    assert _attribution_expanders(at) == []


def test_export_lists_attribution_warnings(factories: SimpleNamespace) -> None:
    at = _page("export", _state(factories, _with_problems()))
    assert _attribution_expanders(at) == ["⚠️ Coach attribution warnings (2)"]
    assert any("does not supervise this topic" in w.value for w in at.warning)


def test_export_shows_nothing_without_warnings(factories: SimpleNamespace) -> None:
    at = _page("export", _state(factories, _clean()))
    assert _attribution_expanders(at) == []


def test_merge_workbook_values_win_and_report_differences(factories: SimpleNamespace) -> None:
    session = [factories.make_coach("c1", capacity=1), factories.make_coach("c3", capacity=5)]
    workbook = [
        factories.make_coach("c3", name="Workbook name", capacity=2, min_capacity=1, target=2),
        factories.make_coach("c1", capacity=1),
        factories.make_coach("c9", name="Nine", capacity=4),
    ]
    topics = [factories.make_topic("t1", "c3"), factories.make_topic("t2", ("c1", "c9"))]
    merged = merge_workbook_coaches(session, workbook, topics)

    assert [c.coach_id for c in merged.coaches] == ["c1", "c3", "c9"]
    c3 = merged.coaches[1]
    assert (c3.name, c3.capacity, c3.min_capacity, c3.target) == ("Coach c3", 2, 1, 2)
    assert [(d.coach_id, d.session, d.workbook) for d in merged.differences] == [
        ("c3", (5, 0, None), (2, 1, 2))
    ]
    assert merged.added == ("c9",)
    assert merged.capacities() == {"c1": 1, "c3": 2, "c9": 4}
    note = merge_note(merged, {"c3": "Cy"})
    assert note is not None
    assert "Cy: workbook max 2 / min 1 / target 2 used (session max 5 / min 0 / target —)" in note
    assert "Nine: only in the workbook, max 4 / min 0 / target — used" in note


def test_merge_without_workbook_or_changes_keeps_the_session(factories: SimpleNamespace) -> None:
    session = [factories.make_coach("c1", capacity=1)]
    assert merge_workbook_coaches(session, None).coaches == session
    same = merge_workbook_coaches(session, [factories.make_coach("c1", capacity=1)])
    assert not same.changed and same.coaches == session
    assert merge_note(same, {}) is None


def test_merge_ignores_cosupervisor_placeholders_of_older_workbooks(
    factories: SimpleNamespace,
) -> None:
    session = [factories.make_coach("c1", capacity=1), factories.make_coach("c3", capacity=5)]
    workbook = [
        factories.make_coach("c1", capacity=UNCONSTRAINED_CAPACITY),
        factories.make_coach("c3", capacity=2),
    ]
    topics = [factories.make_topic("t1", "c3"), factories.make_topic("t2", ("c1", "c3"))]
    merged = merge_workbook_coaches(session, workbook, topics, cosupervisor_column=False)
    assert merged.capacities() == {"c1": 1, "c3": 2}
    assert [d.coach_id for d in merged.differences] == ["c3"]
    newer = merge_workbook_coaches(session, workbook, topics, cosupervisor_column=True)
    assert newer.capacities()["c1"] == UNCONSTRAINED_CAPACITY


def test_has_cosupervisor_column() -> None:
    assert has_cosupervisor_column(["Topic id", " cosupervisor capacities "])
    assert not has_cosupervisor_column(["Topic id", "Remaining capacity"])


def _export(state: DashboardState, dest: Path) -> None:
    td = state.topics_data
    record = sess.active_record(state)
    assert td is not None and state.students is not None and record is not None
    dest.write_bytes(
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


def _with_topics_edits(src: Path, dest: Path, edits: dict[tuple[str, int], str]) -> None:
    grids = {
        name: read_ods_rows(src, name) for name in (DASHBOARD_SHEET, TOPICS_SHEET, STUDENTS_SHEET)
    }
    for row in grids[TOPICS_SHEET]:
        for (topic_id, col), value in edits.items():
            if row and row[0] == topic_id:
                row[col] = value
    write_ods(
        dest,
        [
            OdsSheet(name=name, rows=[[OdsCell(value=cell) for cell in grid] for grid in rows])
            for name, rows in grids.items()
        ],
    )


def _upload(at: AppTest, path: Path) -> AppTest:
    at = (
        at.file_uploader(key="ta_review_ods")
        .set_value((path.name, path.read_bytes(), ODS_MIME))
        .run()
    )
    assert not at.exception
    return at


def test_review_validates_with_the_workbook_coach_capacities(
    factories: SimpleNamespace, tmp_path: Path
) -> None:
    state = _state(factories, _clean())
    src, hand = tmp_path / "export.ods", tmp_path / "hand.ods"
    _export(state, src)
    _with_topics_edits(src, hand, {("t1", 9): "1"})
    recovered = read_allocation_ods(hand).topics_data
    assert recovered is not None
    assert {c.coach_id: c.capacity for c in recovered.coaches}["c3"] == 1

    at = _upload(_page("review", state), hand)
    infos = [i.value for i in at.info]
    assert any(
        "Coach c3: workbook max 1 / min 0 / target — used (session max 5" in t for t in infos
    )
    assert any(
        "Coach **Coach c3** over capacity: 3 assigned, capacity 1" in w.value for w in at.warning
    )
    assert state.topics_data is not None
    assert {c.coach_id: c.capacity for c in state.topics_data.coaches}["c3"] == 5


def test_review_reupload_with_matching_capacities_shows_no_note(
    factories: SimpleNamespace, tmp_path: Path
) -> None:
    state = _state(factories, _clean())
    src = tmp_path / "export.ods"
    _export(state, src)
    at = _upload(_page("review", state), src)
    assert not [i.value for i in at.info if "coach capacities differ" in i.value]
    assert any("Valid:" in s.value for s in at.success)


def test_review_uses_the_cosupervisor_column(factories: SimpleNamespace, tmp_path: Path) -> None:
    state = _state(factories, [*_clean()[:3], Assignment("s4", "t2", 2, 1, coach_id="c1")])
    src, hand = tmp_path / "export.ods", tmp_path / "hand.ods"
    _export(state, src)
    rows = read_ods_rows(src, TOPICS_SHEET)
    col = [c.strip() for c in rows[0]].index("cosupervisor capacities")
    t2_cell = next(r[col] for r in rows if r and r[0] == "t2")
    assert "c1=1/0/-" in t2_cell
    _with_topics_edits(src, hand, {("t2", col): t2_cell.replace("c1=1/0/-", "c1=4/0/-")})

    at = _upload(_page("review", state), hand)
    assert any(
        "Coach c1: workbook max 4 / min 0 / target — used (session max 1" in i.value
        for i in at.info
    )
