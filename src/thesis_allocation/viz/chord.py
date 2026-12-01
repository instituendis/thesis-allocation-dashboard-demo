from __future__ import annotations

from plotly import graph_objects as go

from thesis_allocation.engine.allocation_view import derive_allocation_view
from thesis_allocation.engine.entities import Assignment, Department, Topic
from thesis_allocation.engine.labels import rank_label
from thesis_allocation.engine.labels import topic_label as format_topic
from thesis_allocation.viz.conventions import HORIZONTAL_LEGEND
from thesis_allocation.viz.palette import (
    GREY,
    RANK_COLORS,
    category_color_map,
    rgba,
)
from thesis_allocation.vocabulary import RANK_ORDER, natural_sort_key

_UNASSIGNED = "UNASSIGNED"

_X_LEFT = 0.08
_X_RIGHT = 0.92
_BAR_HALF_WIDTH = 0.012

_GAP = 1.0


_BEZIER_STEPS = 32


def _rank_key(rank: int | None) -> int:
    return RANK_ORDER.index(rank)


def _s_curve(x0: float, y0: float, x1: float, y1: float) -> tuple[list[float], list[float]]:
    xm = (_X_LEFT + _X_RIGHT) / 2
    xs: list[float] = []
    ys: list[float] = []
    for k in range(_BEZIER_STEPS + 1):
        t = k / _BEZIER_STEPS
        mt = 1.0 - t
        xs.append(mt**3 * x0 + 3 * mt * mt * t * xm + 3 * mt * t * t * xm + t**3 * x1)
        ys.append(mt**3 * y0 + 3 * mt * mt * t * y0 + 3 * mt * t * t * y1 + t**3 * y1)
    return xs, ys


def _ribbon(
    x0: float, y0_top: float, y0_bot: float, x1: float, y1_top: float, y1_bot: float
) -> tuple[list[float], list[float]]:
    xs_top, ys_top = _s_curve(x0, y0_top, x1, y1_top)
    xs_bot, ys_bot = _s_curve(x1, y1_bot, x0, y0_bot)
    return xs_top + xs_bot, ys_top + ys_bot


def _stacked_slots(keys: list[str], heights: dict[str, int]) -> dict[str, tuple[float, float]]:
    slots: dict[str, tuple[float, float]] = {}
    cursor = 0.0
    for key in keys:
        height = heights.get(key, 0)
        slots[key] = (cursor, cursor + height)
        cursor += height + _GAP
    return slots


def _sub_slots(
    slot: tuple[float, float], parts: list[tuple[int | None, int]]
) -> dict[int | None, tuple[float, float]]:
    out: dict[int | None, tuple[float, float]] = {}
    cursor = slot[0]
    for rank, height in parts:
        out[rank] = (cursor, cursor + height)
        cursor += height
    return out


def _bar_trace(x: float, top: float, bottom: float, color: str, label: str) -> go.Scatter:
    w = _BAR_HALF_WIDTH
    return go.Scatter(
        x=[x - w, x + w, x + w, x - w, x - w],
        y=[top, top, bottom, bottom, top],
        fill="toself",
        mode="lines",
        line=dict(width=0),
        fillcolor=color,
        showlegend=False,
        name=label,
        hovertemplate=f"{label}<extra></extra>",
    )


def _add_labels(
    fig: go.Figure,
    ids: list[str],
    slots: dict[str, tuple[float, float]],
    labels: dict[str, str],
    side: str,
) -> None:
    for key in ids:
        top, bottom = slots[key]
        fig.add_annotation(
            x=_X_LEFT - 0.02 if side == "left" else _X_RIGHT + 0.02,
            y=(top + bottom) / 2,
            text=labels.get(key, key),
            showarrow=False,
            xanchor="right" if side == "left" else "left",
            font=dict(size=10, color=GREY),
        )


def build_chord(
    topics: list[Topic],
    departments: list[Department],
    assignments: list[Assignment],
) -> go.Figure:
    topic_by_id = derive_allocation_view(
        topics, (), assignments, departments=departments
    ).topics_by_id
    dept_by_id = {d.department_id: d for d in departments}

    groups: dict[tuple[str, str, int | None], int] = {}
    for a in assignments:
        topic = topic_by_id.get(a.topic_id)
        tid = a.topic_id if topic is not None else _UNASSIGNED
        did = topic.department_id if topic is not None else _UNASSIGNED
        key = (tid, did, a.preference_rank)
        groups[key] = groups.get(key, 0) + 1

    topic_ids = sorted({tid for tid, _d, _r in groups}, key=natural_sort_key)
    dept_ids = sorted({did for _t, did, _r in groups}, key=natural_sort_key)

    topic_heights: dict[str, int] = {}
    dept_heights: dict[str, int] = {}
    for (tid, did, _rank), count in groups.items():
        topic_heights[tid] = topic_heights.get(tid, 0) + count
        dept_heights[did] = dept_heights.get(did, 0) + count

    topic_slots = _stacked_slots(topic_ids, topic_heights)
    dept_slots = _stacked_slots(dept_ids, dept_heights)

    def _topic_label(tid: str) -> str:
        topic = topic_by_id.get(tid)
        if topic is None:
            return tid
        return format_topic(topic)

    topic_label = {tid: _topic_label(tid) for tid in topic_ids}
    dept_label = {
        did: (dept_by_id[did].department_id if did in dept_by_id else did) for did in dept_ids
    }

    dept_palette = category_color_map(dept_ids)
    dept_color = {did: dept_palette.get(did, GREY) for did in dept_ids}
    topic_dept: dict[str, str] = {}
    for tid, did, _rank in groups:
        topic_dept.setdefault(tid, did)
    topic_color = {tid: rgba(dept_color.get(did, GREY), 0.75) for tid, did in topic_dept.items()}

    topic_rank_slots: dict[tuple[str, int | None], tuple[float, float]] = {}
    for tid in topic_ids:
        parts = sorted(
            ((rank, count) for (t2, _d, rank), count in groups.items() if t2 == tid),
            key=lambda part: _rank_key(part[0]),
        )
        topic_rank_slots.update(
            ((tid, rank), span) for rank, span in _sub_slots(topic_slots[tid], parts).items()
        )
    dept_rank_slots: dict[tuple[str, int | None], tuple[float, float]] = {}
    for did in dept_ids:
        parts = sorted(
            ((rank, count) for (_t, d2, rank), count in groups.items() if d2 == did),
            key=lambda part: _rank_key(part[0]),
        )
        dept_rank_slots.update(
            ((did, rank), span) for rank, span in _sub_slots(dept_slots[did], parts).items()
        )

    fig = go.Figure()

    for (tid, did, rank), count in sorted(
        groups.items(),
        key=lambda kv: (
            natural_sort_key(kv[0][0]),
            natural_sort_key(kv[0][1]),
            _rank_key(kv[0][2]),
        ),
    ):
        color = RANK_COLORS.get(rank, GREY)
        t_top, t_bot = topic_rank_slots[(tid, rank)]
        d_top, d_bot = dept_rank_slots[(did, rank)]
        xs, ys = _ribbon(
            _X_LEFT + _BAR_HALF_WIDTH,
            t_top,
            t_bot,
            _X_RIGHT - _BAR_HALF_WIDTH,
            d_top,
            d_bot,
        )
        fig.add_trace(
            go.Scatter(
                x=xs,
                y=ys,
                fill="toself",
                mode="lines",
                line=dict(width=0.5, color=rgba(color, 0.8)),
                fillcolor=rgba(color, 0.45),
                showlegend=False,
                hovertemplate=(
                    f"{count} student(s) · {rank_label(rank)}"
                    f"<br>{topic_label.get(tid, tid)} → {dept_label.get(did, did)}<extra></extra>"
                ),
            )
        )

    for tid in topic_ids:
        top, bottom = topic_slots[tid]
        fig.add_trace(_bar_trace(_X_LEFT, top, bottom, topic_color[tid], topic_label[tid]))
    for did in dept_ids:
        top, bottom = dept_slots[did]
        fig.add_trace(_bar_trace(_X_RIGHT, top, bottom, dept_color[did], dept_label[did]))

    _add_labels(fig, topic_ids, topic_slots, topic_label, side="left")
    _add_labels(fig, dept_ids, dept_slots, dept_label, side="right")

    ranks_present = sorted({rank for _t, _d, rank in groups}, key=_rank_key)
    for rank in ranks_present:
        fig.add_trace(
            go.Scatter(
                x=[None],
                y=[None],
                mode="markers",
                marker=dict(size=11, color=RANK_COLORS.get(rank, GREY), symbol="square"),
                name=rank_label(rank),
                showlegend=True,
                legendgroup="rank",
                legendgrouptitle_text="Flow colour = preference rank",
            )
        )
    for did in dept_ids:
        fig.add_trace(
            go.Scatter(
                x=[None],
                y=[None],
                mode="markers",
                marker=dict(size=11, color=dept_color[did], symbol="circle"),
                name=f"Dept {dept_label[did]}",
                showlegend=True,
                legendgroup="dept",
                legendgrouptitle_text="Department",
            )
        )

    max_bottom = max((bottom for _t, bottom in topic_slots.values()), default=1.0)
    fig.update_layout(
        title=dict(
            text=f"Topic → department flows — {sum(topic_heights.values())} assignments", x=0.01
        ),
        xaxis=dict(visible=False, range=[0.0, 1.0], fixedrange=True),
        yaxis=dict(visible=False, autorange="reversed", fixedrange=True),
        height=max(420, min(1500, int(max_bottom * 22) + 150)),
        margin=dict(l=280, r=110, t=70, b=16),
        legend=HORIZONTAL_LEGEND,
        hovermode="closest",
    )
    return fig
