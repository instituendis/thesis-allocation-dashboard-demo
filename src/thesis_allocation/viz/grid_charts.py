from __future__ import annotations

from plotly import graph_objects as go

from thesis_allocation.engine.grid_search import GridSearchReport
from thesis_allocation.viz.conventions import empty_figure
from thesis_allocation.viz.palette import GREY, rgba

_PARETO_COLOR = "#D73027"


def build_pareto_scatter(report: GridSearchReport) -> go.Figure:
    ok = [(i, r) for i, r in enumerate(report.results) if r.error is None]
    if not ok:
        return empty_figure(text="No grid results", height=550)

    def _customdata(result) -> tuple:
        combo = result.combo
        return (
            combo.rank_costs,
            combo.unranked_cost,
            result.objective,
            result.n_assigned,
            "—" if result.topic_balance_score is None else f"{result.topic_balance_score:.0%}",
            f"{result.satisfaction_score:.0%}",
        )

    _HOVER = (
        "rank costs: %{customdata[0]}<br>"
        "unranked cost: %{customdata[1]}<br>"
        "objective: %{customdata[2]}<br>"
        "assigned: %{customdata[3]}<br>"
        "topic balance: %{customdata[4]}<br>"
        "average satisfaction: %{customdata[5]}"
        "<extra></extra>"
    )

    pareto_set = set(report.pareto)
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=[r.first_choices for _, r in ok],
            y=[r.fairness_score for _, r in ok],
            mode="markers",
            name="All combos",
            marker=dict(color=rgba(GREY, 0.45), size=8),
            customdata=[_customdata(r) for _, r in ok],
            hovertemplate=_HOVER,
        )
    )
    pareto_points = [(i, r) for i, r in ok if i in pareto_set]
    fig.add_trace(
        go.Scatter(
            x=[r.first_choices for _, r in pareto_points],
            y=[r.fairness_score for _, r in pareto_points],
            mode="markers",
            name="Pareto",
            marker=dict(color=_PARETO_COLOR, symbol="star", size=12),
            customdata=[_customdata(r) for _, r in pareto_points],
            hovertemplate=_HOVER,
        )
    )
    fig.update_layout(
        height=550,
        xaxis=dict(title="First choices (students on their 1st choice)"),
        yaxis=dict(
            title="Fairness: satisfaction counting the worse-off most (Atkinson, ε = 5)",
            tickformat=".0%",
        ),
    )
    return fig
