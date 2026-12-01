from __future__ import annotations

from conftest import make_assignment, make_metrics, ods_scenario

from thesis_allocation.engine.config import AllocationConfig
from thesis_allocation.io.allocation_ods import (
    DASHBOARD_SHEET,
    STUDENTS_SHEET,
    TOPICS_SHEET,
    read_allocation_ods,
    write_allocation_ods,
)
from thesis_allocation.io.ods import OdsCell, OdsSheet, read_ods_rows, write_ods
from thesis_allocation.io.survey_export import survey_export_rows


def test_student_adjustment_columns_prefilled_and_read_back(tmp_path, small_world):
    from thesis_allocation.io import allocation_ods as ao

    (students, topics, coaches, departments), assignments, _ = ods_scenario(small_world)
    path = tmp_path / "alloc.ods"
    ao.write_allocation_ods(
        path, students, topics, coaches, departments, assignments, make_metrics({"1": 1}), None
    )
    assert not [r for r in ao.read_allocation_ods(path).adjustments.rows if r[1] == "tier"]

    grid = read_ods_rows(path, STUDENTS_SHEET)
    grid[1] = row = grid[1] + [""] * 30
    base = ao._STUDENTS_BASE_WIDTH
    assert row[base] and row[base + 1 : base + 3] == ["1", "2"]
    row[base + 2] = "1"
    row[base + 6] = "t2"
    row[base + 7] = "t3; t4"
    rows = ao._parse_student_adjustments(grid).rows
    sid = row[base]
    pref = row[12:14]
    assert (sid, "tier", pref[1], "1") in rows
    assert (sid, "forced", "t2", None) in rows
    assert {(r[1], r[2]) for r in rows if r[1] == "banned"} == {("banned", "t3"), ("banned", "t4")}


def test_dashboard_student_cells_are_survey_export_labels(tmp_path, factories):
    from thesis_allocation.io import allocation_ods as ao

    f = factories
    students = [
        f.make_student("12345", ("t1",), first_name="Alice", student_number="12345"),
        f.make_student("R_X", ("t1",), first_name="Bo"),
    ]
    topics = [f.make_topic("t1", "c1", "d1", capacity=2)]
    assignments = [
        make_assignment(student_id="12345", topic_id="t1", preference_rank=1, effective_cost=0),
        make_assignment(student_id="R_X", topic_id="t1", preference_rank=2, effective_cost=1),
    ]
    path = tmp_path / "labels.ods"
    write_allocation_ods(
        path,
        students,
        topics,
        [f.make_coach("c1", capacity=2)],
        [f.make_department("d1")],
        assignments,
        make_metrics({"1": 1, "2": 1}),
        AllocationConfig.default(),
    )

    dash = read_ods_rows(path, DASHBOARD_SHEET)
    survey = survey_export_rows(students)
    assert dash[1][0] == survey[0][2] == "s001_Alice"
    assert dash[2][0] == survey[1][2] == "s002_Bo"

    resolved = read_allocation_ods(path, students)
    assert resolved.warnings == []
    assert [a.student_id for a in resolved.assignments] == ["12345", "R_X"]

    assert [a.student_id for a in read_allocation_ods(path).assignments] == [
        "s001_Alice",
        "s002_Bo",
    ]

    grid = [dash[0], ["s001_Alice", "t1"], ["12345", "t1"], ["s009_Nobody", "t1"]]
    report = ao.RoundTripData()
    ao._parse_dashboard_rows(grid, report, ao._label_lookup(students))
    assert [a.student_id for a in report.assignments] == ["12345", "12345", "s009_Nobody"]
    assert len(report.warnings) == 1 and "s009_Nobody" in report.warnings[0]


def test_retyped_numeric_student_cells_resolve_canonically(tmp_path, factories) -> None:
    from thesis_allocation.io import allocation_ods as ao

    f = factories
    students = [
        f.make_student("042", ("t1",), first_name="Alice", student_number="042"),
        f.make_student("007", ("t1",), first_name="Bo", student_number="007"),
    ]
    topics = [f.make_topic("t1", "c1", "d1", capacity=2)]
    assignments = [
        make_assignment(
            student_id="007", topic_id="t1", preference_rank=2, effective_cost=1, coach_id="c1"
        ),
        make_assignment(
            student_id="042", topic_id="t1", preference_rank=1, effective_cost=0, coach_id="c1"
        ),
    ]
    path = tmp_path / "retyped.ods"
    write_allocation_ods(
        path,
        students,
        topics,
        [f.make_coach("c1", capacity=2)],
        [f.make_department("d1")],
        assignments,
        make_metrics({"1": 1, "2": 1}),
        AllocationConfig.default(),
    )
    dash = read_ods_rows(path, DASHBOARD_SHEET)
    assert dash[1][0] == "s001_Bo" and dash[2][0] == "s002_Alice"

    hand_path = tmp_path / "retyped-hand.ods"
    write_ods(
        hand_path,
        [
            OdsSheet(
                name=DASHBOARD_SHEET,
                rows=[
                    [OdsCell(value=cell) for cell in dash[0]],
                    [OdsCell(value="7.0")] + [OdsCell(value=cell) for cell in dash[1][1:]],
                    [OdsCell(value=42)] + [OdsCell(value=cell) for cell in dash[2][1:]],
                ],
            ),
            *(
                OdsSheet(name=name, rows=[[OdsCell(value=cell) for cell in row] for row in grid])
                for name, grid in (
                    (name_, read_ods_rows(path, name_)) for name_ in (TOPICS_SHEET, STUDENTS_SHEET)
                )
            ),
        ],
    )
    resolved = read_allocation_ods(hand_path, students)
    assert resolved.errors == []
    assert resolved.warnings == []
    assert [a.student_id for a in resolved.assignments] == ["007", "042"]

    report = ao.RoundTripData()
    ao._parse_dashboard_rows(
        [["student", "assigned_topic"], ["999", "t1"]],
        report,
        ao._label_lookup(students),
    )
    assert [a.student_id for a in report.assignments] == ["999"]
    assert len(report.warnings) == 1 and "999" in report.warnings[0]
