from __future__ import annotations

from conftest import make_assignment, make_metrics

from thesis_allocation.engine.config import AllocationConfig
from thesis_allocation.engine.entities import UNCONSTRAINED_CAPACITY
from thesis_allocation.io.allocation_ods import (
    DASHBOARD_SHEET,
    STUDENTS_SHEET,
    TOPICS_SHEET,
    read_allocation_ods,
    write_allocation_ods,
)
from thesis_allocation.io.ods import OdsCell, OdsSheet, read_ods_rows, write_ods


def test_round_trip_capacity_triplets_and_cosupervision(tmp_path, factories) -> None:
    f = factories
    topics = [
        f.make_topic(
            "t1", ("c1", "c2"), "d1", capacity=UNCONSTRAINED_CAPACITY, min_capacity=2, target=3
        ),
        f.make_topic("t2", "c1", "d1", capacity=1),
        f.make_topic("t3", "c2", "d2", capacity=2, target=1),
    ]
    coaches = [
        f.make_coach("c1", capacity=UNCONSTRAINED_CAPACITY, min_capacity=1, target=4),
        f.make_coach("c2", capacity=5),
    ]
    departments = [
        f.make_department("d1", desired_min=1, desired_max=3, target=5),
        f.make_department("d2", desired_min=0, desired_max=None),
    ]
    students = [f.make_student("s1", ("t1",))]
    assignments = [
        make_assignment(
            student_id="s1", topic_id="t1", preference_rank=1, effective_cost=0, coach_id="c2"
        ),
    ]
    path = tmp_path / "triplets.ods"
    write_allocation_ods(
        path,
        students,
        topics,
        coaches,
        departments,
        assignments,
        make_metrics({"1": 1, "2": 0, "3": 0, "4": 0, "5": 0, "unranked": 0}),
        AllocationConfig.default(),
    )

    result = read_allocation_ods(path, students)
    assert result.errors == []
    assert result.warnings == []
    assert result.assignments == assignments

    td = result.topics_data
    assert td is not None
    by_topic = {t.topic_id: t for t in td.topics}
    assert by_topic["t1"].coach_ids == ("c1", "c2")
    assert by_topic["t1"].capacity == UNCONSTRAINED_CAPACITY
    assert by_topic["t1"].min_capacity == 2
    assert by_topic["t1"].target == 3
    assert by_topic["t2"].target is None and by_topic["t3"].target == 1

    by_coach = {c.coach_id: c for c in td.coaches}
    assert by_coach["c1"].capacity == UNCONSTRAINED_CAPACITY
    assert by_coach["c1"].min_capacity == 1 and by_coach["c1"].target == 4
    assert by_coach["c2"].capacity == 5 and by_coach["c2"].target is None

    by_dept = {d.department_id: d for d in td.departments}
    assert by_dept["d1"].target == 5 and by_dept["d2"].target is None

    top = read_ods_rows(path, TOPICS_SHEET)
    assert top[1][2] == "Coach c1, Coach c2" and top[1][3] == "c1, c2"
    assert top[1][6] == "'-"
    assert top[1][9] == "'-" and top[1][10] == "'-" and top[1][11] == "'-"
    assert top[2][9] == "'-" and top[2][10] == "1" and top[2][11] == "4"


def _write_cosupervised_world(path, f):
    topics = [
        f.make_topic("t1", ("c1", "c2", "c3"), "d1", capacity=4),
        f.make_topic("t2", "c1", "d1", capacity=2),
        f.make_topic("t3", ("c2", "c3"), "d1", capacity=3),
    ]
    coaches = [
        f.make_coach("c1", capacity=6, min_capacity=1, target=3),
        f.make_coach("c2", capacity=7, min_capacity=2, target=4),
        f.make_coach("c3", capacity=UNCONSTRAINED_CAPACITY, min_capacity=1, target=None),
    ]
    departments = [f.make_department("d1", desired_min=0, desired_max=None)]
    students = [f.make_student("s1", ("t1",))]
    assignments = [
        make_assignment(
            student_id="s1", topic_id="t1", preference_rank=1, effective_cost=0, coach_id="c2"
        ),
    ]
    write_allocation_ods(
        path,
        students,
        topics,
        coaches,
        departments,
        assignments,
        make_metrics({"1": 1, "2": 0, "3": 0, "4": 0, "5": 0, "unranked": 0}),
        AllocationConfig.default(),
    )
    return students, coaches


def test_round_trip_keeps_cosupervisor_only_coach_capacities(tmp_path, factories) -> None:
    path = tmp_path / "cosup.ods"
    students, coaches = _write_cosupervised_world(path, factories)

    result = read_allocation_ods(path, students)

    assert result.errors == []
    assert result.warnings == []
    td = result.topics_data
    assert td is not None
    by_coach = {c.coach_id: c for c in td.coaches}
    for original in coaches:
        got = by_coach[original.coach_id]
        assert (got.capacity, got.min_capacity, got.target) == (
            original.capacity,
            original.min_capacity,
            original.target,
        )

    top = read_ods_rows(path, TOPICS_SHEET)
    assert top[0][19] == "cosupervisor capacities"
    assert top[1][19] == "c2=7/2/4; c3=-/1/-"
    assert all(len(row) <= 19 for row in top[2:])


def test_cosupervisor_cell_only_attributes_coaches_on_the_row(tmp_path, factories) -> None:
    path = tmp_path / "cosup_bad.ods"
    students, _ = _write_cosupervised_world(path, factories)
    sheets = [
        OdsSheet(
            name=name,
            rows=[[OdsCell(value=c) for c in row] for row in read_ods_rows(path, name)],
        )
        for name in (DASHBOARD_SHEET, TOPICS_SHEET, STUDENTS_SHEET)
    ]
    sheets[1].rows[1][19] = OdsCell(value="c2=7/2/4; c9=3/0/-; c3=oops")
    write_ods(path, sheets)

    result = read_allocation_ods(path, students)

    assert result.errors == []
    assert len(result.warnings) == 2
    by_coach = {c.coach_id: c for c in result.topics_data.coaches}
    assert by_coach["c2"].capacity == 7
    assert by_coach["c3"].capacity == UNCONSTRAINED_CAPACITY


def test_old_format_topics_sheet_without_cosupervisor_column_still_reads(
    tmp_path, factories
) -> None:
    path = tmp_path / "old.ods"
    students, _ = _write_cosupervised_world(path, factories)
    sheets = []
    for name in (DASHBOARD_SHEET, TOPICS_SHEET, STUDENTS_SHEET):
        grid = read_ods_rows(path, name)
        if name == TOPICS_SHEET:
            grid = [row[:19] for row in grid]
        sheets.append(OdsSheet(name=name, rows=[[OdsCell(value=c) for c in r] for r in grid]))
    write_ods(path, sheets)

    result = read_allocation_ods(path, students)

    assert result.errors == []
    assert result.warnings == []
    td = result.topics_data
    assert td is not None
    by_coach = {c.coach_id: c for c in td.coaches}
    assert by_coach["c1"].capacity == 6 and by_coach["c1"].target == 3
    for cid in ("c2", "c3"):
        assert by_coach[cid].capacity == UNCONSTRAINED_CAPACITY
        assert by_coach[cid].min_capacity == 0 and by_coach[cid].target is None
