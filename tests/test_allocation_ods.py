from __future__ import annotations

import re
import zipfile

from conftest import make_assignment, make_metrics, ods_scenario
from odf.opendocument import load
from odf.table import Table

from thesis_allocation.engine.config import AllocationConfig
from thesis_allocation.engine.entities import UNCONSTRAINED_CAPACITY
from thesis_allocation.io.allocation_ods import (
    DASHBOARD_SHEET,
    STUDENTS_SHEET,
    TOPICS_SHEET,
    read_allocation_ods,
    write_allocation_ods,
    write_allocation_ods_bytes,
)
from thesis_allocation.io.allocation_schema import DASHBOARD, STUDENTS, SUMMARY_LABELS, TOPICS
from thesis_allocation.io.ods import OdsCell, OdsSheet, read_ods_rows, write_ods


def test_round_trip_and_layout(tmp_path, small_world):
    world, assignments, metrics = ods_scenario(small_world)
    students, topics, coaches, departments = world
    path = tmp_path / "alloc.ods"
    write_allocation_ods(
        path,
        students,
        topics,
        coaches,
        departments,
        assignments,
        metrics,
        AllocationConfig.default(),
    )

    doc = load(str(path))
    names = [t.getAttribute("name") for t in doc.spreadsheet.getElementsByType(Table)]
    assert names == [DASHBOARD_SHEET, TOPICS_SHEET, STUDENTS_SHEET]

    result = read_allocation_ods(path, students)
    assert result.errors == []
    assert result.warnings == []
    assert result.assignments == assignments

    td = result.topics_data
    assert td is not None
    assert td.errors == []
    assert td.survey_code_map == {"T1": "t1", "T2": "t2", "T3": "t3"}
    assert {c.coach_id: (c.capacity, c.min_capacity, c.target) for c in td.coaches} == {
        "c1": (2, 0, None),
        "c2": (2, 0, None),
    }
    assert {d.department_id: (d.desired_min, d.desired_max, d.target) for d in td.departments} == {
        "d1": (1, 3, None),
        "d2": (0, 2, None),
    }
    t3 = next(t for t in td.topics if t.topic_id == "t3")
    assert t3.title == "=SUM(A1)"
    assert t3.min_capacity == 0 and t3.target is None

    dash = read_ods_rows(path, DASHBOARD_SHEET)
    assert dash[0] == list(DASHBOARD.header)
    assert dash[1] == ["s001_First", "t1", "c1", "d1", "1", "0", "", "", "", "t1", "t2", "t3"]
    assert dash[2] == [
        "s002_First",
        "t1",
        "c1",
        "d1",
        "",
        "200",
        "",
        "TRUE",
        "",
        "t2",
        "t1",
        "t3",
    ]
    assert dash[3] == ["s003_First", *[""] * 8, "t3", "t1", "t2"]

    top = read_ods_rows(path, TOPICS_SHEET)
    assert top[0] == list(TOPICS.header)
    t1_row = top[1]
    assert t1_row[0] == "t1"
    assert t1_row[2] == "Coach c1" and t1_row[3] == "c1"
    assert t1_row[6] == "1"
    assert t1_row[7] == "0"
    assert t1_row[8] == "'-"
    assert t1_row[9] == "2"
    assert t1_row[10] == "0" and t1_row[11] == "'-"
    assert t1_row[15] == "'-"
    assert t1_row[16] == "2"
    assert t1_row[17] == "-1"
    assert t1_row[18] == "OVER"
    t3_row = top[3]
    assert t3_row[5] == "'=SUM(A1)"
    total_row = top[4]
    assert total_row[0] == SUMMARY_LABELS["total"]
    assert total_row[16] == "2" and total_row[17] == "1"
    dept_keys = ("department", "department_min", "department_max", "department_target")
    assert top[5] == [SUMMARY_LABELS[key] for key in (*dept_keys, "allocated")]
    assert top[6] == ["d1", "1", "3", "'-", "2"]
    assert top[7] == ["d2", "0", "2", "'-", "0"]

    studs = read_ods_rows(path, STUDENTS_SHEET)
    assert studs[0][:26] == list(STUDENTS.header)
    assert studs[0][26] == SUMMARY_LABELS["stats"]
    assert studs[0][27:] == ["1st: 1", "2nd: 0", "3rd: 0", "4th: 0", "5th: 0", "unranked: 1"]
    s1_row = studs[1]
    assert s1_row[10] == "Topic t1"
    assert s1_row[11] == "t1"
    assert s1_row[17] == "1"
    assert studs[2][9] == "'-; DROP TABLE students"
    s3_row = studs[3]
    assert s3_row[4] == "'=SUM(A1)"
    assert s3_row[10] == "UNASSIGNED"

    with zipfile.ZipFile(path) as zf:
        content = zf.read("content.xml").decode("utf-8")
    assert "table:formula" in content
    assert f"of:=COUNTIF([$'{DASHBOARD_SHEET}'.$B$2:.$B$3];[.A2])" in content
    assert "of:=SUMIF([.M2:.M4];[.A8];[.Q2:.Q4])" in content
    assert 'of:=IF([.G2]="-";"";IF([.Q2]&gt;[.G2];"OVER";""))' in content
    assert "#FFE0E0" in content


def test_bytes_variant_matches_file_content(tmp_path, small_world):
    world, assignments, metrics = ods_scenario(small_world)
    students, topics, coaches, departments = world
    file_path = tmp_path / "from-file.ods"
    write_allocation_ods(
        file_path,
        students,
        topics,
        coaches,
        departments,
        assignments,
        metrics,
        AllocationConfig.default(),
    )
    payload = write_allocation_ods_bytes(
        students,
        topics,
        coaches,
        departments,
        assignments,
        metrics,
        AllocationConfig.default(),
    )
    assert payload[:2] == b"PK"

    bytes_path = tmp_path / "from-bytes.ods"
    bytes_path.write_bytes(payload)
    with zipfile.ZipFile(file_path) as zf_file, zipfile.ZipFile(bytes_path) as zf_bytes:
        assert zf_file.read("content.xml") == zf_bytes.read("content.xml")
        assert zf_file.read("mimetype") == zf_bytes.read("mimetype")

    result = read_allocation_ods(bytes_path, students)
    assert result.errors == []
    assert result.assignments == assignments


def test_missing_sheets_report_errors(tmp_path):
    path = tmp_path / "wrong.ods"
    write_ods(path, [OdsSheet(name="Sheet1", rows=[[OdsCell(value="x")]])])

    result = read_allocation_ods(path)

    assert len(result.errors) == 3
    assert result.assignments == []
    assert result.topics_data is None


def test_unreadable_file_single_error(tmp_path):
    path = tmp_path / "garbage.ods"
    path.write_text("this is not a zip archive")

    result = read_allocation_ods(path)

    assert len(result.errors) == 1
    assert "not a readable ODS file" in result.errors[0]
    assert result.assignments == []
    assert result.topics_data is None


def test_countif_range_counts_every_assignment_row_past_row_1000(tmp_path, factories) -> None:
    n_students = 1200
    students = [factories.make_student(f"s{i:04d}", ("t1",)) for i in range(n_students)]
    topics = [factories.make_topic("t1", "c1", "d1", capacity=UNCONSTRAINED_CAPACITY)]
    coaches = [factories.make_coach("c1", capacity=UNCONSTRAINED_CAPACITY)]
    departments = [factories.make_department("d1")]
    assignments = [
        make_assignment(
            student_id=student.student_id,
            topic_id="t1",
            preference_rank=1,
            effective_cost=0,
            coach_id="c1",
        )
        for student in students
    ]
    path = tmp_path / "big.ods"
    write_allocation_ods(
        path,
        students,
        topics,
        coaches,
        departments,
        assignments,
        make_metrics({"1": n_students}),
        AllocationConfig.default(),
    )

    with zipfile.ZipFile(path) as zf:
        content = zf.read("content.xml").decode("utf-8")
    match = re.search(
        rf"of:=COUNTIF\(\[\$'{re.escape(DASHBOARD_SHEET)}'\.\$B\$2:\.\$B\$(\d+)\];", content
    )
    assert match is not None
    last_row = int(match.group(1))
    assert last_row == n_students + 1

    dash = read_ods_rows(path, DASHBOARD_SHEET)
    topic_col = DASHBOARD.index("assigned_topic")
    counted = sum(1 for row in dash[1:last_row] if row[topic_col] == "t1")
    assert counted == n_students
    top = read_ods_rows(path, TOPICS_SHEET)
    assert top[1][TOPICS.index("allocated")] == str(n_students)
