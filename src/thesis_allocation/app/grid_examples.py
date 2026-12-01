from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from thesis_allocation.app.session_inputs import parsed_inputs_key
from thesis_allocation.app.session_state import DashboardState
from thesis_allocation.app.snapshot_pages import _grid_report_from_obj, _grid_report_obj
from thesis_allocation.engine.grid_search import GridSearchReport

__all__ = [
    "EXAMPLE_FORMAT",
    "EXAMPLE_GLOB",
    "EXAMPLE_PREFIX",
    "GridExample",
    "example_bytes",
    "find_example",
    "inputs_fingerprint",
    "is_example_id",
    "load_example",
]

EXAMPLE_FORMAT = "thesis-allocation-grid-example"
EXAMPLE_VERSION = 1
EXAMPLE_GLOB = "grid-example-*.json"
EXAMPLE_PREFIX = "example-"


@dataclass(frozen=True)
class GridExample:
    report: GridSearchReport
    fingerprint: str
    sample_set: str
    cores: int

    @property
    def label(self) -> str:
        return f"{len(self.report.results)} settings, on {self.cores} workstation cores"


def inputs_fingerprint(state: DashboardState) -> str:
    payload = {"inputs": parsed_inputs_key(state), "config": state.config.to_dict()}
    text = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def example_bytes(report: GridSearchReport, fingerprint: str, sample_set: str, cores: int) -> bytes:
    payload: dict[str, Any] = {
        "format": EXAMPLE_FORMAT,
        "version": EXAMPLE_VERSION,
        "sample_set": sample_set,
        "inputs_fingerprint": fingerprint,
        "cores": cores,
        "report": _grid_report_obj(report),
    }
    return (json.dumps(payload, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")


def load_example(path: Path) -> GridExample | None:
    try:
        stamp = path.stat().st_mtime_ns
    except OSError:
        return None
    return _load_cached(str(path), stamp)


@lru_cache(maxsize=8)
def _load_cached(path: str, _stamp: int) -> GridExample | None:
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        if payload.get("format") != EXAMPLE_FORMAT:
            return None
        return GridExample(
            report=_grid_report_from_obj(payload["report"]),
            fingerprint=str(payload["inputs_fingerprint"]),
            sample_set=str(payload.get("sample_set", "")),
            cores=int(payload.get("cores", 0)),
        )
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return None


def find_example(state: DashboardState, folder: Path) -> tuple[str, GridExample] | None:
    if state.students is None or state.topics_data is None or not folder.is_dir():
        return None
    fingerprint = inputs_fingerprint(state)
    for path in sorted(folder.glob(EXAMPLE_GLOB)):
        example = load_example(path)
        if example is not None and not example.report.legacy and example.fingerprint == fingerprint:
            return EXAMPLE_PREFIX + path.stem, example
    return None


def is_example_id(report_id: str | None) -> bool:
    return report_id is not None and report_id.startswith(EXAMPLE_PREFIX)
