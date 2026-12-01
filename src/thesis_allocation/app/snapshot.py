from __future__ import annotations

import dataclasses
import json
from datetime import UTC, datetime
from typing import Any

from thesis_allocation.app.session import (
    DashboardState,
    PageState,
)
from thesis_allocation.app.snapshot_codec import (
    _active_run_from_obj,
    _active_run_obj,
    _assignment_from_obj,
    _capacity_report_from_obj,
    _config_from_obj,
    _config_obj,
    _dataclass_obj,
    _locked_assignments_from_obj,
    _locked_assignments_obj,
    _manual_edits_from_obj,
    _manual_edits_obj,
    _overrides_report_from_obj,
    _report,
    _report_obj,
    _runs_from_obj,
    _runs_obj,
    _StateCodec,
    _students_from_obj,
    _students_obj,
    _survey_report_from_obj,
    _topics_data_field_from_obj,
    _topics_data_obj,
    _uploads_from_obj,
    _uploads_obj,
)
from thesis_allocation.app.snapshot_pages import (
    _pages_from_obj,
    _pages_obj,
)
from thesis_allocation.io import ParseReport

__all__ = [
    "parse_snapshot",
    "snapshot_state",
    "_SNAPSHOT_FORMAT",
    "_SNAPSHOT_VERSION",
    "_STATE_CODECS",
    "_state_to_obj",
    "_state_from_obj",
    "_assignment_from_obj",
    "_dataclass_obj",
]

_SNAPSHOT_FORMAT = "thesis-allocation-session"

_SNAPSHOT_VERSION = 3


def snapshot_state(state: DashboardState, pages: PageState) -> bytes:
    payload = {
        "format": _SNAPSHOT_FORMAT,
        "version": _SNAPSHOT_VERSION,
        "saved": datetime.now(UTC).isoformat(timespec="seconds"),
        "state": _state_to_obj(state),
        "pages": _pages_obj(pages),
    }
    return json.dumps(payload, indent=1, ensure_ascii=False, allow_nan=False).encode("utf-8")


def parse_snapshot(data: bytes) -> tuple[DashboardState, PageState, ParseReport]:
    errors: list[str] = []
    warnings: list[str] = []

    try:
        payload = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return DashboardState(), PageState(), _report(errors=[f"Not valid JSON: {exc}"])
    if not isinstance(payload, dict):
        return (
            DashboardState(),
            PageState(),
            _report(errors=["Snapshot root must be a JSON object."]),
        )
    if payload.get("format") != _SNAPSHOT_FORMAT:
        return (
            DashboardState(),
            PageState(),
            _report(errors=[f"Not a {_SNAPSHOT_FORMAT!r} snapshot file."]),
        )
    if payload.get("version") != _SNAPSHOT_VERSION:
        warnings.append(
            f"Snapshot version {payload.get('version')!r}, "
            f"expected {_SNAPSHOT_VERSION}: loading best-effort."
        )
    raw = payload.get("state")
    if not isinstance(raw, dict):
        return DashboardState(), PageState(), _report(errors=["Snapshot holds no 'state' object."])

    errors, state_warnings, state = _state_from_obj(raw)
    warnings += state_warnings
    pages = _pages_from_obj(payload.get("pages"), errors)
    return state, pages, _report(errors=errors, warnings=warnings)


_STATE_CODECS: dict[str, _StateCodec] = {
    f.name: codec
    for f, codec in zip(
        dataclasses.fields(DashboardState),
        (
            _StateCodec(_uploads_obj, _uploads_from_obj),
            _StateCodec(_students_obj, _students_from_obj),
            _StateCodec(_report_obj, _survey_report_from_obj),
            _StateCodec(_topics_data_obj, _topics_data_field_from_obj),
            _StateCodec(_report_obj, _capacity_report_from_obj),
            _StateCodec(_report_obj, _overrides_report_from_obj),
            _StateCodec(_config_obj, _config_from_obj),
            _StateCodec(_runs_obj, _runs_from_obj),
            _StateCodec(_active_run_obj, _active_run_from_obj),
            _StateCodec(_manual_edits_obj, _manual_edits_from_obj),
            _StateCodec(_locked_assignments_obj, _locked_assignments_from_obj),
        ),
        strict=True,
    )
}


# INVARIANT: the snapshot wire format is frozen. Every codec in _STATE_CODECS
# must keep producing today's keys and shapes, or older snapshots stop restoring.
def _state_to_obj(state: DashboardState) -> dict[str, Any]:
    return {
        f.name: _STATE_CODECS[f.name].to_obj(getattr(state, f.name))
        for f in dataclasses.fields(DashboardState)
    }


def _state_from_obj(raw: dict[str, Any]) -> tuple[list[str], list[str], DashboardState]:
    errors: list[str] = []
    warnings: list[str] = []
    state = DashboardState()
    for f in dataclasses.fields(DashboardState):
        _STATE_CODECS[f.name].from_obj(raw.get(f.name), state, errors, warnings)
    unknown = sorted(set(raw) - set(_STATE_CODECS))
    if unknown:
        warnings.append("Ignored unknown snapshot keys: " + ", ".join(unknown))
    return errors, warnings, state
