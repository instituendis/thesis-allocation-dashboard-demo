from __future__ import annotations

from plotly import graph_objects as go

from thesis_allocation.viz.palette import GREY

NO_DATA_NOTE = "No data to display"

OVER_COLOR = "#B3261E"
FREE_COLOR = "#4B5563"

MARGIN = dict(l=60, r=20, t=52, b=40)

HORIZONTAL_LEGEND = dict(orientation="h", yanchor="bottom", y=1.0, x=0.0)


def centred_note(fig: go.Figure, text: str) -> None:
    fig.add_annotation(
        text=text,
        xref="paper",
        yref="paper",
        x=0.5,
        y=0.5,
        showarrow=False,
        font=dict(color=GREY, size=14),
    )


def empty_figure(
    title: str | None = None,
    *,
    text: str = NO_DATA_NOTE,
    margin: dict[str, int] | None = None,
    height: int | None = None,
) -> go.Figure:
    fig = go.Figure()
    centred_note(fig, text)
    layout: dict[str, object] = {}
    if title is not None:
        layout["title"] = dict(text=title, x=0.01)
    if margin is not None:
        layout["margin"] = margin
    if height is not None:
        layout["height"] = height
    if layout:
        fig.update_layout(**layout)
    return fig


def scaled_height(per_row: int, n: int, *, minimum: int, cap: int) -> int:
    return min(cap, max(minimum, per_row * n))
