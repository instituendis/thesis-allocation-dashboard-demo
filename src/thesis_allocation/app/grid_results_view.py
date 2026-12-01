from __future__ import annotations

from collections.abc import Callable

import pandas as pd
import streamlit as st

from thesis_allocation.app import session as sess
from thesis_allocation.app.session import DashboardState
from thesis_allocation.engine.config import AllocationConfig
from thesis_allocation.engine.grid_search import GridCombo, GridRunResult, GridSearchReport
from thesis_allocation.io.grid_results import (
    FAIRNESS_CAVEAT_PAGE,
    FAIRNESS_LABEL,
    FIRST_CHOICES_LABEL,
    LEGACY_NOTE,
    RECOMMENDATIONS,
    costs_text,
    pareto_outcome_rows,
    result_row,
    results_csv_bytes,
)
from thesis_allocation.viz.grid_charts import build_pareto_scatter


def _table_download(rows: list[dict[str, object]]) -> Callable[[], bytes]:
    return lambda rows=rows: results_csv_bytes(rows)


def _results_download(rows: list[dict[str, object]]) -> None:
    st.download_button(
        "⬇️ Download results (CSV)",
        data=_table_download(rows),
        file_name="grid-search-results.csv",
        mime="text/csv",
        key="ta_grid_results_csv",
        help="The sweep results table: per-combo costs, status, scores, "
        "objective, solve time and any solver error.",
    )


def _apply_combo(state: DashboardState, combo: GridCombo) -> None:
    data = state.config.to_dict()
    data["costs"]["rank_costs"] = [int(cost) for cost in combo.rank_costs]
    data["costs"]["unranked_cost"] = int(combo.unranked_cost)
    state.config = AllocationConfig.from_dict(data)


def _adopt_label(result: GridRunResult) -> str:
    return (
        f"{costs_text(result.combo)} — first choices "
        f"{result.first_choices}, fairness "
        f"{result.fairness_score:.0%}"
    )


def render_results(
    report: GridSearchReport, state: DashboardState, retention: int, notice: str | None = None
) -> None:
    solved = [result for result in report.results if result.error is None]
    failed = len(report.results) - len(solved)
    seconds = sum(result.solve_time_sec for result in report.results)
    rows = [result_row(result, report.n_students) for result in report.results]

    if notice is not None:
        st.info(notice)
    if report.legacy:
        st.warning(LEGACY_NOTE)
    if report.stopped:
        st.warning(
            "Sweep stopped early — only the combos that finished before the stop are shown below."
        )

    st.subheader(
        f"🧪 Sweep results ({len(report.results)} "
        f"{'combo' if len(report.results) == 1 else 'combos'})"
    )
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Solved", f"{len(solved)}/{len(report.results)}")
    m2.metric("Solve errors", failed)
    m3.metric(
        "Pareto outcomes",
        len(report.frontier_outcomes()),
        help="Distinct (first choices, fairness) outcomes on the front; settings "
        "that reach the same outcome count once.",
    )
    m4.metric("Total solve time", f"{seconds:.1f}s")
    st.caption(FAIRNESS_CAVEAT_PAGE)
    st.caption(
        f"Only the newest {retention} sweeps are kept in this session; an older "
        "one is dropped whenever a new sweep finishes. Download the table below "
        "to keep a sweep beyond that."
    )
    if not solved:
        st.error("Every combo failed to solve — see the error column below.")
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
        _results_download(rows)
        return

    st.subheader("🏆 Recommendations")
    cols = st.columns(len(RECOMMENDATIONS))
    for col, (attr, label) in zip(cols, RECOMMENDATIONS, strict=True):
        index = getattr(report, attr)
        with col:
            st.markdown(f"**{label}**")
            if index is None:
                st.caption("—")
                continue
            result = report.results[index]
            st.caption(costs_text(result.combo))
            share = result.first_choice_share(report.n_students)
            st.metric(
                "First choices",
                result.first_choices if share is None else f"{result.first_choices} ({share:.0%})",
                help=FIRST_CHOICES_LABEL,
            )
            st.metric("Fairness", f"{result.fairness_score:.0%}", help=FAIRNESS_LABEL)

    st.subheader("First choices vs fairness")
    if notice is not None:
        st.caption("Precomputed example sweep (see above).")
    st.plotly_chart(build_pareto_scatter(report), width="stretch")

    if len(report.pareto) > 1:
        st.caption(
            "Pareto front: one row per outcome, most first choices first; settings "
            "with the same outcome are listed together"
        )
        front = pd.DataFrame(pareto_outcome_rows(report))
        front = front.rename(columns={"satisfaction": "avg satisfaction"})
        st.dataframe(front, width="stretch", hide_index=True)

    st.subheader("All combos")
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    _results_download(rows)

    st.subheader("Adopt costs")
    solved_results = [
        (index, result) for index, result in enumerate(report.results) if result.error is None
    ]
    labels = [_adopt_label(result) for _, result in solved_results]
    default = next(
        (
            position
            for position, (index, _) in enumerate(solved_results)
            if index == report.balanced
        ),
        0,
    )
    by_label = {label: result for label, (_, result) in zip(labels, solved_results, strict=True)}
    pick = st.selectbox(
        "Which combo?",
        labels,
        index=default,
        key="ta_grid_pick",
        help="Adopts the combo's rank and unranked costs into the configuration "
        "the next Allocate run uses; tier rank mode, tie cost and everything "
        "else stay as configured.",
    )
    combo = by_label[pick].combo
    st.caption(costs_text(combo))
    if st.button("✅ Adopt costs", key="ta_grid_apply"):
        try:
            _apply_combo(state, combo)
        except ValueError as exc:
            sess.flash(f"Grid costs rejected: {exc}", "error")
        else:
            sess.flash(
                f"Adopted grid costs: rank costs "
                f"{list(combo.rank_costs)}, unranked "
                f"{combo.unranked_cost}.",
                "success",
            )
            st.rerun()
