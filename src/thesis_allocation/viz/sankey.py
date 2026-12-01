from __future__ import annotations

from collections import Counter
from collections.abc import Iterable

from plotly import graph_objects as go

from thesis_allocation.engine.allocation_view import AllocationView, derive_allocation_view
from thesis_allocation.engine.entities import Assignment, Coach, Department, Student, Topic
from thesis_allocation.engine.labels import RANK_LABELS, shorten, topic_label
from thesis_allocation.viz.conventions import scaled_height
from thesis_allocation.viz.palette import (
    GREY,
    RANK_COLORS,
    category_color_map,
    dominant_rank,
    rgba,
)
from thesis_allocation.vocabulary import RANK_ORDER, natural_sort_key

_STUDENT_COLOR = "#B7BEC9"
_COACH_COLOR = "#6B7280"
_LINE_COLOR = "#111827"

_MODES = ("aggregate", "per_student")

_COLUMN_X = (0.0, 0.33, 0.66, 1.0)

_AGG_LINK_ALPHA = 0.45
_PER_STUDENT_ALPHA = 0.55
_NEUTRAL_LINK = rgba(_COACH_COLOR, 0.35)

_UNASSIGNED = "UNASSIGNED"
_UNASSIGNED_LABEL = "Unassigned"

_Chain = tuple[str, str | None, str | None, str | None, int | None]


def _chain_label(topic: Topic | None, topic_id: str) -> str:
    if topic is None:
        return shorten(topic_id)
    return topic_label(topic)


def _clean_coach_name(name: str) -> str:
    return " ".join(name.split()) or "coach"


def _rank_color(rank: int | None, alpha: float) -> str:
    return rgba(RANK_COLORS.get(rank, GREY), alpha)


def _column_y(count: int) -> list[float]:
    if count <= 0:
        return []
    if count == 1:
        return [0.5]
    step = 0.9 / (count - 1)
    return [0.05 + i * step for i in range(count)]


def _volume_order(ids: Iterable[str], volumes: dict[str, int]) -> list[str]:
    return sorted(ids, key=lambda k: (-volumes[k], natural_sort_key(k)))


def _resolve_chains(
    assignments: list[Assignment],
    view: AllocationView,
) -> list[_Chain]:
    chains: list[_Chain] = []
    for a in assignments:
        topic = view.topics_by_id.get(a.topic_id)
        if topic is None:
            chains.append((a.student_id, None, None, None, a.preference_rank))
        else:
            coach_id = view.coach_of(a)
            chains.append(
                (
                    a.student_id,
                    topic.topic_id,
                    coach_id,
                    topic.department_id,
                    a.preference_rank,
                )
            )
    return chains


def _add_rank_legend(fig: go.Figure) -> None:
    spans = "  |  ".join(
        f"<span style='color:{RANK_COLORS[rank]}'>■</span> {RANK_LABELS[rank]}"
        for rank in RANK_ORDER
    )
    fig.add_annotation(
        text=spans,
        xref="paper",
        yref="paper",
        x=0.5,
        xanchor="center",
        y=-0.02,
        yanchor="top",
        showarrow=False,
        font=dict(size=11, color=GREY),
    )


def _empty_fig(mode: str, n_students: int) -> go.Figure:
    fig = go.Figure(
        data=[
            go.Sankey(
                arrangement="perpendicular",
                node=dict(pad=14, thickness=18),
                link=dict(source=[], target=[], value=[]),
            )
        ]
    )
    fig.add_annotation(text="No assignments yet", showarrow=False, font=dict(color=GREY, size=14))
    height = 700 if mode == "aggregate" else scaled_height(6, n_students, minimum=900, cap=1600)
    fig.update_layout(
        title=dict(text=f"Allocation flows ({mode}) — {n_students} students · 0 assigned", x=0.01),
        margin=dict(l=10, r=10, t=48, b=110),
        height=height,
    )
    return fig


def build_sankey(
    students: list[Student],
    topics: list[Topic],
    coaches: list[Coach],
    departments: list[Department],
    assignments: list[Assignment],
    mode: str = "aggregate",
) -> go.Figure:
    if mode not in _MODES:
        raise ValueError(f"mode must be one of {_MODES}, got {mode!r}")
    if not assignments:
        return _empty_fig(mode, len(students))

    view = derive_allocation_view(topics, coaches, assignments, departments=departments)
    topic_by_id = view.topics_by_id
    coach_by_id = {c.coach_id: c for c in coaches}
    students_by_id = {s.student_id: s for s in students}
    chains = _resolve_chains(assignments, view)

    topic_volume: Counter[str] = Counter(c[1] for c in chains if c[1] is not None)
    coach_volume: Counter[str] = Counter(c[2] for c in chains if c[2] is not None)
    dept_volume: Counter[str] = Counter(c[3] for c in chains if c[3] is not None)
    topic_coach: Counter[tuple[str, str]] = Counter(
        (c[1], c[2]) for c in chains if c[1] is not None and c[2] is not None
    )
    coach_dept: Counter[tuple[str, str]] = Counter(
        (c[2], c[3]) for c in chains if c[2] is not None and c[3] is not None
    )
    topic_ranks: dict[str, list[int | None]] = {}
    for _sid, tid, _cid, _did, rank in chains:
        if tid is not None:
            topic_ranks.setdefault(tid, []).append(rank)

    assigned_ids = {a.student_id for a in assignments}
    unassigned = [s for s in students if s.student_id not in assigned_ids]
    routed = sum(1 for c in chains if c[1] is None)
    unassigned_count = len(unassigned) + routed

    def _student_label(sid: str) -> str:
        student = students_by_id.get(sid)
        return student.display_name if student is not None else sid

    def _t_label(tid: str) -> str:
        return _chain_label(topic_by_id[tid], tid)

    def _c_label(cid: str) -> str:
        coach = coach_by_id.get(cid)
        return _clean_coach_name(coach.name) if coach is not None else cid

    if mode == "aggregate":
        student_col = [("S:ALL", "Students", _STUDENT_COLOR)]
    else:
        out_degree: Counter[str] = Counter(c[0] for c in chains)
        for s in unassigned:
            out_degree[s.student_id] += 1
        student_ids = [s.student_id for s in students]
        student_ids += [sid for sid in out_degree if sid not in students_by_id]
        student_col = [
            (f"S:{sid}", _student_label(sid), rgba(_STUDENT_COLOR, 0.8))
            for sid in _volume_order(student_ids, out_degree)
        ]

    topic_order = _volume_order(topic_volume, topic_volume)
    dept_palette = category_color_map(sorted(dept_volume, key=natural_sort_key))
    topic_col = [
        (
            f"T:{tid}",
            _t_label(tid),
            rgba(dept_palette.get(topic_by_id[tid].department_id, GREY), 0.8),
        )
        for tid in topic_order
    ]
    coach_col = [
        (f"C:{cid}", _c_label(cid), rgba(_COACH_COLOR, 0.8))
        for cid in _volume_order(coach_volume, coach_volume)
    ]
    dept_volumes: dict[str, int] = dict(dept_volume)
    if unassigned_count:
        dept_volumes[_UNASSIGNED] = unassigned_count
    dept_col = [
        (
            f"D:{did}",
            _UNASSIGNED_LABEL if did == _UNASSIGNED else did,
            rgba(GREY, 0.8) if did == _UNASSIGNED else rgba(dept_palette.get(did, GREY), 0.9),
        )
        for did in _volume_order(dept_volumes, dept_volumes)
    ]

    columns = [student_col, topic_col, coach_col, dept_col]
    labels: list[str] = []
    node_colors: list[str] = []
    node_x: list[float] = []
    node_y: list[float] = []
    index: dict[str, int] = {}
    for col_i, col in enumerate(columns):
        ys = _column_y(len(col))
        for (key, label, color), y in zip(col, ys, strict=True):
            index[key] = len(labels)
            labels.append(label)
            node_colors.append(color)
            node_x.append(_COLUMN_X[col_i])
            node_y.append(y)

    sources: list[int] = []
    targets: list[int] = []
    values: list[int] = []
    link_colors: list[str] = []
    hovers: list[str] = []

    def _add(src: str, dst: str, value: int, color: str, hover: str) -> None:
        sources.append(index[src])
        targets.append(index[dst])
        values.append(value)
        link_colors.append(color)
        hovers.append(hover)

    if mode == "aggregate":
        for tid in topic_order:
            count = topic_volume[tid]
            rank = dominant_rank(topic_ranks[tid])
            _add(
                "S:ALL",
                f"T:{tid}",
                count,
                _rank_color(rank, _AGG_LINK_ALPHA),
                f"Students → {_t_label(tid)}: {count} student(s) · dominant: "
                f"{RANK_LABELS.get(rank, 'Unranked')}",
            )
        if unassigned_count:
            _add(
                "S:ALL",
                f"D:{_UNASSIGNED}",
                unassigned_count,
                rgba(GREY, _AGG_LINK_ALPHA),
                f"Students → {_UNASSIGNED_LABEL}: {unassigned_count} student(s)",
            )
    else:
        for sid, tid, _cid, _did, rank in chains:
            rank_label = RANK_LABELS.get(rank, "Unranked")
            if tid is None:
                _add(
                    f"S:{sid}",
                    f"D:{_UNASSIGNED}",
                    1,
                    rgba(GREY, _PER_STUDENT_ALPHA),
                    f"{_student_label(sid)} → {_UNASSIGNED_LABEL} — {rank_label}",
                )
            else:
                _add(
                    f"S:{sid}",
                    f"T:{tid}",
                    1,
                    _rank_color(rank, _PER_STUDENT_ALPHA),
                    f"{_student_label(sid)} → {_t_label(tid)} — {rank_label}",
                )
        for s in unassigned:
            _add(
                f"S:{s.student_id}",
                f"D:{_UNASSIGNED}",
                1,
                rgba(GREY, _PER_STUDENT_ALPHA),
                f"{_student_label(s.student_id)} → {_UNASSIGNED_LABEL} (no assignment)",
            )

    for (tid, cid), count in sorted(topic_coach.items()):
        _add(
            f"T:{tid}",
            f"C:{cid}",
            count,
            _NEUTRAL_LINK,
            f"{_t_label(tid)} → {_c_label(cid)}: {count} student(s)",
        )
    for (cid, did), count in sorted(coach_dept.items()):
        _add(
            f"C:{cid}",
            f"D:{did}",
            count,
            _NEUTRAL_LINK,
            f"{_c_label(cid)} → {did}: {count} student(s)",
        )

    fig = go.Figure(
        data=[
            go.Sankey(
                arrangement="perpendicular",
                node=dict(
                    label=labels,
                    color=node_colors,
                    line=dict(color=rgba(_LINE_COLOR, 0.4), width=1),
                    pad=14,
                    thickness=18,
                    x=node_x,
                    y=node_y,
                ),
                link=dict(
                    source=sources,
                    target=targets,
                    value=values,
                    color=link_colors,
                    customdata=[[h] for h in hovers],
                    hovertemplate="%{customdata[0]}<extra></extra>",
                ),
            )
        ]
    )

    title = f"Allocation flows ({mode}) — {len(students)} students · {len(assignments)} assigned"
    if unassigned_count:
        title += f" · {unassigned_count} unassigned"
    height = 700 if mode == "aggregate" else scaled_height(6, len(students), minimum=900, cap=1600)
    fig.update_layout(
        title=dict(text=title, x=0.01),
        margin=dict(l=10, r=10, t=48, b=110),
        height=height,
    )
    _add_rank_legend(fig)
    return fig
