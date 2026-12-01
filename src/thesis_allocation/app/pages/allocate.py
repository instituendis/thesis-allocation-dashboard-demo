from __future__ import annotations

import pandas as pd
import streamlit as st

from thesis_allocation.app import session as sess
from thesis_allocation.app.main import (
    balance_phase_cell,
    config_summary,
    fmt_duration,
    leximin_cell,
    require_inputs,
)
from thesis_allocation.app.session import RunRecord
from thesis_allocation.engine.results import AllocationMetrics, empty_cohort_note
from thesis_allocation.engine.solver import solve_allocation
from thesis_allocation.viz.palette import ACCENT_COLOR
from thesis_allocation.vocabulary import RANK_BUCKETS, RANKED, natural_sort_key

state = sess.get_state()

st.title("🚀 Allocate")
st.caption(
    "Assign every student to a topic with the ILP solver, using the "
    "configuration from the Configure page."
)

require_inputs(state, message="Upload (and validate) the survey and topics master first.")
td = state.topics_data
assert td is not None

cfg = state.config
st.caption(f"Config: {config_summary(cfg)}")

locked_solve = sess.locked_solve_inputs(state)
if locked_solve.applied:
    st.caption(f"🔒 {len(locked_solve.applied)} locked placement(s) applied as forced.")


def _topic_code(topic_id: str) -> str:
    return next((t.survey_code for t in td.topics if t.topic_id == topic_id), topic_id)


def _format_objective(value: float | None) -> str:
    if value is None:
        return "—"
    if float(value).is_integer():
        return f"{int(value):,}"
    return f"{value:,}"


def run_allocation() -> None:
    assert state.students is not None
    for skip in locked_solve.skipped:
        student = next(s for s in state.students if s.student_id == skip.student_id)
        what = "banned for them" if skip.reason == "banned" else "not in the topics master"
        sess.flash(
            f"Lock skipped for {student.display_name}: {_topic_code(skip.topic_id)} "
            f"is {what} — they solve without it, the lock itself is kept.",
            "warning",
        )
    with st.spinner("Solving the allocation (CBC)…"):
        try:
            result = solve_allocation(
                locked_solve.students, td.topics, td.coaches, td.departments, state.config
            )
        except Exception as exc:
            sess.flash(f"Solver crashed: {exc}", "error")
            return
    label = sess.record_run(state, result).label
    if result.status == "optimal":
        sess.flash(
            f"{label}: optimal, objective {_format_objective(result.objective)} "
            f"({result.solve_time_sec:.1f}s).",
            "success",
        )
    else:
        sess.flash(
            f"{label}: status '{result.status}'. {len(result.unassigned)} student(s) "
            f"unassigned ({result.solve_time_sec:.1f}s).",
            "warning",
        )


def _estimate_caption(runs: list[RunRecord]) -> str:
    durations = [run.solve_time_sec for run in runs if run.solve_time_sec > 0]
    if not durations:
        return "No estimate yet — it appears after the first run."
    average = sum(durations) / len(durations)
    source = f"average of {len(durations)} previous run(s)"
    untimed = len(runs) - len(durations)
    if untimed:
        source += f" ({untimed} untimed)"
    return f"Estimated solve time: **{fmt_duration(average)}** — {source}."


st.caption(_estimate_caption(state.runs))
if st.button("▶️ Run allocation", type="primary", key="ta_run_button"):
    run_allocation()
    st.rerun()

active = sess.active_record(state)
if active is None:
    st.info("No runs yet — press **Run allocation** to solve the assignment.")
    st.stop()


st.subheader(f"🎯 {active.label}")
if active.status == "optimal":
    banner = f"Status: optimal · objective {_format_objective(active.objective)}"
    if active.solve_time_sec:
        banner += f" · solved in {active.solve_time_sec:.1f} s"
    epsilon = active.config.solver.epsilon_suboptimal
    second_phase = bool(active.assignments)
    if epsilon and second_phase:
        if active.epsilon_phase2:
            outcome = "balance phase kept"
        else:
            outcome = "rolled back to optimal"
        banner += f" · {outcome} (ε {epsilon:g})"
    if active.config.solver.leximin_phase2 and second_phase:
        if active.leximin_applied:
            banner += f" · leximin kept ({active.leximin_passes} pass(es))"
        else:
            banner += " · leximin rolled back"
    st.success(banner)
    note = empty_cohort_note(active.status, len(active.assignments), active.objective)
    if note:
        st.info(f"{note[0].upper()}{note[1:]}.")
elif active.status == "infeasible":
    st.error(
        "Status: **infeasible** — the constraints admit no assignment "
        f"({len(active.unassigned)} student(s) unassigned). "
        "Relax an overflow toggle, the department minimums, or check forced "
        "students in the diagnostics below."
    )
elif not active.assignments:
    st.warning(
        f"Status: {active.status} — no assignment was found within the time limit "
        f"({len(active.unassigned)} student(s) unassigned). Raise the time limit "
        "on the Configure page and run again."
    )
else:
    st.warning(
        f"Status: {active.status} — the time limit hit before proving "
        "optimality; the best solution found is shown "
        f"(objective {_format_objective(active.objective)}, "
        f"{len(active.unassigned)} student(s) unassigned)."
    )

metrics: AllocationMetrics = active.metrics
m1, m2, m3, m4, m5 = st.columns(5)
m1.metric("Assigned", f"{metrics.n_assigned}/{metrics.n_students}")
m2.metric("Unassigned", metrics.n_unassigned)
m3.metric("Top-1", "—" if metrics.top1_pct is None else f"{metrics.top1_pct:.0f}%")
m4.metric("Mean rank", "—" if metrics.mean_rank is None else f"{metrics.mean_rank:.2f}")
m5.metric("Top-3", "—" if metrics.top3_pct is None else f"{metrics.top3_pct:.0f}%")

if active.unassigned:
    with st.expander(f"Unassigned students ({len(active.unassigned)})", expanded=False):
        st.dataframe(
            {
                "Student": [u[0] for u in active.unassigned],
                "Reason": [u[1] for u in active.unassigned],
            },
            width="stretch",
            hide_index=True,
        )

if metrics.per_topic:
    overfilled = {
        tid: fill
        for tid, fill in sorted(
            metrics.per_topic.items(), key=lambda item: natural_sort_key(item[0])
        )
        if fill.get("overfilled")
    }
    if overfilled:
        lines = [
            f"**{tid}**: {fill.get('assigned')} assigned / {fill.get('capacity')} capacity"
            for tid, fill in overfilled.items()
        ]
        st.warning("Topic capacity exceeded (overflow): " + " · ".join(lines))

st.subheader("Rank distribution")
rank_data = pd.DataFrame(
    {"Students": [metrics.rank_distribution.get(key, 0) for key in RANK_BUCKETS]},
    index=[f"Rank {r}" for r in RANKED] + ["Unranked"],
)
st.bar_chart(rank_data, color=ACCENT_COLOR)

st.subheader("Department fill")
if metrics.per_department:
    dept_rows = [
        {
            "Department": did,
            "Assigned": fill.get("assigned", 0),
            "Desired min": "—" if fill.get("desired_min") is None else str(fill["desired_min"]),
            "Desired max": "—" if fill.get("desired_max") is None else str(fill["desired_max"]),
            "Target": "—" if fill.get("target") is None else str(fill["target"]),
            "Min ok": fill.get("ok_min"),
            "Max ok": fill.get("ok_max"),
        }
        for did, fill in sorted(metrics.per_department.items())
    ]
    st.dataframe(pd.DataFrame(dept_rows), width="stretch", hide_index=True)
else:
    st.caption("No department information available.")


st.subheader(f"🗂️ Run history ({len(state.runs)})")
if len(state.runs) > 1:
    st.caption(
        "Newest last. The active run is the one shown on Review, Visualisations "
        "and Export — activate or delete runs below."
    )


def _run_row(run: RunRecord) -> dict:
    return {
        "Label": run.label,
        "Created": run.created.replace("T", " "),
        "Status": run.status,
        "Balance phase": balance_phase_cell(run),
        "Leximin": leximin_cell(run),
        "Assigned": run.metrics.n_assigned,
        "Unassigned": run.metrics.n_unassigned,
        "Mean rank": None if run.metrics.mean_rank is None else round(run.metrics.mean_rank, 3),
        "Top-1 %": None if run.metrics.top1_pct is None else round(run.metrics.top1_pct, 1),
        "Objective": None if run.objective is None else round(run.objective, 1),
    }


st.dataframe(pd.DataFrame([_run_row(run) for run in state.runs]), width="stretch", hide_index=True)


def _activate_chosen(chosen: RunRecord) -> None:
    if sess.activate_run(state, chosen.id):
        sess.flash(
            f"Active run: {chosen.label} — Review, Visualisations and Export follow.", "success"
        )
    else:
        sess.flash("That run is no longer in the history.", "warning")


def _delete_chosen(chosen: RunRecord) -> None:
    was_active = chosen.id == state.active_run
    sess.delete_run(state, chosen.id)
    fallback = sess.active_record(state)
    if fallback is None:
        sess.flash(f"Deleted {chosen.label}. No runs left — run an allocation.", "warning")
    elif was_active:
        sess.flash(f"Deleted {chosen.label}. Active run is now: {fallback.label}.", "success")
    else:
        sess.flash(f"Deleted {chosen.label}.", "success")


pick_col, activate_col, delete_col = st.columns([4, 1, 1])
chosen_run = pick_col.selectbox(
    "Run to manage",
    options=state.runs,
    format_func=lambda run: run.label,
    index=next((i for i, run in enumerate(state.runs) if run.id == state.active_run), 0),
    help="Activate points Review, Visualisations and Export back at this run; delete removes it.",
    key="ta_run_manage_pick",
)
if activate_col.button("✅ Activate", key="ta_run_manage_activate"):
    _activate_chosen(chosen_run)
    st.rerun()
if delete_col.button("🗑️ Delete", key="ta_run_manage_delete"):
    _delete_chosen(chosen_run)
    st.rerun()

selected = st.multiselect(
    "Compare runs (pick two or more)",
    options=list(reversed(state.runs)),
    format_func=lambda run: run.label,
    default=list(reversed(state.runs))[:2] if len(state.runs) >= 2 else [],
    key="ta_allocate_compare_runs",
)
if len(selected) >= 2:

    def _compare_column(run: RunRecord) -> dict:
        m = run.metrics
        return {
            "Assigned": m.n_assigned,
            "Unassigned": m.n_unassigned,
            "Mean rank": "—" if m.mean_rank is None else round(m.mean_rank, 3),
            "Top-1 %": "—" if m.top1_pct is None else round(m.top1_pct, 1),
            "Top-3 %": "—" if m.top3_pct is None else round(m.top3_pct, 1),
            "Mean cost": round(m.cost_mean, 2),
            "Cost Gini": round(m.gini_effective_cost, 3),
            "Objective": "—" if run.objective is None else round(run.objective, 1),
            "Status": run.status,
        }

    compare = pd.DataFrame({run.label: _compare_column(run) for run in selected})
    st.dataframe(compare, width="stretch")
