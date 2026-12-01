from __future__ import annotations

import math
from collections import Counter

from plotly import graph_objects as go

from thesis_allocation.engine.allocation_view import derive_allocation_view
from thesis_allocation.engine.entities import Assignment, Coach, Department, Topic
from thesis_allocation.engine.labels import RANK_LABELS, capacity_display, topic_label
from thesis_allocation.viz.conventions import HORIZONTAL_LEGEND
from thesis_allocation.viz.palette import (
    GREY,
    RANK_COLORS,
    category_color_map,
    dominant_rank,
    rgba,
)
from thesis_allocation.vocabulary import RANK_ORDER, natural_sort_key

_COACH_COLOR = "#6B7280"
_STRUCTURE_ALPHA = 0.35
_FLOW_ALPHA = 0.55
_FOCUS_ALPHA = 1.0
_DIM_ALPHA = 0.12
_GROUP_RADIUS = 3.0
_TOPIC_RING_RADIUS = 1.1
_COACH_OFFSET = 0.8
_GOLDEN_ANGLE = 2.399963229728653
_MARGIN = dict(l=20, r=20, t=48, b=20)


def _rank_breakdown(ranks: list[int | None]) -> str:
    counts = Counter(ranks)
    return ", ".join(f"{RANK_LABELS[r]}×{counts[r]}" for r in RANK_ORDER if counts[r])


def build_network(
    topics: list[Topic],
    coaches: list[Coach],
    departments: list[Department],
    assignments: list[Assignment],
    *,
    focus_student: str | None = None,
) -> go.Figure:
    view = derive_allocation_view(topics, coaches, assignments, departments=departments)
    topic_by_id = view.topics_by_id
    coach_by_id = {c.coach_id: c for c in coaches}
    dept_by_id = {d.department_id: d for d in departments}

    topic_count = {tid: fill.assigned for tid, fill in view.fills.topics.items()}

    selected = (
        [t for t in topics if topic_count.get(t.topic_id, 0) > 0] if assignments else list(topics)
    )
    selected = sorted(selected, key=lambda t: natural_sort_key(t.topic_id))

    groups: dict[str, list[Topic]] = {}
    for topic in selected:
        groups.setdefault(topic.department_id, []).append(topic)
    if assignments:
        dept_ids = sorted(groups, key=natural_sort_key)
        coach_ids = sorted({cid for t in selected for cid in t.coach_ids}, key=natural_sort_key)
    else:
        dept_ids = sorted({d.department_id for d in departments}, key=natural_sort_key)
        coach_ids = sorted({c.coach_id for c in coaches}, key=natural_sort_key)
    palette = category_color_map(dept_ids)

    pos: dict[str, tuple[float, float]] = {}
    n_groups = max(1, len(dept_ids))
    for gi, did in enumerate(dept_ids):
        angle = 2.0 * math.pi * gi / n_groups
        cx, cy = _GROUP_RADIUS * math.cos(angle), _GROUP_RADIUS * math.sin(angle)
        pos[f"D:{did}"] = (cx, cy)
        group = groups.get(did, [])
        n = max(1, len(group))
        for j, topic in enumerate(group):
            ang = 2.0 * math.pi * j / n + gi * _GOLDEN_ANGLE
            pos[f"T:{topic.topic_id}"] = (
                cx + _TOPIC_RING_RADIUS * math.cos(ang),
                cy + _TOPIC_RING_RADIUS * math.sin(ang),
            )

    topics_by_coach: dict[str, list[Topic]] = {}
    for topic in selected:
        for cid in topic.coach_ids:
            topics_by_coach.setdefault(cid, []).append(topic)
    for i, cid in enumerate(c for c in coach_ids if c not in topics_by_coach):
        angle = math.pi / 2 + 2.0 * math.pi * i / max(1, len(coach_ids))
        pos[f"C:{cid}"] = (
            (_GROUP_RADIUS + 1.0) * math.cos(angle),
            (_GROUP_RADIUS + 1.0) * math.sin(angle),
        )
    for cid, group in topics_by_coach.items():
        cx = sum(pos[f"T:{t.topic_id}"][0] for t in group) / len(group)
        cy = sum(pos[f"T:{t.topic_id}"][1] for t in group) / len(group)
        norm = math.hypot(cx, cy)
        ux, uy = (1.0, 0.0) if norm < 1e-9 else (cx / norm, cy / norm)
        pos[f"C:{cid}"] = (cx + _COACH_OFFSET * ux, cy + _COACH_OFFSET * uy)

    coach_load = {
        cid: sum(topic_count.get(t.topic_id, 0) for t in group)
        for cid, group in topics_by_coach.items()
    } | {cid: 0 for cid in coach_ids if cid not in topics_by_coach}
    dept_assigned = {
        did: sum(topic_count.get(t.topic_id, 0) for t in groups.get(did, [])) for did in dept_ids
    }

    fig = go.Figure()

    seg_xs: list[float | None] = []
    seg_ys: list[float | None] = []
    seen_coach_dept: set[tuple[str, str]] = set()
    for topic in selected:
        (x0, y0) = pos[f"T:{topic.topic_id}"]
        for cid in topic.coach_ids:
            (x1, y1) = pos[f"C:{cid}"]
            seg_xs.extend([x0, x1, None])
            seg_ys.extend([y0, y1, None])
            if (cid, topic.department_id) not in seen_coach_dept:
                seen_coach_dept.add((cid, topic.department_id))
                (x2, y2) = pos[f"D:{topic.department_id}"]
                seg_xs.extend([x1, x2, None])
                seg_ys.extend([y1, y2, None])
    fig.add_trace(
        go.Scatter(
            x=seg_xs,
            y=seg_ys,
            mode="lines",
            line=dict(width=1, color=rgba(_COACH_COLOR, _STRUCTURE_ALPHA)),
            hoverinfo="skip",
            showlegend=False,
        )
    )

    pair_ranks: dict[tuple[str, str], list[int | None]] = {}
    for a in assignments:
        for cid in view.coaches_of(a):
            pair_ranks.setdefault((a.topic_id, cid), []).append(a.preference_rank)

    focus_pair: tuple[str, str] | None = None
    focus_rank: int | None = None
    if focus_student is not None:
        for a in assignments:
            focus_coach = view.coach_of(a)
            if a.student_id == focus_student and focus_coach is not None:
                focus_pair = (a.topic_id, focus_coach)
                focus_rank = a.preference_rank
                break

    def _flow_edge(pair: tuple[str, str], color: str, width: float) -> go.Scatter:
        tid, cid = pair
        ranks = pair_ranks[pair]
        topic = topic_by_id[tid]
        coach = coach_by_id.get(cid)
        code = topic.survey_code or tid
        hover = (
            f"{coach.name if coach is not None else cid} → {code}<br>"
            f"{len(ranks)} students: {_rank_breakdown(ranks)}"
        )
        (x0, y0), (x1, y1) = pos[f"T:{tid}"], pos[f"C:{cid}"]
        return go.Scatter(
            x=[x0, x1],
            y=[y0, y1],
            mode="lines",
            name=f"flow {code}→{cid}",
            line=dict(width=width, color=color),
            customdata=[hover],
            hovertemplate="%{customdata}<extra></extra>",
            showlegend=False,
        )

    flow_colors_used: set[int | None] = set()
    ordered_pairs = sorted(
        pair_ranks, key=lambda p: (natural_sort_key(p[0]), natural_sort_key(p[1]))
    )
    for pair in ordered_pairs:
        dominant = dominant_rank(pair_ranks[pair])
        flow_colors_used.add(dominant)
        if pair == focus_pair:
            continue
        if focus_pair is None:
            color = rgba(RANK_COLORS[dominant], _FLOW_ALPHA)
            width = min(6.0, 2.0 + 0.5 * len(pair_ranks[pair]))
        else:
            color = rgba(RANK_COLORS[dominant], _DIM_ALPHA)
            width = 1.0
        fig.add_trace(_flow_edge(pair, color, width))
    if focus_pair is not None:
        fig.add_trace(_flow_edge(focus_pair, rgba(RANK_COLORS[focus_rank], _FOCUS_ALPHA), 5.0))

    for rank in RANK_ORDER:
        if rank in flow_colors_used:
            fig.add_trace(
                go.Scatter(
                    x=[None],
                    y=[None],
                    mode="markers",
                    showlegend=True,
                    marker=dict(symbol="circle", size=9, color=RANK_COLORS[rank]),
                    name=f"{RANK_LABELS[rank]} flow",
                )
            )
    fig.add_trace(
        go.Scatter(
            x=[None],
            y=[None],
            mode="markers",
            showlegend=True,
            marker=dict(symbol="circle", size=11, color="#5B6475"),
            name="Topic (size = assigned)",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=[None],
            y=[None],
            mode="markers",
            showlegend=True,
            marker=dict(symbol="square", size=11, color=_COACH_COLOR),
            name="Coach (size = supervised)",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=[None],
            y=[None],
            mode="markers",
            showlegend=True,
            marker=dict(symbol="diamond", size=11, color="#3D4A5C"),
            name="Department (group centre)",
        )
    )
    for did in dept_ids:
        fig.add_trace(
            go.Scatter(
                x=[None],
                y=[None],
                mode="markers",
                showlegend=True,
                marker=dict(symbol="circle", size=11, color=palette.get(did, GREY)),
                name=f"Dept {did}",
            )
        )

    def _target_note(target: int | None) -> str:
        return f" · target {target}" if target is not None else ""

    fig.add_trace(
        go.Scatter(
            x=[pos[f"T:{t.topic_id}"][0] for t in selected],
            y=[pos[f"T:{t.topic_id}"][1] for t in selected],
            mode="markers",
            name="topics",
            customdata=[
                f"{topic_label(t)}<br>"
                f"Dept {t.department_id} · {topic_count.get(t.topic_id, 0)}/"
                f"{capacity_display(t.capacity)}{_target_note(t.target)}"
                for t in selected
            ],
            hovertemplate="%{customdata}<extra></extra>",
            marker=dict(
                symbol="circle",
                size=[18.0 + 6.0 * topic_count.get(t.topic_id, 0) for t in selected],
                color=[palette.get(t.department_id, GREY) for t in selected],
                line=dict(width=1, color="#FFFFFF"),
                opacity=0.95,
            ),
            showlegend=False,
        )
    )
    fig.add_trace(
        go.Scatter(
            x=[pos[f"C:{cid}"][0] for cid in coach_ids],
            y=[pos[f"C:{cid}"][1] for cid in coach_ids],
            mode="markers",
            name="coaches",
            customdata=[
                (
                    f"{coach_by_id[cid].name if cid in coach_by_id else cid}"
                    f"<br>{coach_load[cid]} / "
                    f"{capacity_display(coach_by_id[cid].capacity if cid in coach_by_id else None)}"
                    f"{_target_note(coach_by_id[cid].target if cid in coach_by_id else None)}"
                )
                for cid in coach_ids
            ],
            hovertemplate="%{customdata}<extra></extra>",
            marker=dict(
                symbol="square",
                size=[16.0 + 5.0 * coach_load[cid] for cid in coach_ids],
                color=_COACH_COLOR,
                line=dict(width=1, color="#FFFFFF"),
                opacity=0.95,
            ),
            showlegend=False,
        )
    )

    def _dept_hover(did: str) -> str:
        dept = dept_by_id.get(did)
        lo = "?" if dept is None else str(dept.desired_min)
        hi = "∞" if dept is None or dept.desired_max is None else str(dept.desired_max)
        return f"Dept {did}<br>{dept_assigned[did]} assigned · min {lo} / max {hi}"

    fig.add_trace(
        go.Scatter(
            x=[pos[f"D:{did}"][0] for did in dept_ids],
            y=[pos[f"D:{did}"][1] for did in dept_ids],
            mode="markers+text",
            text=[did for did in dept_ids],
            textposition="top center",
            textfont=dict(size=11),
            name="departments",
            customdata=[_dept_hover(did) for did in dept_ids],
            hovertemplate="%{customdata}<extra></extra>",
            marker=dict(
                symbol="diamond",
                size=26,
                color=[palette.get(did, GREY) for did in dept_ids],
                line=dict(width=1, color="#FFFFFF"),
                opacity=0.95,
            ),
            showlegend=False,
        )
    )

    if focus_pair is not None:
        topic = topic_by_id[focus_pair[0]]
        code = topic.survey_code or focus_pair[0]
        fig.add_annotation(
            xref="paper",
            yref="paper",
            x=0.01,
            y=0.99,
            xanchor="left",
            yanchor="top",
            showarrow=False,
            align="left",
            text=f"<b>{focus_student}</b><br>{code} · {RANK_LABELS[focus_rank]}",
            font=dict(size=12),
        )

    total = sum(topic_count.values())
    if assignments:
        title = (
            f"Topic-coach-department network — {total} assignments over "
            f"{len(selected)} topics, {len(coach_ids)} coaches, {len(dept_ids)} departments"
        )
    else:
        title = (
            "Topic-coach-department network — no assignments yet "
            f"(full catalogue: {len(selected)} topics, {len(coach_ids)} coaches, "
            f"{len(dept_ids)} departments)"
        )
    fig.update_layout(
        title=dict(text=title, x=0.01),
        xaxis=dict(visible=False, fixedrange=True),
        yaxis=dict(visible=False, fixedrange=True, scaleanchor="x", scaleratio=1),
        hovermode="closest",
        margin=_MARGIN,
        legend=HORIZONTAL_LEGEND,
    )
    return fig
