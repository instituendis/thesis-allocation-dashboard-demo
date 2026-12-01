from __future__ import annotations

from plotly import graph_objects as go

from thesis_allocation.engine.entities import Assignment
from thesis_allocation.engine.labels import RANK_BUCKET_LABELS
from thesis_allocation.engine.results import AllocationMetrics
from thesis_allocation.viz.conventions import FREE_COLOR, HORIZONTAL_LEGEND, MARGIN, OVER_COLOR
from thesis_allocation.viz.palette import ACCENT_COLOR, GREY, RANK_BUCKET_COLORS
from thesis_allocation.vocabulary import RANK_BUCKETS, natural_sort_key


def build_rank_distribution(metrics: AllocationMetrics) -> go.Figure:
    labels = [RANK_BUCKET_LABELS[key] for key in RANK_BUCKETS]
    values = [metrics.rank_distribution.get(key, 0) for key in RANK_BUCKETS]
    colors = [RANK_BUCKET_COLORS[key] for key in RANK_BUCKETS]

    fig = go.Figure(
        data=[
            go.Bar(
                x=labels,
                y=values,
                marker_color=colors,
                text=values,
                textposition="outside",
                cliponaxis=False,
                hovertemplate="%{x}: %{y} student(s)<extra></extra>",
            )
        ]
    )
    mean_note = ""
    if metrics.mean_rank is not None:
        mean_note = f" · mean rank {metrics.mean_rank:.2f}"
    fig.update_layout(
        title=dict(text=f"Preference-rank distribution{mean_note}", x=0.01),
        xaxis=dict(title="Assigned preference rank"),
        yaxis=dict(title="Students", rangemode="tozero"),
        margin=MARGIN,
    )
    return fig


def build_capacity_fill(metrics: AllocationMetrics) -> go.Figure:
    tids = sorted(metrics.per_topic, key=natural_sort_key)

    def _cell(tid: str, key: str) -> int:
        entry = metrics.per_topic[tid] or {}
        value = entry.get(key, 0)
        return int(value) if value is not None else 0

    assigned = [_cell(t, "assigned") for t in tids]
    capacities = [_cell(t, "capacity") for t in tids]
    within = [min(a, c) for a, c in zip(assigned, capacities, strict=True)]
    overflow = [max(a - c, 0) for a, c in zip(assigned, capacities, strict=True)]
    free = [max(c - a, 0) for a, c in zip(assigned, capacities, strict=True)]

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            y=tids,
            x=within,
            orientation="h",
            name="Assigned",
            marker_color=ACCENT_COLOR,
            text=[f"{a}/{c}" for a, c in zip(assigned, capacities, strict=True)],
            textposition="inside",
            insidetextanchor="end",
            hovertemplate="%{y}: %{x} assigned<extra></extra>",
        )
    )
    fig.add_trace(
        go.Bar(
            y=tids,
            x=overflow,
            orientation="h",
            name="Over capacity",
            marker_color=OVER_COLOR,
            hovertemplate="%{y}: %{x} over capacity<extra></extra>",
        )
    )
    fig.add_trace(
        go.Bar(
            y=tids,
            x=free,
            orientation="h",
            name="Free capacity",
            marker_color=FREE_COLOR,
            hovertemplate="%{y}: %{x} free<extra></extra>",
        )
    )
    n_over = sum(1 for t in tids if metrics.per_topic[t].get("overfilled"))
    title = "Capacity fill per topic"
    if n_over:
        title += f" — {n_over} topic(s) over capacity"
    fig.update_layout(
        barmode="stack",
        title=dict(text=title, x=0.01),
        xaxis=dict(title="Students", rangemode="tozero"),
        yaxis=dict(autorange="reversed"),
        margin=MARGIN,
        legend=HORIZONTAL_LEGEND,
    )
    return fig


def build_cost_histogram(assignments: list[Assignment]) -> go.Figure:
    costs = [a.effective_cost for a in assignments]
    fig = go.Figure(
        data=[
            go.Histogram(
                x=costs,
                marker_color=ACCENT_COLOR,
                opacity=0.85,
                hovertemplate="cost in bin %{x}: %{y} student(s)<extra></extra>",
            )
        ]
    )
    title = "Effective cost distribution"
    if costs:
        mean = sum(costs) / len(costs)
        title += f" — mean {mean:.1f}"
    else:
        fig.add_annotation(
            text="No assignments yet", showarrow=False, font=dict(color=GREY, size=14)
        )
    fig.update_layout(
        title=dict(text=title, x=0.01),
        xaxis=dict(title="Effective cost"),
        yaxis=dict(title="Students"),
        margin=MARGIN,
    )
    return fig
