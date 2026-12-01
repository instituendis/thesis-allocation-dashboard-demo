from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import streamlit as st

from thesis_allocation.app import demo
from thesis_allocation.app import session as sess
from thesis_allocation.engine.config import AllocationConfig

APP_DIR = Path(__file__).parent


@dataclass(frozen=True)
class PageSpec:
    key: str
    title: str
    icon: str
    path: str


PAGE_REGISTRY: tuple[PageSpec, ...] = (
    PageSpec("home", "Home", "🏠", "pages/home.py"),
    PageSpec("upload", "Upload & Validate", "📤", "pages/upload.py"),
    PageSpec("explorer", "Data Explorer", "🧭", "pages/explorer.py"),
    PageSpec("configure", "Configure", "⚙️", "pages/configure.py"),
    PageSpec("grid_search", "Grid Search", "🔎", "pages/grid_search.py"),
    PageSpec("allocate", "Allocate", "🚀", "pages/allocate.py"),
    PageSpec("analysis", "Analysis", "📈", "pages/analysis.py"),
    PageSpec("review", "Review & Adjust", "🔍", "pages/review.py"),
    PageSpec("visualisations", "Visualisations", "📊", "pages/visualisations.py"),
    PageSpec("compare", "Compare Runs", "⚖️", "pages/compare.py"),
    PageSpec("export", "Export", "📦", "pages/export.py"),
)


def page_spec(key: str) -> PageSpec:
    for spec in PAGE_REGISTRY:
        if spec.key == key:
            return spec
    raise KeyError(f"Unknown page {key!r}")


def page_exists(key: str) -> bool:
    return (APP_DIR / page_spec(key).path).is_file()


_PAGE_OBJECTS: dict[str, st.Page] = {}


def page_object(key: str, default: bool = False) -> st.Page:
    if key not in _PAGE_OBJECTS:
        spec = page_spec(key)
        _PAGE_OBJECTS[key] = st.Page(
            APP_DIR / spec.path, title=spec.title, icon=spec.icon, default=default
        )
    return _PAGE_OBJECTS[key]


def build_navigation() -> list[st.Page]:
    pages: list[st.Page] = []
    for spec in PAGE_REGISTRY:
        if not page_exists(spec.key):
            continue
        pages.append(page_object(spec.key, default=spec.key == "home"))
    return pages or [page_object("home", default=True)]


def config_summary(cfg: AllocationConfig) -> str:
    max_rank = cfg.rank_limits.max_rank
    dept_max = cfg.capacity.dept_max_mode if cfg.capacity.enforce_dept_max else "off"
    return (
        f"Rank costs {list(cfg.costs.rank_costs)} · unranked "
        f"{cfg.costs.unranked_cost} · max rank {'any' if max_rank is None else max_rank}"
        f" · topic overflow "
        f"{'on' if cfg.capacity.allow_topic_overflow else 'off'} · coach overflow "
        f"{'on' if cfg.capacity.allow_coach_overflow else 'off'} · dept min "
        f"{cfg.capacity.dept_min_mode} · dept max {dept_max}"
        f" · time limit {cfg.solver.time_limit_sec}s"
    )


def fmt_duration(seconds: float) -> str:
    seconds = max(int(round(seconds)), 1)
    if seconds < 90:
        return f"~{seconds} s"
    minutes, sec = divmod(seconds, 60)
    if minutes < 90:
        return f"~{minutes} min {sec:02d} s" if sec else f"~{minutes} min"
    hours, minutes = divmod(minutes, 60)
    return f"~{hours} h {minutes:02d} min"


def phase2_cells(run: sess.RunRecord) -> tuple[str, str]:
    if not run.config.solver.epsilon_suboptimal:
        balance = "—"
    else:
        balance = "kept" if run.epsilon_phase2 else "rolled back"
    if not run.config.solver.leximin_phase2:
        leximin = "—"
    elif run.leximin_applied:
        leximin = f"leximin: {run.leximin_passes} pass(es)"
    else:
        leximin = "rolled back"
    return balance, leximin


def balance_phase_cell(run: sess.RunRecord) -> str:
    return phase2_cells(run)[0]


def leximin_cell(run: sess.RunRecord) -> str:
    return phase2_cells(run)[1]


def require_inputs(state: sess.DashboardState, *, message: str) -> sess.InputStatus:
    status = sess.input_status(state)
    if not status.ready:
        st.info(message)
        if page_exists("upload"):
            st.page_link(page_object("upload"), label="Go to Upload & Validate")
        st.stop()
    for error in status.errors:
        st.error(error)
    if status.errors:
        st.error(
            "Allocation is blocked until the data errors above are fixed — see the Upload page."
        )
        st.stop()
    return status


def require_run(state: sess.DashboardState, *, message: str) -> sess.RunRecord:
    run = sess.active_record(state)
    if run is None:
        st.info(message)
        if page_exists("allocate"):
            st.page_link(page_object("allocate"), label="Go to Allocate")
        st.stop()
    return run


def render_stats(slot: st.DeltaGenerator) -> None:
    state = sess.get_state()
    with slot.container():
        st.caption("**Session data**")
        n_students = len(state.students or [])
        n_topics = len(state.topics_data.topics) if state.topics_data is not None else 0
        col1, col2 = st.columns(2)
        col1.metric("Students", n_students)
        col2.metric("Topics", n_topics)
        active = sess.active_record(state)
        if active is not None:
            edited = " · *edited*" if state.manual_edits is not None else ""
            st.caption(f"Active run: {active.label}{edited}")
            st.caption(
                f"Status: `{active.status}` · assigned "
                f"{active.metrics.n_assigned}/{active.metrics.n_students}"
            )
        else:
            st.caption("No active run yet.")


def render_session_controls() -> None:
    st.markdown("**💾 Session**")
    live_state = sess.get_state()
    live_pages = sess.page_state()
    st.download_button(
        "⬇️ Download snapshot",
        data=lambda: sess.snapshot_state(live_state, pages=live_pages),
        file_name=f"thesis_allocation_session_{datetime.now():%Y%m%d_%H%M}.json",
        mime="application/json",
        help="Save uploads, parsed data, configuration and the full run history "
        "as a JSON file on your computer. Nothing is stored on the server.",
    )
    nonce = sess.restore_nonce()
    uploaded = st.file_uploader(
        "⬆️ Restore snapshot",
        type=["json"],
        key=f"ta_restore_upload_{nonce}",
        help="Replace this session with a file from 'Download snapshot'.",
    )
    if uploaded is None:
        return
    report = sess.restore_state(uploaded.getvalue())
    sess.bump_restore_nonce()
    if report.errors:
        sess.flash(
            f"Could not restore the snapshot: {sess.join_capped(report.errors, pointer='')}",
            "error",
        )
    else:
        note = sess.join_capped(report.warnings, pointer="")
        sess.flash(
            f"Session restored from {uploaded.name}. {note}".strip(),
            "warning" if report.warnings else "success",
        )
    st.rerun()


def render_sidebar() -> st.DeltaGenerator:
    with st.sidebar:
        st.markdown("### 🎓 Thesis Allocation")
        if demo.demo_mode():
            st.info(demo.BANNER_TEXT)
            if sess.has_own_upload(sess.get_state()):
                st.caption("You are working with your own uploaded data.")
        render_session_controls()
        sess.render_flashes()
        st.markdown("---")
        stats_slot = st.empty()
    render_stats(stats_slot)
    return stats_slot


def main() -> None:
    st.set_page_config(page_title="Thesis Allocation", page_icon="🎓", layout="wide")
    page = st.navigation(build_navigation())
    sess.preload_demo(sess.get_state())
    stats_slot = render_sidebar()
    page.run()
    render_stats(stats_slot)


if __name__ == "__main__":
    main()
