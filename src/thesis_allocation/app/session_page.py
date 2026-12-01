from __future__ import annotations

import secrets
from typing import Any

import streamlit as st

from thesis_allocation.app.grid_job import GridJob
from thesis_allocation.app.session_state import (
    PageState,
)
from thesis_allocation.engine.grid_search import GridSearchReport

_RESTORE_NONCE_KEY = "_ta_restore_nonce"

_GRID_CACHE_KEY = "ta_grid_cache"

_GRID_REPORT_ID_KEY = "ta_grid_report_id"

_GRID_JOB_KEY = "ta_grid_job"

_GRID_BENCH_KEY = "ta_grid_bench"

_SALT_KEY = "_viz_report_salt"


def restore_nonce() -> int:
    return int(st.session_state.get(_RESTORE_NONCE_KEY, 0))


def bump_restore_nonce() -> int:
    nonce = restore_nonce() + 1
    st.session_state[_RESTORE_NONCE_KEY] = nonce
    return nonce


def grid_cache() -> dict[str, GridSearchReport]:
    cache = st.session_state.get(_GRID_CACHE_KEY)
    if not isinstance(cache, dict):
        cache = {}
        st.session_state[_GRID_CACHE_KEY] = cache
    return cache


def grid_report_id() -> str | None:
    report_id = st.session_state.get(_GRID_REPORT_ID_KEY)
    return report_id if isinstance(report_id, str) else None


def set_grid_report_id(report_id: str) -> None:
    st.session_state[_GRID_REPORT_ID_KEY] = report_id


def grid_job() -> GridJob | None:
    job = st.session_state.get(_GRID_JOB_KEY)
    return job if isinstance(job, GridJob) else None


def set_grid_job(job: GridJob | None) -> None:
    if job is None:
        st.session_state.pop(_GRID_JOB_KEY, None)
    else:
        st.session_state[_GRID_JOB_KEY] = job


def grid_bench() -> tuple[float, int] | None:
    bench = st.session_state.get(_GRID_BENCH_KEY)
    return bench if isinstance(bench, tuple) and len(bench) == 2 else None


def set_grid_bench(bench: tuple[float, int]) -> None:
    st.session_state[_GRID_BENCH_KEY] = bench


def report_salt() -> str:
    salt = st.session_state.get(_SALT_KEY)
    if not isinstance(salt, str):
        salt = secrets.token_hex(8)
        st.session_state[_SALT_KEY] = salt
    return salt


def page_state() -> PageState:
    cache = st.session_state.get(_GRID_CACHE_KEY)
    report_id = st.session_state.get(_GRID_REPORT_ID_KEY)
    bench = st.session_state.get(_GRID_BENCH_KEY)
    salt = st.session_state.get(_SALT_KEY)
    return PageState(
        grid_cache=dict(cache) if isinstance(cache, dict) else {},
        grid_report_id=report_id if isinstance(report_id, str) else None,
        grid_bench=bench if isinstance(bench, tuple) and len(bench) == 2 else None,
        report_salt=salt if isinstance(salt, str) else None,
    )


def _put_or_clear(key: str, value: Any) -> None:
    if value is None:
        st.session_state.pop(key, None)
    else:
        st.session_state[key] = value


def _restore_pages(pages: PageState) -> None:
    st.session_state[_GRID_CACHE_KEY] = pages.grid_cache
    _put_or_clear(_GRID_REPORT_ID_KEY, pages.grid_report_id)
    _put_or_clear(_GRID_BENCH_KEY, pages.grid_bench)
    _put_or_clear(_SALT_KEY, pages.report_salt)
    st.session_state.pop(_GRID_JOB_KEY, None)
