from __future__ import annotations

import importlib
from functools import cache
from types import ModuleType

__all__ = [
    "CANONICAL_COLUMNS",
    "COACH_ID",
    "COACH_MAX",
    "COACH_MIN",
    "COACH_NAME",
    "COACH_TAG",
    "COACH_TARGET",
    "DEPARTMENT_ID",
    "DEPARTMENT_MAX",
    "DEPARTMENT_MIN",
    "DEPARTMENT_TARGET",
    "SUMMARY",
    "SURVEY_CODE",
    "TITLE",
    "TOPIC_KEY",
    "TOPIC_MAX",
    "TOPIC_MIN",
    "TOPIC_TAG",
    "TOPIC_TARGET",
    "capacity_only_columns",
    "header_aliases",
    "label",
]

_SITE_MODULE = "thesis_allocation.io.capacity_columns_site"

TOPIC_KEY = "topic_key"
TOPIC_TAG = "topic_tag"
SURVEY_CODE = "survey_code"
SUMMARY = "summary"
TITLE = "title"
COACH_ID = "coach_id"
COACH_NAME = "coach_name"
COACH_TAG = "coach_tag"
DEPARTMENT_ID = "department_id"
TOPIC_MIN = "topic_min"
TOPIC_TARGET = "topic_target"
TOPIC_MAX = "topic_max"
COACH_MIN = "coach_min"
COACH_TARGET = "coach_target"
COACH_MAX = "coach_max"
DEPARTMENT_MIN = "department_min"
DEPARTMENT_TARGET = "department_target"
DEPARTMENT_MAX = "department_max"

CANONICAL_COLUMNS: tuple[str, ...] = (
    TOPIC_KEY,
    TOPIC_TAG,
    SURVEY_CODE,
    SUMMARY,
    TITLE,
    COACH_ID,
    COACH_NAME,
    COACH_TAG,
    DEPARTMENT_ID,
    TOPIC_MIN,
    TOPIC_TARGET,
    TOPIC_MAX,
    COACH_MIN,
    COACH_TARGET,
    COACH_MAX,
    DEPARTMENT_MIN,
    DEPARTMENT_TARGET,
    DEPARTMENT_MAX,
)

_CAPACITY_ONLY: frozenset[str] = frozenset(
    {
        TOPIC_KEY,
        TOPIC_TAG,
        TOPIC_MIN,
        TOPIC_TARGET,
        COACH_MIN,
        COACH_TARGET,
        DEPARTMENT_TARGET,
    }
)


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
    site = _site()
    for spelling, name in getattr(site, "HEADER_ALIASES", {}).items():
        if name not in CANONICAL_COLUMNS:
            raise ValueError(f"{_SITE_MODULE}: {spelling!r} maps to unknown column {name!r}")
        aliases.setdefault(spelling, name)
    return aliases


@cache
def capacity_only_columns() -> frozenset[str]:
    return _CAPACITY_ONLY | frozenset(getattr(_site(), "CAPACITY_ONLY_COLUMNS", ()))


@cache
def _labels() -> dict[str, str]:
    labels: dict[str, str] = {}
    for spelling, name in getattr(_site(), "HEADER_ALIASES", {}).items():
        labels.setdefault(name, spelling)
    return labels


def label(name: str) -> str:
    return _labels().get(name, name)
