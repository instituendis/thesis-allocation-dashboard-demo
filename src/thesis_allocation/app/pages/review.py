from __future__ import annotations

from typing import Any

import streamlit as st

from thesis_allocation.app import session as sess
from thesis_allocation.app.main import page_exists, page_object
from thesis_allocation.app.review_parts.adjust import render_manual_adjustment
from thesis_allocation.app.review_parts.context import ReviewContext, effective_assignments
from thesis_allocation.app.review_parts.detail import (
    render_assignment_table,
    render_student_detail,
)
from thesis_allocation.app.review_parts.locks import render_locks
from thesis_allocation.app.review_parts.ods import render_ods_validation
from thesis_allocation.engine.attribution import resolve_supervision
from thesis_allocation.engine.config import AllocationConfig
from thesis_allocation.engine.entities import Assignment, Student, Topic
from thesis_allocation.engine.explain import StudentExplanation, explain_allocation
from thesis_allocation.engine.labels import shorten
from thesis_allocation.engine.metrics import compute_metrics
from thesis_allocation.engine.results import AllocationMetrics

state = sess.get_state()
active = sess.active_record(state)
td = state.topics_data


def topic_map() -> dict[str, Topic]:
    return {t.topic_id: t for t in (td.topics if td else [])}


def student_map() -> dict[str, Student]:
    return {s.student_id: s for s in (state.students or [])}


def _explanations_for(
    rows: tuple[tuple[Any, ...], ...], cfg_data: dict[str, Any]
) -> dict[str, StudentExplanation]:
    assignments = [Assignment(*row) for row in rows]
    return explain_allocation(
        list(students.values()),
        td.topics,
        td.coaches,
        td.departments,
        assignments,
        AllocationConfig.from_dict(cfg_data),
    )


@st.cache_data
def _cached_explanations(
    run_id: str,
    rows: tuple[tuple[Any, ...], ...],
    cfg_data: dict[str, Any],
    inputs_key: tuple[Any, ...],
) -> dict[str, StudentExplanation]:
    return _explanations_for(rows, cfg_data)


st.title("🔍 Review & Adjust")
if active is None or not state.students or td is None:
    st.info("Review needs an active run with parsed data — allocate first.")
    if page_exists("allocate"):
        st.page_link(page_object("allocate"), label="Go to Allocate")
    st.stop()

topics = topic_map()
students = student_map()
coach_names = {c.coach_id: c.name for c in td.coaches}
coach_capacities = {c.coach_id: c.capacity for c in td.coaches}


edited_mode = state.manual_edits is not None
undo_depth = len(sess.undo_stack())
banner_col, undo_col = st.columns([4, 1])
with banner_col:
    st.caption(
        f"Active run: **{active.label}**"
        + (" · ✏️ **manual edits active**" if edited_mode else "")
        + (f" · ↩️ undo stack: {undo_depth}" if undo_depth else "")
    )
with undo_col:
    if st.button("↩️ Undo last edit", disabled=not undo_depth, key="ta_review_undo"):
        popped = sess.undo_stack().pop()
        state.manual_edits = list(popped) if popped else None
        sess.flash(
            "Undid last edit — the previous allocation is shown again."
            if popped
            else "Back to the run's allocation; the active run's assignments are shown again.",
            "success",
        )
        st.rerun()

ctx = ReviewContext(
    state=state,
    active=active,
    td=td,
    topics=topics,
    students=students,
    coach_names=coach_names,
    coach_capacities=coach_capacities,
    effective_topic_of={a.student_id: a.topic_id for a in effective_assignments(state, active)},
    effective_supervision=resolve_supervision(
        effective_assignments(state, active), topics, coach_capacities
    ),
    edited_mode=edited_mode,
    unassigned_ids=[sid for sid, _ in active.unassigned],
)
render_locks(ctx)

if edited_mode:
    try:
        live_metrics: AllocationMetrics | None = compute_metrics(
            state.students,
            td.topics,
            td.coaches,
            td.departments,
            state.manual_edits,
            costs=state.config.costs,
        )
    except Exception as exc:
        live_metrics = None
        detail = shorten(repr(exc), 200)
        st.warning(f"Metrics for the edited allocation could not be recomputed: {detail}")
else:
    live_metrics = active.metrics

shown = live_metrics if live_metrics is not None else active.metrics
m1, m2, m3, m4, m5 = st.columns(5)
m1.metric("Assigned", f"{shown.n_assigned}/{shown.n_students}")
m2.metric("Unassigned", shown.n_unassigned)
m3.metric("Top-1", "—" if shown.top1_pct is None else f"{shown.top1_pct:.0f}%")
m4.metric("Mean rank", "—" if shown.mean_rank is None else f"{shown.mean_rank:.2f}")
m5.metric("Cost Gini", f"{shown.gini_effective_cost:.3f}")
if shown.coach_attribution_warnings:
    with st.expander(
        f"ℹ️ Coach attribution notes ({len(shown.coach_attribution_warnings)})", expanded=False
    ):
        st.caption(
            "Every student counts for exactly one supervising coach. Where an assignment "
            "records none (or one who does not supervise its topic), the first supervising "
            "coach with room is counted."
        )
        for note in shown.coach_attribution_warnings:
            st.caption(note)

render_assignment_table(ctx)
explanations = _cached_explanations(
    active.id,
    sess.hashable_rows(effective_assignments(state, active)),
    active.config.to_dict(),
    sess.parsed_inputs_key(state),
)
detail_student_id = render_student_detail(ctx, explanations)

render_manual_adjustment(ctx, detail_student_id)
render_ods_validation(ctx)
