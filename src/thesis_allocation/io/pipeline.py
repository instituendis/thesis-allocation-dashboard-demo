from __future__ import annotations

from dataclasses import dataclass, field, fields
from enum import Enum
from typing import Protocol

from thesis_allocation.engine.entities import Student, Topic
from thesis_allocation.io.capacities import CapacitiesData, parse_capacities_bytes
from thesis_allocation.io.ids import IdMatcher
from thesis_allocation.io.overrides import (
    OverridesData,
    apply_overrides,
    normalize_student_ids,
    parse_overrides_bytes,
)
from thesis_allocation.io.qualtrics import SurveyData, parse_survey_bytes
from thesis_allocation.io.report import ParseReport
from thesis_allocation.io.topics import TopicsData, parse_topics_bytes
from thesis_allocation.vocabulary import natural_sort_key


class EntityPrecedence(Enum):
    FLAG_WINS = "flag-wins"
    PARSED_CLEAN_WINS = "parsed-clean-wins"


@dataclass
class LoadedInputs:
    students: list[Student]
    topics_data: TopicsData | None
    capacity_report: CapacitiesData | None
    survey_report: SurveyData
    overrides_report: ParseReport | None
    skipped: list[tuple[str, str]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    overrides_rows: int = 0


class EntitySource(Protocol):
    @property
    def topics(self) -> list[Topic]: ...

    @property
    def survey_code_map(self) -> dict[str, str]: ...


def topic_matcher(source: EntitySource) -> IdMatcher:
    return IdMatcher([t.topic_id for t in source.topics] + list(source.survey_code_map))


def normalise_students(
    students: list[Student], source: EntitySource
) -> tuple[list[Student], ParseReport]:
    return normalize_student_ids(students, dict(source.survey_code_map), topic_matcher(source))


def apply_student_overrides(
    students: list[Student], overrides: OverridesData, source: EntitySource
) -> tuple[list[Student], ParseReport]:
    students, report = apply_overrides(
        students,
        overrides,
        IdMatcher(s.student_id for s in students),
        topic_matcher(source),
        survey_code_map=source.survey_code_map,
    )
    return list(students), report


def _as_topics_data(cap: CapacitiesData) -> TopicsData:
    return TopicsData(
        topics=list(cap.topics),
        coaches=list(cap.coaches),
        departments=list(cap.departments),
        survey_code_map=cap.survey_code_map,
        errors=list(cap.errors),
        warnings=list(cap.warnings),
    )


def _choose_entities(
    master: TopicsData | None, cap: CapacitiesData | None, precedence: EntityPrecedence
) -> tuple[TopicsData | None, str]:
    if precedence is EntityPrecedence.FLAG_WINS:
        capacities_wins = cap is not None
    else:
        capacities_wins = cap is not None and not cap.errors
    if capacities_wins and cap is not None:
        return _as_topics_data(cap), "capacities"
    return master, "topics"


def load_inputs(
    survey: tuple[str, bytes] | None,
    capacities: tuple[str, bytes] | None,
    topics: tuple[str, bytes] | None,
    overrides: tuple[str, bytes] | None,
    *,
    entity_precedence: EntityPrecedence,
) -> LoadedInputs:
    survey_data = parse_survey_bytes(*survey) if survey is not None else SurveyData()
    cap = parse_capacities_bytes(*capacities) if capacities is not None else None
    master = parse_topics_bytes(*topics) if topics is not None else None

    chosen, source_label = _choose_entities(master, cap, entity_precedence)

    errors = [f"survey: {e}" for e in survey_data.errors]
    warnings = [f"survey: {w}" for w in survey_data.warnings]
    students = list(survey_data.students)
    skipped = list(survey_data.skipped)

    if chosen is not None:
        errors += [f"{source_label}: {e}" for e in chosen.errors]
        warnings += [f"{source_label}: {w}" for w in chosen.warnings]
        if chosen.topics:
            students, codes_report = normalise_students(students, chosen)
            errors += [f"survey codes: {e}" for e in codes_report.errors]
            warnings += [f"survey codes: {w}" for w in codes_report.warnings]
            survey_data.warnings = list(survey_data.warnings) + list(codes_report.warnings)

    overrides_report: ParseReport | None = None
    overrides_rows = 0
    if overrides is not None:
        if chosen is None:
            overrides_report = None
        else:
            ov = parse_overrides_bytes(*overrides)
            students, apply_report = apply_student_overrides(students, ov, chosen)
            overrides_report = ParseReport(
                errors=[*ov.errors, *apply_report.errors],
                warnings=[*ov.warnings, *apply_report.warnings],
            )
            overrides_rows = len(ov.rows)
            errors += [f"overrides: {e}" for e in overrides_report.errors]
            warnings += [f"overrides: {w}" for w in overrides_report.warnings]

    return LoadedInputs(
        students=students,
        topics_data=chosen,
        capacity_report=cap,
        survey_report=survey_data,
        overrides_report=overrides_report,
        skipped=skipped,
        errors=errors,
        warnings=warnings,
        overrides_rows=overrides_rows,
    )


@dataclass(frozen=True)
class SurveyReuploadDiff:
    added: tuple[str, ...]
    removed: tuple[str, ...]
    changed: tuple[tuple[str, tuple[str, ...]], ...]


def survey_reupload_diff(
    current_students: list[Student], incoming_students: list[Student]
) -> SurveyReuploadDiff:
    current = {s.student_id: s for s in current_students}
    incoming = {s.student_id: s for s in incoming_students}
    added = tuple(sorted(incoming.keys() - current.keys(), key=natural_sort_key))
    removed = tuple(sorted(current.keys() - incoming.keys(), key=natural_sort_key))
    changed: list[tuple[str, tuple[str, ...]]] = []
    for student_id in sorted(current.keys() & incoming.keys(), key=natural_sort_key):
        old, new = current[student_id], incoming[student_id]
        if old == new:
            continue
        differing = tuple(
            f.name for f in fields(Student) if getattr(old, f.name) != getattr(new, f.name)
        )
        changed.append((student_id, differing))
    return SurveyReuploadDiff(added=added, removed=removed, changed=tuple(changed))
