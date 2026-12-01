from __future__ import annotations

import importlib
from functools import cache
from types import ModuleType

__all__ = [
    "CANONICAL_COLUMNS",
    "COACH_ID",
    "COACH_MAX",
    "COACH_NAME",
    "DEPARTMENT_ID",
    "DEPARTMENT_MAX",
    "DEPARTMENT_MIN",
    "PROFILE",
    "SURVEY_CODE",
    "TITLE",
    "TOPIC_ID",
    "TOPIC_MAX",
    "header_aliases",
    "label",
    "topics_only_columns",
]

_SITE_MODULE = "thesis_allocation.io.topic_columns_site"

TOPIC_ID = "topic_id"
SURVEY_CODE = "survey_code"
TITLE = "title"
COACH_ID = "coach_id"
COACH_NAME = "coach_name"
PROFILE = "profile"
DEPARTMENT_ID = "department_id"
TOPIC_MAX = "topic_max"
COACH_MAX = "coach_max"
DEPARTMENT_MIN = "department_min"
DEPARTMENT_MAX = "department_max"

CANONICAL_COLUMNS: tuple[str, ...] = (
    TOPIC_ID,
    SURVEY_CODE,
    TITLE,
    COACH_ID,
    COACH_NAME,
    PROFILE,
    DEPARTMENT_ID,
    TOPIC_MAX,
    COACH_MAX,
    DEPARTMENT_MIN,
    DEPARTMENT_MAX,
)

_COMMON_ALIASES: dict[str, str] = {
    "topic": TITLE,
    "coach": COACH_NAME,
    "department": DEPARTMENT_ID,
}

_TOPICS_ONLY: frozenset[str] = frozenset({TOPIC_ID, PROFILE})


@cache
def _site() -> ModuleType | None:
    try:
        return importlib.import_module(_SITE_MODULE)
    except ModuleNotFoundError as exc:
        if exc.name != _SITE_MODULE:
            raise
        return None


@cache
def header_aliases() -> dict[str, str]:
    aliases = {name: name for name in CANONICAL_COLUMNS}
    aliases.update(_COMMON_ALIASES)
    site = _site()
    for spelling, name in getattr(site, "HEADER_ALIASES", {}).items():
        if name not in CANONICAL_COLUMNS:
            raise ValueError(f"{_SITE_MODULE}: {spelling!r} maps to unknown column {name!r}")
        aliases.setdefault(spelling, name)
    return aliases


@cache
def topics_only_columns() -> frozenset[str]:
    return _TOPICS_ONLY | frozenset(getattr(_site(), "TOPICS_ONLY_COLUMNS", ()))


@cache
def _labels() -> dict[str, str]:
    labels: dict[str, str] = {}
    for spelling, name in getattr(_site(), "HEADER_ALIASES", {}).items():
        labels.setdefault(name, spelling)
    return labels


def label(name: str) -> str:
    return _labels().get(name, name)
