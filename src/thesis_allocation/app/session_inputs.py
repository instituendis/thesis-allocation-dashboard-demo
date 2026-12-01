from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import astuple, dataclass
from typing import Any

from thesis_allocation.app.session_edits import (
    clear_undo,
)
from thesis_allocation.app.session_runs import (
    effective_allocation,
)
from thesis_allocation.app.session_state import (
    DashboardState,
)
from thesis_allocation.engine import validate as engine_validate
from thesis_allocation.engine.entities import Student
from thesis_allocation.io import ParseReport
from thesis_allocation.io.capacities import CapacitiesData, parse_capacities_bytes
from thesis_allocation.io.overrides import OverridesData, parse_overrides_bytes
from thesis_allocation.io.pipeline import (
    EntityPrecedence,
    apply_student_overrides,
    load_inputs,
    normalise_students,
)
from thesis_allocation.io.qualtrics import SurveyData, parse_survey_bytes
from thesis_allocation.io.topics import TopicsData, parse_topics_bytes


@dataclass(frozen=True)
class InputStatus:
    ready: bool
    errors: list[str]


def input_status(state: DashboardState) -> InputStatus:
    td = state.topics_data
    if not state.students or td is None:
        return InputStatus(False, [])
    errors = [
        f"{what}: {error}"
        for report, what in (
            (state.survey_report, "survey"),
            (td, "topics master"),
            (state.overrides_report, "overrides"),
        )
        for error in getattr(report, "errors", None) or []
    ]
    if not errors:
        validation = engine_validate.validate_inputs(
            state.students, td.topics, td.coaches, td.departments, state.config
        )
        errors = [f"Validation: {error}" for error in validation.errors]
    return InputStatus(True, errors)


def missing_inputs(state: DashboardState) -> list[str]:
    missing = []
    if state.students is None:
        missing.append("survey")
    if state.topics_data is None:
        missing.append("topics master")
    if effective_allocation(state) is None:
        missing.append("allocation run")
    return missing


def hashable_rows(records: Iterable[Any]) -> tuple[tuple[Any, ...], ...]:
    def _frozen(value: Any) -> Any:
        if isinstance(value, dict):
            return tuple(sorted(value.items()))
        return value

    return tuple(tuple(_frozen(value) for value in astuple(record)) for record in records)


def parsed_inputs_key(state: DashboardState) -> tuple[Any, ...]:
    td = state.topics_data
    return (
        None if state.students is None else hashable_rows(state.students),
        None if td is None else hashable_rows(td.topics),
        None if td is None else hashable_rows(td.coaches),
        None if td is None else hashable_rows(td.departments),
    )


def ingest_survey(state: DashboardState, name: str, data: bytes) -> SurveyData:
    try:
        parse_survey_bytes(name, data)
    except Exception as exc:
        return SurveyData(errors=[f"Could not parse {name!r}: {exc}"])
    state.uploads.survey = (name, data)
    _rederive(state, resurvey=True, reset_edits=True)
    assert state.survey_report is not None, "the survey upload was just stored"
    return state.survey_report


def survey_reupload_students(state: DashboardState, name: str, data: bytes) -> list[Student]:
    scratch = DashboardState()
    scratch.uploads.survey = (name, data)
    scratch.uploads.capacity = state.uploads.capacity
    scratch.uploads.topics = state.uploads.topics
    scratch.uploads.overrides = state.uploads.overrides
    ingest_survey(scratch, name, data)
    return list(scratch.students or [])


def ingest_topics(state: DashboardState, name: str, data: bytes) -> TopicsData:
    try:
        report = parse_topics_bytes(name, data)
    except Exception as exc:
        return TopicsData(errors=[f"Could not parse {name!r}: {exc}"])
    state.uploads.topics = (name, data)
    _rederive(state, resurvey=False, reset_edits=True)
    return report


def ingest_capacities(state: DashboardState, name: str, data: bytes) -> CapacitiesData:
    try:
        report = parse_capacities_bytes(name, data)
    except Exception as exc:
        report = CapacitiesData(errors=[f"Could not parse {name!r}: {exc}"])
        state.capacity_report = report
        return report
    state.uploads.capacity = (name, data)
    _rederive(state, resurvey=False, reset_edits=True)
    return report


def clear_capacities(state: DashboardState) -> None:
    state.uploads.capacity = None
    _rederive(state, resurvey=False, reset_edits=True)


def _parsable(
    upload: tuple[str, bytes] | None, parse: Callable[[str, bytes], Any]
) -> tuple[tuple[str, bytes] | None, ParseReport | None]:
    if upload is None:
        return None, None
    name, data = upload
    try:
        parse(name, data)
    except Exception as exc:
        return None, ParseReport(errors=[f"Could not parse {name!r}: {exc}"])
    return upload, None


def _normalise_topic_refs(state: DashboardState) -> None:
    if state.topics_data is None or not state.topics_data.topics or not state.students:
        return
    students, report = normalise_students(state.students, state.topics_data)
    state.students = students
    if report.warnings and state.survey_report is not None:
        state.survey_report.warnings = list(state.survey_report.warnings) + report.warnings


def _rederive(state: DashboardState, *, resurvey: bool, reset_edits: bool) -> None:
    survey = state.uploads.survey
    topics, _ = _parsable(state.uploads.topics, parse_topics_bytes)
    capacities, cap_error = _parsable(state.uploads.capacity, parse_capacities_bytes)
    overrides, overrides_error = _parsable(state.uploads.overrides, parse_overrides_bytes)

    loaded = load_inputs(
        survey if resurvey else None,
        capacities,
        topics,
        overrides,
        entity_precedence=EntityPrecedence.PARSED_CLEAN_WINS,
    )

    if resurvey:
        state.students = list(loaded.students) if survey is not None else None
        state.survey_report = loaded.survey_report if survey is not None else None
        state.overrides_report = (
            overrides_error
            if overrides_error is not None
            else (loaded.overrides_report if survey is not None else None)
        )
    else:
        state.topics_data = loaded.topics_data
        state.capacity_report = cap_error if cap_error is not None else loaded.capacity_report
        _normalise_topic_refs(state)
        state.overrides_report = (
            overrides_error if overrides_error is not None else _reapply_overrides(state)
        )
    if reset_edits:
        state.manual_edits = None
        clear_undo()
    topics = state.topics_data
    if topics is not None:
        known = {t.topic_id for t in topics.topics}
        state.locked_assignments = {
            sid: tid for sid, tid in state.locked_assignments.items() if tid in known
        }


def ingest_overrides(state: DashboardState, name: str, data: bytes) -> ParseReport:
    state.uploads.overrides = (name, data)
    return _reapply_overrides(state)


def clear_overrides(state: DashboardState) -> None:
    state.uploads.overrides = None
    if state.uploads.survey is not None:
        _rederive(state, resurvey=True, reset_edits=True)
    else:
        state.overrides_report = None


def apply_adjustments(state: DashboardState, adjustments: OverridesData) -> ParseReport:
    if state.students is None or state.topics_data is None or not adjustments.rows:
        return ParseReport()
    students, report = apply_student_overrides(state.students, adjustments, state.topics_data)
    state.students = students
    return report


def _reapply_overrides(state: DashboardState) -> ParseReport | None:
    if state.uploads.overrides is None or state.students is None or state.topics_data is None:
        state.overrides_report = None
        return None
    name, data = state.uploads.overrides
    try:
        overrides = parse_overrides_bytes(name, data)
    except Exception as exc:
        report = ParseReport(errors=[f"Could not parse {name!r}: {exc}"])
        state.overrides_report = report
        return report

    students, apply_report = apply_student_overrides(state.students, overrides, state.topics_data)
    state.students = students
    state.overrides_report = ParseReport(
        errors=overrides.errors + apply_report.errors,
        warnings=overrides.warnings + apply_report.warnings,
    )
    return state.overrides_report
