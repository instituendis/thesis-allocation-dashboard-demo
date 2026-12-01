from __future__ import annotations

from dataclasses import dataclass, field
from typing import Final

from thesis_allocation.engine.entities import Student
from thesis_allocation.io.report import ParseReport

_MIN_PREFERENCES: Final = 5

_UNFINISHED_REASON: Final = "unfinished response"
_DUPLICATE_REASON: Final = "duplicate student_id"
_NOT_THESIS_REASON: Final = "not writing a thesis this year"


@dataclass
class SurveyData(ParseReport):
    students: list[Student] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)


def _flag_duplicate_student(report: SurveyData, student_id: str, response_id: str) -> None:
    first = next(s for s in report.students if s.student_id == student_id)
    report.errors.append(
        f"duplicate student_id '{student_id}': responses '{first.response_id}' "
        f"and '{response_id}'; keeping the first"
    )
    report.skipped.append((student_id, _DUPLICATE_REASON))


def _flag_missing_preferences(
    report: SurveyData, student_id: str, preferences: tuple[str, ...]
) -> None:
    if len(preferences) < _MIN_PREFERENCES:
        report.warnings.append(
            f"student '{student_id}': {len(preferences)} preference(s) listed, "
            f"expected {_MIN_PREFERENCES}"
        )


def _cell(row: list[str], idx: int | None) -> str:
    if idx is None or idx >= len(row):
        return ""
    return row[idx].strip()
