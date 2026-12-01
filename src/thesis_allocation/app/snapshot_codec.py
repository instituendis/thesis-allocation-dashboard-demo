from __future__ import annotations

import base64
import dataclasses
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from thesis_allocation.app.session import (
    DashboardState,
    RunRecord,
    Uploads,
)
from thesis_allocation.engine.config import AllocationConfig
from thesis_allocation.engine.entities import Assignment, Coach, Department, Student, Topic
from thesis_allocation.engine.results import AllocationMetrics
from thesis_allocation.io import ParseReport
from thesis_allocation.io.topics import TopicsData


def _report_of(obj: Any) -> tuple[list[str], list[str]]:
    if obj is None:
        return [], []
    return list(getattr(obj, "errors", [])), list(getattr(obj, "warnings", []))


def _report(errors: list[str] | None = None, warnings: list[str] | None = None) -> ParseReport:
    return ParseReport(errors=list(errors or []), warnings=list(warnings or []))


def _upload_obj(upload: tuple[str, bytes] | None) -> dict[str, Any] | None:
    if upload is None:
        return None
    name, data = upload
    return {"name": name, "data_b64": base64.b64encode(data).decode("ascii")}


def _upload_from_obj(obj: Any, what: str, errors: list[str]) -> tuple[str, bytes] | None:
    if obj is None:
        return None
    if (
        not isinstance(obj, dict)
        or not isinstance(obj.get("name"), str)
        or not isinstance(obj.get("data_b64"), str)
    ):
        errors.append(f"Upload '{what}' is malformed (expected name + base64 data).")
        return None
    try:
        return obj["name"], base64.b64decode(obj["data_b64"])
    except (ValueError, TypeError) as exc:
        errors.append(f"Upload '{what}' holds undecodable base64 data ({exc}).")
        return None


def _report_obj(report: Any) -> dict[str, list[str]] | None:
    if report is None:
        return None
    errors, warnings = _report_of(report)
    return {"errors": errors, "warnings": warnings}


def _dataclass_obj(obj: Any) -> dict[str, Any]:
    return dataclasses.asdict(obj)


@dataclass(frozen=True)
class _StateCodec:
    to_obj: Callable[[Any], Any]
    from_obj: Callable[[Any, DashboardState, list[str], list[str]], None]


def _uploads_obj(uploads: Uploads) -> dict[str, Any]:
    return {
        "survey": _upload_obj(uploads.survey),
        "topics": _upload_obj(uploads.topics),
        "overrides": _upload_obj(uploads.overrides),
        "capacity": _upload_obj(uploads.capacity),
    }


def _students_obj(students: list[Student] | None) -> list[dict[str, Any]]:
    return [_dataclass_obj(s) for s in students] if students else []


def _active_run_obj(active: str | None) -> str | None:
    return active


def _config_obj(config: AllocationConfig) -> dict[str, Any]:
    return config.to_dict()


def _runs_obj(runs: list[RunRecord]) -> list[dict[str, Any]]:
    return [_run_obj(run) for run in runs]


def _manual_edits_obj(edits: list[Assignment] | None) -> list[dict[str, Any]] | None:
    return [_dataclass_obj(a) for a in edits] if edits else None


def _topics_data_obj(td: Any) -> dict[str, Any] | None:
    if td is None:
        return None
    return {
        "topics": [_dataclass_obj(t) for t in td.topics],
        "coaches": [_dataclass_obj(c) for c in td.coaches],
        "departments": [_dataclass_obj(d) for d in td.departments],
        "survey_code_map": dict(td.survey_code_map),
        "report": _report_obj(td),
    }


def _run_obj(run: RunRecord) -> dict[str, Any]:
    return {
        "id": run.id,
        "label": run.label,
        "created": run.created,
        "config": run.config.to_dict(),
        "assignments": [_dataclass_obj(a) for a in run.assignments],
        "unassigned": [list(pair) for pair in run.unassigned],
        "metrics": dataclasses.asdict(run.metrics),
        "objective": run.objective,
        "status": run.status,
        "epsilon_phase2": run.epsilon_phase2,
        "leximin_applied": run.leximin_applied,
        "leximin_passes": run.leximin_passes,
        "solve_time_sec": run.solve_time_sec,
    }


def _uploads_from_obj(
    obj: Any, state: DashboardState, errors: list[str], warnings: list[str]
) -> None:
    if isinstance(obj, dict):
        state.uploads = Uploads(
            survey=_upload_from_obj(obj.get("survey"), "survey", errors),
            topics=_upload_from_obj(obj.get("topics"), "topics", errors),
            overrides=_upload_from_obj(obj.get("overrides"), "overrides", errors),
            capacity=_upload_from_obj(obj.get("capacity"), "capacity", errors),
        )
    elif obj is not None:
        errors.append("'uploads' must be an object.")


def _students_from_obj(
    obj: Any, state: DashboardState, errors: list[str], warnings: list[str]
) -> None:
    if obj is None:
        obj = []
    if isinstance(obj, list):
        parsed: list[Student] = []
        for i, item in enumerate(obj):
            try:
                parsed.append(_student_from_obj(item))
            except (TypeError, KeyError, ValueError, AttributeError) as exc:
                errors.append(f"students[{i}] is malformed: {exc}")
        state.students = parsed or None
    else:
        errors.append("'students' must be a list.")


def _survey_report_from_obj(
    obj: Any, state: DashboardState, errors: list[str], warnings: list[str]
) -> None:
    state.survey_report = _report_from_obj(obj)


def _topics_data_field_from_obj(
    obj: Any, state: DashboardState, errors: list[str], warnings: list[str]
) -> None:
    state.topics_data = _topics_data_from_obj(obj, errors, warnings)


def _capacity_report_from_obj(
    obj: Any, state: DashboardState, errors: list[str], warnings: list[str]
) -> None:
    state.capacity_report = _report_from_obj(obj)


def _overrides_report_from_obj(
    obj: Any, state: DashboardState, errors: list[str], warnings: list[str]
) -> None:
    state.overrides_report = _report_from_obj(obj)


def _config_from_obj(
    obj: Any, state: DashboardState, errors: list[str], warnings: list[str]
) -> None:
    try:
        state.config = AllocationConfig.from_dict(obj or {})
    except (ValueError, TypeError, KeyError) as exc:
        errors.append(f"Config invalid: {exc}")


def _runs_from_obj(obj: Any, state: DashboardState, errors: list[str], warnings: list[str]) -> None:
    if obj is None:
        obj = []
    if isinstance(obj, list):
        for i, item in enumerate(obj):
            try:
                state.runs.append(_run_from_obj(item))
            except (TypeError, KeyError, ValueError, AttributeError) as exc:
                errors.append(f"runs[{i}] is malformed: {exc}")
    else:
        errors.append("'runs' must be a list.")


def _active_run_from_obj(
    obj: Any, state: DashboardState, errors: list[str], warnings: list[str]
) -> None:
    active = obj
    if active is not None and not isinstance(active, str):
        errors.append("'active_run' must be a string or null.")
    elif active is not None and all(run.id != active for run in state.runs):
        warnings.append(f"Active run {active!r} is not in the snapshot's run history; cleared.")
        active = None
    state.active_run = active


def _manual_edits_from_obj(
    obj: Any, state: DashboardState, errors: list[str], warnings: list[str]
) -> None:
    if obj is None:
        state.manual_edits = None
    elif isinstance(obj, list):
        parsed_edits: list[Assignment] = []
        for i, item in enumerate(obj):
            try:
                parsed_edits.append(_assignment_from_obj(item))
            except (TypeError, KeyError, ValueError) as exc:
                errors.append(f"manual_edits[{i}] is malformed: {exc}")
        state.manual_edits = parsed_edits
    else:
        errors.append("'manual_edits' must be a list or null.")


def _locked_assignments_obj(locked: dict[str, str]) -> dict[str, str]:
    return dict(locked)


def _locked_assignments_from_obj(
    obj: Any, state: DashboardState, errors: list[str], warnings: list[str]
) -> None:
    if obj is None:
        state.locked_assignments = {}
    elif not isinstance(obj, dict):
        errors.append("'locked_assignments' must be an object of student -> topic id.")
    else:
        locked: dict[str, str] = {}
        for sid, tid in obj.items():
            if isinstance(tid, str):
                locked[str(sid)] = tid
            else:
                warnings.append(
                    f"locked_assignments[{sid!r}]: topic must be a string, got "
                    f"{type(tid).__name__}; lock dropped."
                )
        state.locked_assignments = locked


def _report_from_obj(obj: Any) -> Any | None:
    if obj is None:
        return None
    if not isinstance(obj, dict):
        return _report(errors=["(stored report malformed)"])
    return _report(
        errors=[str(e) for e in obj.get("errors", []) or []],
        warnings=[str(w) for w in obj.get("warnings", []) or []],
    )


def _topics_data_from_obj(obj: Any, errors: list[str], warnings: list[str]) -> TopicsData | None:
    if obj is None:
        return None
    if not isinstance(obj, dict):
        errors.append("'topics_data' must be an object.")
        return None
    try:
        topics = [Topic(**t) for t in obj.get("topics", [])]
        coaches = [Coach(**c) for c in obj.get("coaches", [])]
        departments = [Department(**d) for d in obj.get("departments", [])]
    except (TypeError, KeyError) as exc:
        errors.append(f"topics_data is malformed: {exc}")
        return None
    report = _report_from_obj(obj.get("report"))
    kwargs: dict[str, Any] = {
        "topics": topics,
        "coaches": coaches,
        "departments": departments,
        "survey_code_map": dict(obj.get("survey_code_map") or {}),
        "errors": _report_of(report)[0],
        "warnings": _report_of(report)[1],
    }
    known = {f.name for f in dataclasses.fields(TopicsData)}
    try:
        return TopicsData(**{k: v for k, v in kwargs.items() if k in known})
    except TypeError as exc:
        errors.append(f"Could not rebuild topics data: {exc}")
        return None


def _student_from_obj(obj: Any) -> Student:
    if not isinstance(obj, dict):
        raise TypeError("not an object")
    data = dict(obj)
    data["preferences"] = tuple(str(t) for t in data.get("preferences", []))
    data["pref_tiers"] = tuple(int(t) for t in data.get("pref_tiers") or ())
    data["banned_topics"] = tuple(str(t) for t in data.get("banned_topics", []))
    data["cost_overrides"] = {str(k): int(v) for k, v in (data.get("cost_overrides") or {}).items()}
    data["forced_topic"] = (
        str(data["forced_topic"]) if data.get("forced_topic") is not None else None
    )
    data["max_rank"] = int(data["max_rank"]) if data.get("max_rank") is not None else None
    return Student(**data)


def _assignment_from_obj(obj: Any) -> Assignment:
    if not isinstance(obj, dict):
        raise TypeError("not an object")
    data = dict(obj)
    return Assignment(
        student_id=str(data["student_id"]),
        topic_id=str(data["topic_id"]),
        preference_rank=int(data["preference_rank"])
        if data.get("preference_rank") is not None
        else None,
        effective_cost=int(data["effective_cost"]),
        forced=bool(data.get("forced", False)),
        via_topic_overflow=bool(data.get("via_topic_overflow", False)),
        via_coach_overflow=bool(data.get("via_coach_overflow", False)),
        coach_id=str(data["coach_id"]) if data.get("coach_id") else None,
    )


def _run_from_obj(obj: Any) -> RunRecord:
    if not isinstance(obj, dict):
        raise TypeError("not an object")
    assignments = [_assignment_from_obj(a) for a in obj.get("assignments", [])]
    unassigned = []
    for pair in obj.get("unassigned", []):
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise TypeError("unassigned entries must be [student_id, reason] pairs")
        unassigned.append((str(pair[0]), str(pair[1])))
    metrics = AllocationMetrics(**obj.get("metrics", {}))
    config = AllocationConfig.from_dict(obj.get("config") or {})
    return RunRecord(
        id=str(obj["id"]),
        label=str(obj["label"]),
        created=str(obj["created"]),
        config=config,
        assignments=assignments,
        unassigned=unassigned,
        metrics=metrics,
        objective=(float(obj["objective"]) if obj.get("objective") is not None else None),
        status=str(obj.get("status", "unknown")),
        epsilon_phase2=bool(obj.get("epsilon_phase2", False)),
        leximin_applied=bool(obj.get("leximin_applied", False)),
        leximin_passes=int(obj.get("leximin_passes", 0)),
        solve_time_sec=float(obj.get("solve_time_sec", 0.0)),
    )
