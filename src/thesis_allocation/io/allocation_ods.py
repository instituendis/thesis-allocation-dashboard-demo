from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from thesis_allocation.engine.config import AllocationConfig
from thesis_allocation.engine.entities import Assignment, Coach, Department, Student, Topic
from thesis_allocation.engine.results import AllocationMetrics
from thesis_allocation.io.allocation_ods_read import (  # noqa: F401 - re-exported for callers and tests
    _STUDENTS_BASE_WIDTH,
    _TOPICS_BASE_WIDTH,
    RoundTripData,
    _label_lookup,
    _parse_dashboard_rows,
    _parse_student_adjustments,
    read_allocation_ods,
)
from thesis_allocation.io.allocation_ods_write import _build_sheets
from thesis_allocation.io.allocation_schema import (
    DASHBOARD_SHEET,
    STUDENTS_SHEET,
    TOPICS_SHEET,
)
from thesis_allocation.io.ods import write_ods, write_ods_bytes

__all__ = [
    "DASHBOARD_SHEET",
    "STUDENTS_SHEET",
    "TOPICS_SHEET",
    "RoundTripData",
    "read_allocation_ods",
    "write_allocation_ods",
    "write_allocation_ods_bytes",
]


def write_allocation_ods(
    path: str | Path,
    students: Sequence[Student],
    topics: Sequence[Topic],
    coaches: Sequence[Coach],
    departments: Sequence[Department],
    assignments: Sequence[Assignment],
    metrics: AllocationMetrics,
    config: AllocationConfig,
) -> None:
    write_ods(path, _build_sheets(students, topics, coaches, departments, assignments, metrics))


def write_allocation_ods_bytes(
    students: Sequence[Student],
    topics: Sequence[Topic],
    coaches: Sequence[Coach],
    departments: Sequence[Department],
    assignments: Sequence[Assignment],
    metrics: AllocationMetrics,
    config: AllocationConfig,
) -> bytes:
    sheets = _build_sheets(students, topics, coaches, departments, assignments, metrics)
    return write_ods_bytes(sheets, "allocation.ods")
