from __future__ import annotations

import importlib.util

import pytest

from thesis_allocation.app.workbook_capacities import COSUPERVISOR_COLUMN as APP_COSUPERVISOR
from thesis_allocation.io import allocation_ods as ao
from thesis_allocation.io.allocation_schema import (
    COSUPERVISOR_COLUMN,
    DASHBOARD,
    STUDENTS,
    SUMMARY_LABELS,
    TOPICS,
    Column,
    SheetSchema,
)

TOPICS_KEYS = (
    "topic_id",
    "survey_code",
    "coaches",
    "coach_ids",
    "profile",
    "title",
    "topic_max",
    "topic_min",
    "topic_target",
    "coach_max",
    "coach_min",
    "coach_target",
    "department_id",
    "department_min",
    "department_max",
    "department_target",
    "allocated",
    "remaining",
    "overfill",
    "cosupervisor capacities",
)

DASHBOARD_KEYS = (
    "student",
    "assigned_topic",
    "assigned_coach",
    "department_id",
    "preference_rank",
    "effective_cost",
    "forced",
    "via_topic_overflow",
    "via_coach_overflow",
    "rank_1",
    "rank_2",
    "rank_3",
    "rank_4",
    "rank_5",
)

STUDENTS_KEYS = (
    "name",
    "student_number",
    "email",
    "cohort",
    "choice_1",
    "choice_2",
    "choice_3",
    "choice_4",
    "choice_5",
    "comment",
    "assigned_title",
    "assigned_topic_id",
    "pref1",
    "pref2",
    "pref3",
    "pref4",
    "pref5",
    "rank",
    "student id",
    "tier1",
    "tier2",
    "tier3",
    "tier4",
    "tier5",
    "forced topic",
    "banned topics",
)

_SITE_LAYOUT = importlib.util.find_spec("thesis_allocation.io.allocation_schema_site") is not None


def test_keys_are_the_column_order() -> None:
    assert TOPICS.keys == TOPICS_KEYS
    assert DASHBOARD.keys == DASHBOARD_KEYS
    assert STUDENTS.keys == STUDENTS_KEYS


@pytest.mark.skipif(_SITE_LAYOUT, reason="a site layout renames the sheets and columns")
def test_default_layout_writes_the_keys() -> None:
    assert TOPICS.header == TOPICS_KEYS
    assert DASHBOARD.header == DASHBOARD_KEYS
    assert STUDENTS.header == STUDENTS_KEYS
    assert (DASHBOARD.sheet, TOPICS.sheet, STUDENTS.sheet) == ("assignments", "topics", "students")
    assert all(text == key for key, text in SUMMARY_LABELS.items())


def test_summary_labels_cover_every_key() -> None:
    assert tuple(SUMMARY_LABELS) == (
        "total",
        "department",
        "department_min",
        "department_max",
        "department_target",
        "allocated",
        "stats",
    )


def test_names_follow_the_keys() -> None:
    for schema in (TOPICS, DASHBOARD, STUDENTS):
        assert tuple(schema.name(key) for key in schema.keys) == schema.header


def test_legacy_widths_match_older_workbooks() -> None:
    assert TOPICS.legacy_width == 19
    assert STUDENTS.legacy_width == 18
    assert ao._TOPICS_BASE_WIDTH == 19
    assert ao._STUDENTS_BASE_WIDTH == 18
    assert STUDENTS.index("student id") == ao._STUDENTS_BASE_WIDTH


def test_formula_letters_are_derived_from_position() -> None:
    assert TOPICS.letter("topic_id") == "A"
    assert DASHBOARD.letter("assigned_topic") == "B"
    assert TOPICS.letter("topic_max") == "G"
    assert TOPICS.letter("department_id") == "M"
    assert TOPICS.letter("allocated") == "Q"
    assert TOPICS.letter("remaining") == "R"
    assert TOPICS.letter(COSUPERVISOR_COLUMN) == "T"


def test_column_letters_beyond_z() -> None:
    wide = SheetSchema("wide", tuple(Column(f"c{i}") for i in range(30)))
    assert wide.letter("c25") == "Z"
    assert wide.letter("c26") == "AA"
    assert wide.letter("c29") == "AD"


def test_cosupervisor_column_is_single_sourced() -> None:
    assert APP_COSUPERVISOR is COSUPERVISOR_COLUMN
    assert COSUPERVISOR_COLUMN == "cosupervisor capacities"


def test_row_arranges_cells_in_sheet_order() -> None:
    cells = {key: key.upper() for key in TOPICS.keys}
    assert TOPICS.row(cells) == [key.upper() for key in TOPICS.keys]


def test_row_rejects_missing_and_unknown_names() -> None:
    cells = {key: "" for key in TOPICS.keys}
    del cells["allocated"]
    with pytest.raises(KeyError):
        TOPICS.row(cells)
    cells["allocated"] = ""
    cells["not a column"] = ""
    with pytest.raises(KeyError):
        TOPICS.row(cells)


def test_index_of_unknown_column_raises() -> None:
    with pytest.raises(KeyError):
        TOPICS.index("no such column")


def test_duplicate_names_are_rejected() -> None:
    with pytest.raises(ValueError, match="duplicate"):
        SheetSchema("dup", (Column("a"), Column("a")))


def test_optional_columns_must_be_trailing() -> None:
    with pytest.raises(ValueError, match="trailing"):
        SheetSchema("gap", (Column("a", optional=True), Column("b")))
