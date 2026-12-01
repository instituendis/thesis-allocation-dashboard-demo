from __future__ import annotations

from typing import Any

import streamlit as st

from thesis_allocation.app.session_edits import (
    _UNDO_STACK_KEY,
    UNDO_STACK_LIMIT,
    LockedSolveInputs,
    SkippedLock,
    clear_undo,
    lock_assignment,
    locked_solve_inputs,
    push_undo,
    undo_stack,
    unlock_assignment,
)
from thesis_allocation.app.session_inputs import (
    InputStatus,
    _normalise_topic_refs,
    _parsable,
    _reapply_overrides,
    _rederive,
    apply_adjustments,
    clear_capacities,
    clear_overrides,
    hashable_rows,
    ingest_capacities,
    ingest_overrides,
    ingest_survey,
    ingest_topics,
    input_status,
    missing_inputs,
    parsed_inputs_key,
    survey_reupload_students,
)
from thesis_allocation.app.session_page import (
    _GRID_BENCH_KEY,
    _GRID_CACHE_KEY,
    _GRID_JOB_KEY,
    _GRID_REPORT_ID_KEY,
    _RESTORE_NONCE_KEY,
    _SALT_KEY,
    _put_or_clear,
    _restore_pages,
    bump_restore_nonce,
    grid_bench,
    grid_cache,
    grid_job,
    grid_report_id,
    page_state,
    report_salt,
    restore_nonce,
    set_grid_bench,
    set_grid_job,
    set_grid_report_id,
)
from thesis_allocation.app.session_runs import (
    EffectiveAllocation,
    activate_run,
    active_record,
    copy_config,
    delete_run,
    effective_allocation,
    record_run,
    run_id,
)
from thesis_allocation.app.session_samples import (
    _DEMO_PRELOADED_KEY,
    DEMO_DEFAULT_SET,
    EXTRA_SETS_FILE,
    REPO_ROOT,
    SAMPLE_SETS,
    SURVEY_UPLOAD_KEY,
    UPLOAD_SAMPLES,
    _extra_sets,
    discard_survey_upload,
    has_own_upload,
    preload_demo,
    sample_sets,
    samples_dir,
)
from thesis_allocation.app.session_state import (
    _FLASH_KEY,
    _FLASH_KINDS,
    _STATE_KEY,
    FLASH_LIST_LIMIT,
    DashboardState,
    PageState,
    RunRecord,
    Uploads,
    flash,
    get_state,
    join_capped,
    render_flashes,
)
from thesis_allocation.io import ParseReport

__all__ = [
    "_STATE_KEY",
    "_FLASH_KEY",
    "_FLASH_KINDS",
    "Uploads",
    "RunRecord",
    "DashboardState",
    "PageState",
    "get_state",
    "flash",
    "render_flashes",
    "FLASH_LIST_LIMIT",
    "join_capped",
    "run_id",
    "copy_config",
    "active_record",
    "EffectiveAllocation",
    "effective_allocation",
    "record_run",
    "activate_run",
    "delete_run",
    "_UNDO_STACK_KEY",
    "lock_assignment",
    "unlock_assignment",
    "SkippedLock",
    "LockedSolveInputs",
    "locked_solve_inputs",
    "UNDO_STACK_LIMIT",
    "undo_stack",
    "push_undo",
    "clear_undo",
    "InputStatus",
    "input_status",
    "missing_inputs",
    "hashable_rows",
    "parsed_inputs_key",
    "ingest_survey",
    "survey_reupload_students",
    "ingest_topics",
    "ingest_capacities",
    "clear_capacities",
    "_parsable",
    "_normalise_topic_refs",
    "_rederive",
    "ingest_overrides",
    "clear_overrides",
    "apply_adjustments",
    "_reapply_overrides",
    "REPO_ROOT",
    "samples_dir",
    "SAMPLE_SETS",
    "EXTRA_SETS_FILE",
    "DEMO_DEFAULT_SET",
    "_DEMO_PRELOADED_KEY",
    "_extra_sets",
    "sample_sets",
    "preload_demo",
    "has_own_upload",
    "UPLOAD_SAMPLES",
    "SURVEY_UPLOAD_KEY",
    "discard_survey_upload",
    "_RESTORE_NONCE_KEY",
    "_GRID_CACHE_KEY",
    "_GRID_REPORT_ID_KEY",
    "_GRID_JOB_KEY",
    "_GRID_BENCH_KEY",
    "_SALT_KEY",
    "restore_nonce",
    "bump_restore_nonce",
    "grid_cache",
    "grid_report_id",
    "set_grid_report_id",
    "grid_job",
    "set_grid_job",
    "grid_bench",
    "set_grid_bench",
    "report_salt",
    "page_state",
    "_put_or_clear",
    "_restore_pages",
    "snapshot_state",
    "restore_state",
]


def snapshot_state(state: DashboardState | None = None, pages: PageState | None = None) -> bytes:
    from thesis_allocation.app import snapshot

    return snapshot.snapshot_state(
        state if state is not None else get_state(),
        pages if pages is not None else page_state(),
    )


def restore_state(data: bytes) -> ParseReport:
    from thesis_allocation.app import snapshot

    state, pages, report = snapshot.parse_snapshot(data)
    if report.errors:
        return report
    st.session_state[_STATE_KEY] = state
    st.session_state[_FLASH_KEY] = []
    clear_undo()
    _restore_pages(pages)
    return report


_SNAPSHOT_WIRE_NAMES = frozenset(
    {
        "_SNAPSHOT_FORMAT",
        "_SNAPSHOT_VERSION",
        "_STATE_CODECS",
        "_state_to_obj",
        "_state_from_obj",
        "_assignment_from_obj",
        "_dataclass_obj",
    }
)


def __getattr__(name: str) -> Any:
    if name in _SNAPSHOT_WIRE_NAMES:
        from thesis_allocation.app import snapshot

        return getattr(snapshot, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
