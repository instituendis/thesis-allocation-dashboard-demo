from __future__ import annotations

import importlib
from collections.abc import Mapping
from dataclasses import dataclass, replace
from types import ModuleType
from typing import TypeVar

from thesis_allocation.io.survey_export import ADJUSTMENT_COLUMN_ALIASES

__all__ = [
    "CHOICE_COLUMNS",
    "COSUPERVISOR_COLUMN",
    "DASHBOARD",
    "DASHBOARD_SHEET",
    "PREF_COLUMNS",
    "RANK_COLUMNS",
    "STUDENTS",
    "STUDENTS_SHEET",
    "SUMMARY_LABELS",
    "TIER_COLUMNS",
    "TOPICS",
    "TOPICS_SHEET",
    "Column",
    "SheetSchema",
]

_SITE_MODULE = "thesis_allocation.io.allocation_schema_site"


def _site() -> ModuleType | None:
    try:
        return importlib.import_module(_SITE_MODULE)
    except ModuleNotFoundError as exc:
        if exc.name != _SITE_MODULE:
            raise
        return None


_SITE = _site()
_SHEET_NAMES: Mapping[str, str] = getattr(_SITE, "SHEET_NAMES", {})
_COLUMN_NAMES: Mapping[str, Mapping[str, str]] = getattr(_SITE, "COLUMN_NAMES", {})

DASHBOARD_SHEET = _SHEET_NAMES.get("assignments", "assignments")
TOPICS_SHEET = _SHEET_NAMES.get("topics", "topics")
STUDENTS_SHEET = _SHEET_NAMES.get("students", "students")

_DEFAULT_SUMMARY_LABELS: tuple[str, ...] = (
    "total",
    "department",
    "department_min",
    "department_max",
    "department_target",
    "allocated",
    "stats",
)
SUMMARY_LABELS: Mapping[str, str] = {
    key: getattr(_SITE, "SUMMARY_LABELS", {}).get(key, key) for key in _DEFAULT_SUMMARY_LABELS
}

COSUPERVISOR_COLUMN = "cosupervisor capacities"

RANK_COLUMNS: tuple[str, ...] = tuple(f"rank_{i}" for i in range(1, 6))
CHOICE_COLUMNS: tuple[str, ...] = tuple(f"choice_{i}" for i in range(1, 6))
PREF_COLUMNS: tuple[str, ...] = tuple(f"pref{i}" for i in range(1, 6))
TIER_COLUMNS: tuple[str, ...] = tuple(f"tier{i}" for i in range(1, 6))

T = TypeVar("T")


@dataclass(frozen=True)
class Column:
    name: str
    display_only: bool = False
    optional: bool = False
    key: str = ""

    def __post_init__(self) -> None:
        if not self.key:
            object.__setattr__(self, "key", self.name)


def _column_letter(position: int) -> str:
    number = position + 1
    letters = ""
    while number:
        number, remainder = divmod(number - 1, 26)
        letters = chr(ord("A") + remainder) + letters
    return letters


@dataclass(frozen=True)
class SheetSchema:
    sheet: str
    columns: tuple[Column, ...]

    def __post_init__(self) -> None:
        if len(set(self.header)) != len(self.header) or len(set(self.keys)) != len(self.keys):
            raise ValueError(f"duplicate column name in sheet {self.sheet!r}")
        if any(not column.optional for column in self.columns[self.legacy_width :]):
            raise ValueError(f"optional columns must be trailing in sheet {self.sheet!r}")

    @property
    def header(self) -> tuple[str, ...]:
        return tuple(column.name for column in self.columns)

    @property
    def keys(self) -> tuple[str, ...]:
        return tuple(column.key for column in self.columns)

    @property
    def legacy_width(self) -> int:
        return next(
            (i for i, column in enumerate(self.columns) if column.optional),
            len(self.columns),
        )

    def index(self, key: str) -> int:
        try:
            return self.keys.index(key)
        except ValueError:
            raise KeyError(f"sheet {self.sheet!r} has no column {key!r}") from None

    def name(self, key: str) -> str:
        return self.columns[self.index(key)].name

    def letter(self, key: str) -> str:
        return _column_letter(self.index(key))

    def row(self, cells: Mapping[str, T]) -> list[T]:
        unknown = set(cells) - set(self.keys)
        if unknown:
            raise KeyError(f"sheet {self.sheet!r} has no column(s) {sorted(unknown)}")
        return [cells[key] for key in self.keys]


def _sheet(default_name: str, columns: tuple[Column, ...]) -> SheetSchema:
    names = _COLUMN_NAMES.get(default_name, {})
    return SheetSchema(
        _SHEET_NAMES.get(default_name, default_name),
        tuple(replace(c, name=names.get(c.key, c.name)) for c in columns),
    )


DASHBOARD = _sheet(
    "assignments",
    (
        Column("student"),
        Column("assigned_topic"),
        Column("assigned_coach"),
        Column("department_id", display_only=True),
        Column("preference_rank"),
        Column("effective_cost"),
        Column("forced"),
        Column("via_topic_overflow"),
        Column("via_coach_overflow"),
        *(Column(key, display_only=True) for key in RANK_COLUMNS),
    ),
)

TOPICS = _sheet(
    "topics",
    (
        Column("topic_id"),
        Column("survey_code"),
        Column("coaches"),
        Column("coach_ids"),
        Column("profile"),
        Column("title"),
        Column("topic_max"),
        Column("topic_min"),
        Column("topic_target"),
        Column("coach_max"),
        Column("coach_min"),
        Column("coach_target"),
        Column("department_id"),
        Column("department_min"),
        Column("department_max"),
        Column("department_target"),
        Column("allocated", display_only=True),
        Column("remaining", display_only=True),
        Column("overfill", display_only=True),
        Column(COSUPERVISOR_COLUMN, optional=True),
    ),
)

STUDENTS = _sheet(
    "students",
    (
        Column("name", display_only=True),
        Column("student_number", display_only=True),
        Column("email", display_only=True),
        Column("cohort", display_only=True),
        *(Column(key, display_only=True) for key in CHOICE_COLUMNS),
        Column("comment", display_only=True),
        Column("assigned_title", display_only=True),
        Column("assigned_topic_id", display_only=True),
        *(Column(key) for key in PREF_COLUMNS),
        Column("rank", display_only=True),
        Column("student id", optional=True),
        *(Column(key, optional=True) for key in TIER_COLUMNS),
        *(Column(name, optional=True) for name in ADJUSTMENT_COLUMN_ALIASES.values()),
    ),
)
