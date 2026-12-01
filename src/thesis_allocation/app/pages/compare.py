from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from thesis_allocation.app import session as sess
from thesis_allocation.app.main import balance_phase_cell, leximin_cell, page_exists, page_object
from thesis_allocation.app.runs_diff import RunAssignmentDiff, rank_change_cell, run_assignment_diff
from thesis_allocation.app.session import RunRecord
from thesis_allocation.engine.analysis import AnalysisMetrics, compute_analysis
from thesis_allocation.engine.config import CostConfig
from thesis_allocation.engine.entities import Assignment, Student, Topic
from thesis_allocation.engine.labels import rank_label
from thesis_allocation.viz.palette import ACCENT_COLOR, GREY
from thesis_allocation.vocabulary import natural_sort_key

state = sess.get_state()

st.title("⚖️ Compare Runs")
st.caption(
    "Side-by-side metrics for the runs you pick, plus a student-level diff "
    "when exactly two are selected."
)

if not state.runs:
    st.info("Run at least one allocation first")
    if page_exists("allocate"):
        st.page_link(page_object("allocate"), label="Go to Allocate")
    st.stop()

td = state.topics_data
if state.students is None or td is None:
    st.info("Upload (and validate) the survey and topics master first.")
    if page_exists("upload"):
        st.page_link(page_object("upload"), label="Go to Upload & Validate")
    st.stop()

assert state.students is not None and td is not None
students: list[Student] = state.students
topics = td.topics
coaches = td.coaches
departments = td.departments

topics_by_id: dict[str, Topic] = {t.topic_id: t for t in topics}
names_by_id: dict[str, str] = {s.student_id: s.display_name for s in students}

_Row = tuple[str, Callable[[RunRecord, AnalysisMetrics], float | None], int, str]

_ROWS: tuple[_Row, ...] = (
    ("Assigned", lambda run, a: float(a.satisfaction.n_assigned), 0, ""),
    ("Unassigned", lambda run, a: float(a.satisfaction.n_unassigned), 0, ""),
    ("Objective", lambda run, a: run.objective, 1, ""),
    ("Top-1 %", lambda run, a: a.satisfaction.top1_pct, 0, "%"),
    ("Top-3 %", lambda run, a: a.satisfaction.top3_pct, 0, "%"),
    ("Mean rank", lambda run, a: a.satisfaction.mean_rank, 2, ""),
    ("Mean cost", lambda run, a: a.cost.mean, 2, ""),
    ("Cost std", lambda run, a: a.cost.std, 2, ""),
    ("Gini (cost)", lambda run, a: a.cost.gini, 3, ""),
    ("Fairness overall (0-100)", lambda run, a: a.fairness.overall_score * 100, 0, ""),
    ("Topic balance", lambda run, a: a.fairness.balance_topic * 100, 0, "%"),
    ("Coach balance", lambda run, a: a.fairness.balance_coach * 100, 0, "%"),
    ("Dept balance", lambda run, a: a.fairness.balance_dept * 100, 0, "%"),
    ("4th choice or worse", lambda run, a: float(a.fairness.n_bottom), 0, ""),
    ("Students with envy", lambda run, a: float(a.fairness.envy_students), 0, ""),
    ("Bottlenecks", lambda run, a: float(len(a.bottlenecks)), 0, ""),
)


def _number(value: float | None, digits: int, suffix: str = "", signed: bool = False) -> str:
    if value is None:
        return "—"
    return f"{value:{'+' if signed else ''}.{digits}f}{suffix}"


def _metrics_rows(
    selected: list[RunRecord], analyses: list[AnalysisMetrics]
) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for label, get, digits, suffix in _ROWS:
        values = [get(run, analysis) for run, analysis in zip(selected, analyses, strict=True)]
        first, last = values[0], values[-1]
        delta = None if first is None or last is None else last - first
        row: dict[str, str] = {"Metric": label}
        row.update(
            {
                run.label: _number(value, digits, suffix)
                for run, value in zip(selected, values, strict=True)
            }
        )
        row["Δ"] = _number(delta, digits, suffix, signed=True)
        rows.append(row)
    if any(run.config.solver.epsilon_suboptimal for run in selected):
        rows.append(
            {
                "Metric": "Balance phase",
                **{run.label: balance_phase_cell(run) for run in selected},
                "Δ": "—",
            }
        )
    if any(run.config.solver.leximin_phase2 for run in selected):
        rows.append(
            {
                "Metric": "Leximin",
                **{run.label: leximin_cell(run) for run in selected},
                "Δ": "—",
            }
        )
    return rows


def _analysis_for(rows: tuple[tuple[Any, ...], ...], tier_rank_mode: str) -> AnalysisMetrics:
    assignments = [Assignment(*row) for row in rows]
    return compute_analysis(
        students,
        topics,
        coaches,
        departments,
        assignments,
        costs=CostConfig(tier_rank_mode=tier_rank_mode),
    )


@st.cache_data
def _cached_analysis(
    run_id: str, rows: tuple[tuple[Any, ...], ...], tier_rank_mode: str, inputs_key: tuple[Any, ...]
) -> AnalysisMetrics:
    return _analysis_for(rows, tier_rank_mode)


def _topic_label(topic_id: str | None) -> str:
    if topic_id is None:
        return "—"
    topic = topics_by_id.get(topic_id)
    return topic.survey_code if topic is not None else topic_id


def _rank_label(rank: int | None) -> str:
    return rank_label(rank)


def _rank_change(rank_a: int | None, rank_b: int | None) -> str:
    if rank_a is None or rank_b is None or rank_a == rank_b:
        return "—"
    return f"{rank_b - rank_a:+d}"


def _moves_rows(diff: RunAssignmentDiff) -> list[dict[str, str]]:
    return [
        {
            "Student": names_by_id.get(move.student_id, move.student_id),
            "Move": f"{_topic_label(move.from_topic_id)} → {_topic_label(move.to_topic_id)}",
            "Rank change": rank_change_cell(move.from_rank, move.to_rank),
        }
        for move in diff.moves
    ]


def _diff_rows(run_a: RunRecord, run_b: RunRecord) -> tuple[list[dict[str, str]], dict[str, int]]:
    by_a = {a.student_id: a for a in run_a.assignments}
    by_b = {a.student_id: a for a in run_b.assignments}
    union_ids = dict.fromkeys(
        [a.student_id for a in run_a.assignments] + [a.student_id for a in run_b.assignments]
    )
    rows: list[dict[str, str]] = []
    counts = {"improved": 0, "worsened": 0}
    for sid in union_ids:
        a, b = by_a.get(sid), by_b.get(sid)
        topic_a = a.topic_id if a is not None else None
        topic_b = b.topic_id if b is not None else None
        if topic_a == topic_b:
            continue
        rank_a = a.preference_rank if a is not None else None
        rank_b = b.preference_rank if b is not None else None
        if rank_a is not None and rank_b is not None:
            if rank_b < rank_a:
                counts["improved"] += 1
            else:
                counts["worsened"] += 1
        rows.append(
            {
                "Student": names_by_id.get(sid, sid),
                "Run A topic": _topic_label(topic_a),
                "Run A rank": "—" if a is None else _rank_label(rank_a),
                "Run B topic": _topic_label(topic_b),
                "Run B rank": "—" if b is None else _rank_label(rank_b),
                "Rank change": _rank_change(rank_a, rank_b),
            }
        )
    rows.sort(key=lambda row: natural_sort_key(row["Student"]))
    return rows, counts


def _headline_figure(
    run_a: RunRecord, analysis_a: AnalysisMetrics, run_b: RunRecord, analysis_b: AnalysisMetrics
) -> go.Figure:
    categories = ("Top-1 %", "Top-3 %", "Fairness (0-100)")
    fig = go.Figure()
    for run, analysis, color in (
        (run_a, analysis_a, ACCENT_COLOR),
        (run_b, analysis_b, GREY),
    ):
        fig.add_bar(
            name=run.label,
            x=categories,
            y=[
                analysis.satisfaction.top1_pct,
                analysis.satisfaction.top3_pct,
                analysis.fairness.overall_score * 100,
            ],
            marker_color=color,
        )
    fig.update_layout(
        barmode="group", yaxis_title="% of assigned students", legend={"orientation": "h"}
    )
    return fig


newest_first: list[RunRecord] = list(reversed(state.runs))
selected: list[RunRecord] = st.multiselect(
    "Runs to compare",
    options=newest_first,
    format_func=lambda run: run.label,
    default=newest_first[:2],
    key="ta_compare_runs",
    help="The Δ column compares the last selected run with the first.",
)
if len(selected) < 2:
    st.info("Select at least two runs above to compare them.")
    st.stop()

inputs_key = sess.parsed_inputs_key(state)
analyses = [
    _cached_analysis(
        run.id, sess.hashable_rows(run.assignments), run.config.costs.tier_rank_mode, inputs_key
    )
    for run in selected
]

st.subheader("📊 Metrics side by side")
st.dataframe(pd.DataFrame(_metrics_rows(selected, analyses)), width="stretch", hide_index=True)

if len(selected) == 2:
    run_a, run_b = selected
    diff, counts = _diff_rows(run_a, run_b)
    ids_a = {a.student_id for a in run_a.assignments}
    ids_b = {a.student_id for a in run_b.assignments}

    st.subheader("🔀 Student-level diff")
    st.caption(
        f"Students whose topic differs between **{run_a.label}** (A) and **{run_b.label}** (B)."
    )
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Changed", len(diff))
    m2.metric("Improved", counts["improved"])
    m3.metric("Worsened", counts["worsened"])
    m4.metric("Newly assigned", len(ids_b - ids_a))
    m5.metric("No longer assigned", len(ids_a - ids_b))
    if diff:
        st.dataframe(pd.DataFrame(diff), width="stretch", hide_index=True)
    else:
        st.success("No differences — both runs assigned every student to the same topics.")
    st.caption("Ranks are preference positions (1 = best); unranked fallbacks sort last.")

    st.subheader("🔁 Moves between runs")
    moves_diff = run_assignment_diff(students, topics_by_id, run_a, run_b)
    if moves_diff.is_empty:
        st.caption("Identical allocations — every student holds the same topic in both runs.")
    else:
        st.caption(
            f"**{len(moves_diff.moves)} moved** · {len(moves_diff.newly_assigned)} newly "
            f"assigned · {len(moves_diff.dropped)} no longer assigned"
        )
        if moves_diff.moves:
            st.dataframe(pd.DataFrame(_moves_rows(moves_diff)), width="stretch", hide_index=True)
        st.caption(
            "Ranks re-derived tier-aware under each run's own tier-rank mode. "
            "🟢 better rank, 🔴 worse, no marker when not comparable."
        )

    st.subheader("📈 Headline scores")
    st.plotly_chart(
        _headline_figure(run_a, analyses[0], run_b, analyses[1]),
        width="stretch",
        key="ta_compare_headline",
    )
