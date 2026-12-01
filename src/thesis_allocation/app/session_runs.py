from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import uuid4

from thesis_allocation.app.session_edits import (
    clear_undo,
)
from thesis_allocation.app.session_state import (
    DashboardState,
    RunRecord,
)
from thesis_allocation.engine.config import AllocationConfig
from thesis_allocation.engine.entities import Assignment
from thesis_allocation.engine.metrics import compute_metrics
from thesis_allocation.engine.results import AllocationMetrics, SolverResult


def run_id() -> str:
    return uuid4().hex[:12]


def copy_config(cfg: AllocationConfig) -> AllocationConfig:
    return AllocationConfig.from_dict(cfg.to_dict())


def active_record(state: DashboardState) -> RunRecord | None:
    if state.active_run is None:
        return None
    return next((run for run in state.runs if run.id == state.active_run), None)


@dataclass(frozen=True)
class EffectiveAllocation:
    assignments: list[Assignment]
    label: str
    config: AllocationConfig
    metrics: AllocationMetrics | None
    edited: bool
    run: RunRecord | None


def effective_allocation(state: DashboardState) -> EffectiveAllocation | None:
    run = active_record(state)
    config = run.config if run is not None else state.config
    if state.manual_edits:
        label = f"manual edits (base run: {run.label})" if run is not None else "manual edits"
        td = state.topics_data
        metrics = (
            compute_metrics(
                state.students,
                td.topics,
                td.coaches,
                td.departments,
                state.manual_edits,
                costs=config.costs,
            )
            if state.students is not None and td is not None
            else (run.metrics if run is not None else None)
        )
        return EffectiveAllocation(state.manual_edits, label, config, metrics, True, run)
    if run is not None:
        label = f"run: {run.label}"
        return EffectiveAllocation(run.assignments, label, config, run.metrics, False, run)
    return None


def record_run(state: DashboardState, result: SolverResult) -> RunRecord:
    td = state.topics_data
    assert state.students is not None and td is not None, "record_run needs parsed inputs"
    now = datetime.now()
    record = RunRecord(
        id=run_id(),
        label=f"Run {len(state.runs) + 1} · {now:%Y-%m-%d %H:%M:%S}",
        created=now.isoformat(timespec="seconds"),
        config=copy_config(state.config),
        assignments=list(result.assignments),
        unassigned=list(result.unassigned),
        metrics=compute_metrics(
            state.students,
            td.topics,
            td.coaches,
            td.departments,
            result.assignments,
            costs=state.config.costs,
        ),
        objective=result.objective,
        status=result.status,
        epsilon_phase2=result.epsilon_phase2,
        leximin_applied=result.leximin_applied,
        leximin_passes=result.leximin_passes,
        solve_time_sec=result.solve_time_sec,
    )
    state.runs.append(record)
    state.active_run = record.id
    state.manual_edits = None
    clear_undo()
    return record


def activate_run(state: DashboardState, run_id: str) -> bool:
    if not any(run.id == run_id for run in state.runs):
        return False
    if state.active_run != run_id:
        state.active_run = run_id
        state.manual_edits = None
        clear_undo()
    return True


def delete_run(state: DashboardState, run_id: str) -> None:
    state.runs = [run for run in state.runs if run.id != run_id]
    if state.active_run == run_id:
        state.active_run = state.runs[-1].id if state.runs else None
        state.manual_edits = None
        clear_undo()
