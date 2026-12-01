from __future__ import annotations

from plotly import graph_objects as go

from thesis_allocation.engine.analysis import SatisfactionStats
from thesis_allocation.engine.labels import RANK_BUCKET_LABELS
from thesis_allocation.engine.prefs import RANK_BUCKETS
from thesis_allocation.viz.conventions import empty_figure
from thesis_allocation.viz.palette import RANK_BUCKET_COLORS, rgba

_TITLE = "Satisfaction funnel"


def build_satisfaction_funnel(satisfaction: SatisfactionStats) -> go.Figure:
    stages = [
        (key, satisfaction.rank_counts.get(key, 0))
        for key in RANK_BUCKETS
        if satisfaction.rank_counts.get(key, 0) > 0
    ]
    if not stages:
        return empty_figure(_TITLE, text="No assignments", height=500)

    fig = go.Figure(
        go.Funnel(
            y=[RANK_BUCKET_LABELS[key] for key, _ in stages],
            x=[count for _, count in stages],
            textposition="inside",
            textinfo="value+percent initial",
            marker=dict(
                color=[rgba(RANK_BUCKET_COLORS[key], 0.85) for key, _ in stages],
            ),
            hoverinfo="x+y",
        )
    )
    fig.update_layout(
        title=dict(text=_TITLE, x=0.01),
        xaxis=dict(title="Number of students"),
        height=500,
    )
    return fig
