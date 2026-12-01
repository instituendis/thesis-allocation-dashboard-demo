from __future__ import annotations

from plotly import graph_objects as go

from thesis_allocation.engine.analysis import AnalysisMetrics, UtilizationEntry
from thesis_allocation.engine.entities import UNCONSTRAINED_CAPACITY
from thesis_allocation.engine.labels import capacity_display
from thesis_allocation.viz.conventions import (
    FREE_COLOR,
    HORIZONTAL_LEGEND,
    MARGIN,
    OVER_COLOR,
    empty_figure,
    scaled_height,
)
from thesis_allocation.viz.palette import (
    ACCENT_COLOR,
    RANK_COLORS,
    rgba,
)
from thesis_allocation.vocabulary import natural_sort_key

_UNCONSTRAINED_COLOR = rgba(ACCENT_COLOR, 0.45)


def _constrained_order(entries: dict[str, UtilizationEntry]) -> list[str]:
    return sorted(
        (eid for eid, e in entries.items() if e.capacity is not None and e.capacity > 0),
        key=lambda eid: (-(entries[eid].utilization_pct or 0.0), natural_sort_key(eid)),
    )


def build_coach_utilization(metrics: AnalysisMetrics) -> go.Figure:
    if not metrics.per_coach:
        return empty_figure("Coach utilization", margin=MARGIN)

    constrained = _constrained_order(metrics.per_coach)
    unconstrained = sorted(
        (eid for eid, e in metrics.per_coach.items() if e.capacity is None),
        key=lambda eid: (-metrics.per_coach[eid].assigned, natural_sort_key(eid)),
    )
    ids = constrained + unconstrained
    y = [f"Coach {eid}" for eid in ids]

    custom = []
    for eid in ids:
        e = metrics.per_coach[eid]
        custom.append(
            [
                eid,
                e.assigned,
                capacity_display(e.capacity if e.capacity is not None else UNCONSTRAINED_CAPACITY),
                f"{e.utilization_pct:.1f}" if e.utilization_pct is not None else "—",
                e.overflow,
            ]
        )
    hovertemplate = (
        "Coach %{customdata[0]}<br>"
        "Assigned: %{customdata[1]}<br>"
        "Capacity: %{customdata[2]}<br>"
        "Utilization: %{customdata[3]}%<br>"
        "Overflow: %{customdata[4]}<extra></extra>"
    )

    within: list[int] = []
    free: list[int] = []
    over: list[int] = []
    for eid in constrained:
        e = metrics.per_coach[eid]
        cap = e.capacity or 0
        within.append(min(e.assigned, cap))
        free.append(max(0, cap - e.assigned))
        over.append(max(0, e.assigned - cap))
    unassigned_vals = [metrics.per_coach[eid].assigned for eid in unconstrained]

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            y=y,
            x=within,
            base=0,
            orientation="h",
            name="Assigned",
            marker_color=ACCENT_COLOR,
            customdata=custom,
            hovertemplate=hovertemplate,
        )
    )
    fig.add_trace(
        go.Bar(
            y=y,
            x=free,
            orientation="h",
            name="Free capacity",
            marker_color=FREE_COLOR,
            customdata=custom,
            hovertemplate=hovertemplate,
        )
    )
    fig.add_trace(
        go.Bar(
            y=y,
            x=over,
            orientation="h",
            name="Overflow",
            marker_color=OVER_COLOR,
            customdata=custom,
            hovertemplate=hovertemplate,
        )
    )
    fig.add_trace(
        go.Bar(
            y=[f"Coach {eid}" for eid in unconstrained],
            x=unassigned_vals,
            orientation="h",
            name="Assigned (unconstrained)",
            marker_color=_UNCONSTRAINED_COLOR,
            customdata=custom[len(constrained) :],
            hovertemplate=hovertemplate,
        )
    )
    target_x = [
        metrics.per_coach[eid].target for eid in ids if metrics.per_coach[eid].target is not None
    ]
    if target_x:
        fig.add_trace(
            go.Scatter(
                y=[f"Coach {eid}" for eid in ids if metrics.per_coach[eid].target is not None],
                x=target_x,
                mode="markers",
                name="Target",
                marker=dict(symbol="diamond", size=11, color=RANK_COLORS[2]),
                hovertemplate="%{y}: target %{x}<extra></extra>",
            )
        )
    n = len(ids)
    fig.update_layout(
        barmode="stack",
        title=dict(text="Coach utilization", x=0.01),
        xaxis=dict(title="Students", rangemode="tozero"),
        yaxis=dict(autorange="reversed"),
        margin=MARGIN,
        legend=HORIZONTAL_LEGEND,
        height=scaled_height(28, n, minimum=400, cap=1000),
    )
    return fig


def build_department_utilization(metrics: AnalysisMetrics) -> go.Figure:
    if not metrics.per_department:
        return empty_figure("Department load vs targets", margin=MARGIN)

    def _order_key(eid: str) -> tuple[float, list[tuple[int, str | int]]]:
        e = metrics.per_department[eid]
        util = -100.0 * e.assigned / e.capacity if e.capacity not in (None, 0) else None
        return (util if util is not None else -e.assigned, natural_sort_key(eid))

    ids = sorted(metrics.per_department, key=_order_key)
    y = list(ids)

    assigned = [metrics.per_department[eid].assigned for eid in ids]
    custom = []
    for eid in ids:
        e = metrics.per_department[eid]
        util = f"{100.0 * e.assigned / e.capacity:.1f}%" if e.capacity else "—"
        shortfall_note = f"{e.shortfall} below minimum" if e.shortfall > 0 else "—"
        custom.append(
            [
                eid,
                e.assigned,
                e.shortfall + e.assigned if e.shortfall > 0 else "—",
                e.capacity if e.capacity is not None else "—",
                util,
                shortfall_note,
            ]
        )
    hovertemplate = (
        "%{customdata[0]}<br>"
        "Assigned: %{customdata[1]}<br>"
        "Desired min: %{customdata[2]}<br>"
        "Desired max: %{customdata[3]}<br>"
        "Utilization vs max: %{customdata[4]}<br>"
        "%{customdata[5]}<extra></extra>"
    )
    fig = go.Figure(
        go.Bar(
            y=y,
            x=assigned,
            orientation="h",
            name="Assigned",
            marker_color=ACCENT_COLOR,
            customdata=custom,
            hovertemplate=hovertemplate,
        )
    )

    min_x: list[int] = []
    min_y: list[str] = []
    for eid in ids:
        e = metrics.per_department[eid]
        if e.shortfall > 0:
            min_x.append(e.shortfall + e.assigned)
            min_y.append(eid)
    fig.add_trace(
        go.Scatter(
            y=min_y,
            x=min_x,
            mode="markers",
            name="Desired minimum",
            marker=dict(symbol="diamond", size=11, color=RANK_COLORS[4]),
            hovertemplate="%{y}: desired minimum %{x}<extra></extra>",
        )
    )

    max_x: list[int] = []
    max_y: list[str] = []
    for eid in ids:
        cap = metrics.per_department[eid].capacity
        if cap is not None:
            max_x.append(cap)
            max_y.append(eid)
    fig.add_trace(
        go.Scatter(
            y=max_y,
            x=max_x,
            mode="markers",
            name="Desired maximum",
            marker=dict(symbol="diamond", size=11, color=RANK_COLORS[1]),
            hovertemplate="%{y}: desired maximum %{x}<extra></extra>",
        )
    )

    target_x = [
        metrics.per_department[eid].target
        for eid in ids
        if metrics.per_department[eid].target is not None
    ]
    if target_x:
        fig.add_trace(
            go.Scatter(
                y=[eid for eid in ids if metrics.per_department[eid].target is not None],
                x=target_x,
                mode="markers",
                name="Target",
                marker=dict(symbol="diamond", size=11, color=RANK_COLORS[2]),
                hovertemplate="%{y}: target %{x}<extra></extra>",
            )
        )

    n = len(ids)
    fig.update_layout(
        barmode="overlay",
        title=dict(text="Department load vs targets", x=0.01),
        xaxis=dict(title="Students", rangemode="tozero"),
        yaxis=dict(autorange="reversed"),
        margin=MARGIN,
        legend=HORIZONTAL_LEGEND,
        height=scaled_height(60, n, minimum=350, cap=700),
    )
    return fig
