from __future__ import annotations

from dataclasses import dataclass, field

import streamlit as st

from thesis_allocation.engine.config import AllocationConfig
from thesis_allocation.engine.entities import Assignment, Student
from thesis_allocation.engine.grid_search import GridSearchReport
from thesis_allocation.engine.results import AllocationMetrics
from thesis_allocation.io import ParseReport
from thesis_allocation.io.topics import TopicsData

_STATE_KEY = "ta"

_FLASH_KEY = "_ta_flashes"

_FLASH_KINDS = {"info": st.info, "success": st.success, "warning": st.warning, "error": st.error}


@dataclass
class Uploads:
    survey: tuple[str, bytes] | None = None
    topics: tuple[str, bytes] | None = None
    overrides: tuple[str, bytes] | None = None
    capacity: tuple[str, bytes] | None = None


@dataclass
class RunRecord:
    id: str
    label: str
    created: str
    config: AllocationConfig
    assignments: list[Assignment]
    unassigned: list[tuple[str, str]]
    metrics: AllocationMetrics
    objective: float | None
    status: str
    epsilon_phase2: bool = False
    leximin_applied: bool = False
    leximin_passes: int = 0
    solve_time_sec: float = 0.0


@dataclass
class DashboardState:
    uploads: Uploads = field(default_factory=Uploads)
    students: list[Student] | None = None
    survey_report: ParseReport | None = None
    topics_data: TopicsData | None = None
    capacity_report: ParseReport | None = None
    overrides_report: ParseReport | None = None
    config: AllocationConfig = field(default_factory=AllocationConfig.default)
    runs: list[RunRecord] = field(default_factory=list)
    active_run: str | None = None
    manual_edits: list[Assignment] | None = None
    locked_assignments: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class PageState:
    grid_cache: dict[str, GridSearchReport] = field(default_factory=dict)
    grid_report_id: str | None = None
    grid_bench: tuple[float, int] | None = None
    report_salt: str | None = None


def get_state() -> DashboardState:
    state = st.session_state.get(_STATE_KEY)
    if not isinstance(state, DashboardState):
        state = DashboardState()
        st.session_state[_STATE_KEY] = state
    return state


def flash(msg: str, kind: str = "info") -> None:
    queue = list(st.session_state.get(_FLASH_KEY, []))
    queue.append((kind, msg))
    st.session_state[_FLASH_KEY] = queue


def render_flashes() -> None:
    for kind, msg in st.session_state.get(_FLASH_KEY, []):
        _FLASH_KINDS.get(kind, st.info)(msg)
    st.session_state[_FLASH_KEY] = []


FLASH_LIST_LIMIT = 3


def join_capped(items: list[str], pointer: str = " — see the report below") -> str:
    shown = items[:FLASH_LIST_LIMIT]
    message = " ".join(shown)
    remaining = len(items) - len(shown)
    if remaining:
        message += f" and {remaining} more{pointer}"
    return message
