from __future__ import annotations

from collections.abc import Sequence

from plotly import graph_objects as go

from thesis_allocation.engine.bounds import RankCeiling
from thesis_allocation.viz.conventions import HORIZONTAL_LEGEND, MARGIN, empty_figure
from thesis_allocation.viz.palette import ACCENT_COLOR, GREY, RANK_COLORS

_TITLE = "Satisfaction ceiling"


def build_ceiling_chart(ceilings: Sequence[RankCeiling], n_students: int = 0) -> go.Figure:
    if not ceilings:
        return empty_figure(_TITLE, margin=MARGIN)
    fig = go.Figure()

    labels = [f"Top-{c.max_rank}" for c in ceilings]
    achieved = [c.achieved for c in ceilings]
    achievable = [c.achievable for c in ceilings]
    gaps = [c.gap for c in ceilings]
    fig.add_trace(
        go.Bar(
            x=labels,
            y=achievable,
            name="Achievable (capacity bound)",
            marker_color=GREY,
            text=achievable,
            textposition="outside",
            cliponaxis=False,
            customdata=gaps,
            hovertemplate=(
                "%{x}: at most %{y} students<br>gap to achieved: %{customdata}<extra></extra>"
            ),
        )
    )
    fig.add_trace(
        go.Bar(
            x=labels,
            y=achieved,
            name="Achieved",
            marker_color=ACCENT_COLOR,
            text=achieved,
            textposition="outside",
            cliponaxis=False,
            customdata=gaps,
            hovertemplate=(
                "%{x}: %{y} students got it<br>gap to ceiling: %{customdata}<extra></extra>"
            ),
        )
    )
    if n_students > 0:
        fig.add_hline(
            y=n_students,
            line=dict(color=RANK_COLORS[1], dash="dot"),
            annotation_text=f"cohort {n_students}",
            annotation_position="top left",
        )
    fig.update_layout(
        barmode="group",
        title=dict(text=_TITLE, x=0.01),
        xaxis=dict(title="Preference threshold"),
        yaxis=dict(title="Students", rangemode="tozero"),
        margin=MARGIN,
        legend=HORIZONTAL_LEGEND,
    )
    return fig
