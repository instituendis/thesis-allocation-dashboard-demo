from __future__ import annotations

import importlib
import re
from dataclasses import dataclass
from functools import cache

__all__ = ["DEFAULT_COLUMNS", "SurveyColumns", "known_columns", "select_columns"]

_SITE_MODULE = "thesis_allocation.io.survey_columns_site"


@dataclass(frozen=True)
class SurveyColumns:
    wants_thesis: str
    shortlist: str
    rank_prefix: str
    comment: str
    first_name: str
    last_name: str
    email: str
    student_number: str
    thesis_year: str

    def rank_pattern(self) -> re.Pattern[str]:
        return re.compile(rf"^{re.escape(self.rank_prefix)}(\d+)$")

    def value_columns(self) -> tuple[str, ...]:
        return (
            self.wants_thesis,
            self.shortlist,
            self.first_name,
            self.last_name,
            self.email,
            self.student_number,
            self.thesis_year,
            self.comment,
        )


DEFAULT_COLUMNS = SurveyColumns(
    wants_thesis="plans_thesis",
    shortlist="topic_shortlist",
    rank_prefix="topic_rank_",
    comment="remarks",
    first_name="given_name",
    last_name="family_name",
    email="contact_email",
    student_number="student_number",
    thesis_year="cohort",
)


@cache
def known_columns() -> tuple[SurveyColumns, ...]:
    try:
        site = importlib.import_module(_SITE_MODULE)
    except ModuleNotFoundError as exc:
        if exc.name != _SITE_MODULE:
            raise
        return (DEFAULT_COLUMNS,)
    extra = tuple(getattr(site, "SURVEY_COLUMNS", ()))
    return (DEFAULT_COLUMNS, *(c for c in extra if c != DEFAULT_COLUMNS))


def select_columns(names: list[str]) -> SurveyColumns | None:
    for columns in known_columns():
        pattern = columns.rank_pattern()
        if any(pattern.match(name) for name in names):
            return columns
    return None
