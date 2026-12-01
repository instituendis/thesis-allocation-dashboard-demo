from __future__ import annotations

from plotly import graph_objects as go

from thesis_allocation.engine.analysis import FairnessStats

_AXES: tuple[str, ...] = (
    "Cost fairness",
    "Topic balance",
    "Coach balance",
    "Dept balance",
    "Preference satisfaction",
    "Overall score",
)

_BENCHMARK: tuple[float, ...] = (75.0, 80.0, 80.0, 80.0, 70.0, 75.0)

_GAUGE_STEPS = [
    dict(range=(0, 60), color="#D73027"),
    dict(range=(60, 80), color="#FEE08B"),
    dict(range=(80, 100), color="#1A9850"),
]

_RADAR_MARGIN = dict(l=90, r=90, t=40, b=70)

_RADAR_LEGEND = dict(orientation="h", yanchor="top", y=-0.08, x=0.5, xanchor="center")

_GAUGE_NUMBER_SIZE = 56

_GAUGE_SIDE_MARGIN = 30


def _polygon(fairness: FairnessStats) -> list[float]:
    raw = (
        (1.0 - fairness.gini_cost) * 100.0,
        fairness.balance_topic * 100.0,
        fairness.balance_coach * 100.0,
        fairness.balance_dept * 100.0,
        fairness.preference_fairness * 100.0,
        fairness.overall_score * 100.0,
    )
    return [max(0.0, min(100.0, value)) for value in raw]


def build_fairness_radar(fairness: FairnessStats) -> go.Figure:
    fig = go.Figure()
    fig.add_trace(
        go.Scatterpolar(
            r=_polygon(fairness),
            theta=list(_AXES),
            fill="toself",
            name="This run",
        )
    )
    fig.add_trace(
        go.Scatterpolar(
            r=list(_BENCHMARK),
            theta=list(_AXES),
            fill="toself",
            opacity=0.5,
            name="Benchmark",
        )
    )
    fig.update_layout(
        height=600,
        margin=_RADAR_MARGIN,
        legend=_RADAR_LEGEND,
        polar=dict(
            bgcolor="rgba(0,0,0,0)",
            radialaxis=dict(range=[0, 100], visible=True, angle=90, tickangle=90),
        ),
    )
    return fig


def build_fairness_gauge(fairness: FairnessStats) -> go.Figure:
    value = max(0.0, min(100.0, fairness.overall_score * 100.0))
    fig = go.Figure(
        go.Indicator(
            mode="gauge",
            value=value,
            title=dict(text="Overall fairness"),
            gauge=dict(
                axis=dict(range=(0, 100)),
                steps=_GAUGE_STEPS,
                threshold=dict(line=dict(color="#D73027"), value=75),
            ),
        )
    )
    fig.add_annotation(
        text=f"{value:.1f}",
        xref="paper",
        yref="paper",
        x=0.5,
        y=0.0,
        xanchor="center",
        yanchor="bottom",
        showarrow=False,
        font=dict(size=_GAUGE_NUMBER_SIZE),
    )
    fig.update_layout(height=350, margin=dict(l=_GAUGE_SIDE_MARGIN, r=_GAUGE_SIDE_MARGIN))
    return fig
