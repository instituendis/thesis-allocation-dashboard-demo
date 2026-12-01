from __future__ import annotations

from collections.abc import Callable, Sequence

from plotly import graph_objects as go

from thesis_allocation.engine.allocation_view import derive_allocation_view
from thesis_allocation.engine.entities import Assignment, Coach, Department, Student, Topic
from thesis_allocation.engine.labels import rank_label, topic_label
from thesis_allocation.viz.conventions import empty_figure, scaled_height
from thesis_allocation.viz.palette import ACCENT_COLOR
from thesis_allocation.vocabulary import natural_sort_key

_COST_COLORSCALE = [
    [0.00, "#D73027"],
    [0.25, "#FC8D59"],
    [0.50, "#FEE08B"],
    [0.75, "#91CF60"],
    [1.00, "#1A9850"],
]

_COUNT_COLORSCALE = [[0.0, "#4B5563"], [1.0, ACCENT_COLOR]]

_MARGIN = dict(l=20, r=20, t=52, b=40)


def build_student_topic_heatmap(
    students: Sequence[Student],
    topics: Sequence[Topic],
    assignments: Sequence[Assignment],
) -> go.Figure:
    title = "Student × topic cost map — only assigned cells are filled"
    if not students or not topics:
        return empty_figure(title, margin=_MARGIN)

    ordered_students = sorted(students, key=lambda s: natural_sort_key(s.student_id))
    ordered_topics = sorted(topics, key=lambda t: natural_sort_key(t.survey_code))
    col_of = {t.topic_id: i for i, t in enumerate(ordered_topics)}

    assigned: dict[str, Assignment] = {}
    for a in assignments:
        if a.topic_id in col_of and a.student_id not in assigned:
            assigned[a.student_id] = a

    n_rows, n_cols = len(ordered_students), len(ordered_topics)
    z: list[list[float]] = [[float("nan")] * n_cols for _ in range(n_rows)]
    customdata: list[list[list[str]]] = []
    for r, student in enumerate(ordered_students):
        row_data: list[list[str]] = []
        for c, topic in enumerate(ordered_topics):
            a = assigned.get(student.student_id)
            if a is not None and a.topic_id == topic.topic_id:
                z[r][c] = float(a.effective_cost)
                rank_text = rank_label(a.preference_rank)
                forced = "yes" if a.forced else "no"
            else:
                rank_text, forced = rank_label(None), "no"
            row_data.append([student.display_name, topic_label(topic), rank_text, forced])
        customdata.append(row_data)

    zmax = max(max((int(a.effective_cost) for a in assigned.values()), default=0), 1)

    fig = go.Figure(
        data=[
            go.Heatmap(
                z=z,
                x=[t.survey_code for t in ordered_topics],
                y=[s.display_name for s in ordered_students],
                colorscale=_COST_COLORSCALE,
                reversescale=True,
                zmin=0,
                zmax=zmax,
                colorbar=dict(title="Cost"),
                customdata=customdata,
                hovertemplate=(
                    "%{customdata[0]}<br>%{customdata[1]}<br>"
                    "%{customdata[2]} · cost %{z}<br>forced: %{customdata[3]}"
                    "<extra></extra>"
                ),
            )
        ]
    )
    fig.update_layout(
        title=dict(text=title, x=0.01),
        height=scaled_height(12, n_rows, minimum=500, cap=1400),
        xaxis=dict(tickangle=-45, automargin=True),
        yaxis=dict(autorange="reversed", automargin=True),
        margin=_MARGIN,
    )
    return fig


def _count_heatmap(
    title: str,
    rows: Sequence[tuple[str, str, str]],
    topics: Sequence[Topic],
    assignments: Sequence[Assignment],
    row_for: Callable[[Assignment], str | None],
) -> go.Figure:
    if not rows or not topics:
        return empty_figure(title, margin=_MARGIN)

    col_of = {t.topic_id: i for i, t in enumerate(topics)}
    row_of = {row_id: r for r, (row_id, _, _) in enumerate(rows)}

    counts: dict[tuple[int, int], int] = {}
    for a in assignments:
        col = col_of.get(a.topic_id)
        if col is None:
            continue
        row_id = row_for(a)
        if row_id is None or row_id not in row_of:
            continue
        key = (row_of[row_id], col)
        counts[key] = counts.get(key, 0) + 1

    n_rows, n_cols = len(rows), len(topics)
    z: list[list[float]] = [[float("nan")] * n_cols for _ in range(n_rows)]
    for (r, c), count in counts.items():
        z[r][c] = float(count)

    customdata = [[[name, topic_label(topic), note] for topic in topics] for _, name, note in rows]

    fig = go.Figure(
        data=[
            go.Heatmap(
                z=z,
                x=[t.survey_code for t in topics],
                y=[row_id for row_id, _, _ in rows],
                colorscale=_COUNT_COLORSCALE,
                zmin=0,
                zmax=max(max(counts.values(), default=0), 1),
                colorbar=dict(title="Students"),
                customdata=customdata,
                hovertemplate=(
                    "%{customdata[0]}<br>%{customdata[1]}<br>"
                    "%{z} student(s)%{customdata[2]}<extra></extra>"
                ),
            )
        ]
    )
    fig.update_layout(
        title=dict(text=title, x=0.01),
        height=500,
        xaxis=dict(tickangle=-45, automargin=True),
        yaxis=dict(autorange="reversed", automargin=True),
        margin=_MARGIN,
    )
    return fig


def build_coach_topic_heatmap(
    topics: Sequence[Topic],
    coaches: Sequence[Coach],
    assignments: Sequence[Assignment],
) -> go.Figure:
    ordered_topics = sorted(topics, key=lambda t: natural_sort_key(t.survey_code))
    rows = [
        (
            c.coach_id,
            " ".join(c.name.split()) or c.coach_id,
            "",
        )
        for c in sorted(coaches, key=lambda c: natural_sort_key(c.coach_id))
    ]

    view = derive_allocation_view(ordered_topics, coaches, assignments)

    def row_for(a: Assignment) -> str | None:
        return view.coach_of(a)

    return _count_heatmap(
        "Coach × topic load — students per coach-topic pair",
        rows,
        ordered_topics,
        assignments,
        row_for,
    )


def build_department_topic_heatmap(
    topics: Sequence[Topic],
    departments: Sequence[Department],
    assignments: Sequence[Assignment],
) -> go.Figure:
    ordered_topics = sorted(topics, key=lambda t: natural_sort_key(t.survey_code))
    rows = [
        (d.department_id, d.department_id, f"desired min {d.desired_min}")
        for d in sorted(departments, key=lambda d: natural_sort_key(d.department_id))
    ]
    view = derive_allocation_view(ordered_topics, (), assignments, departments=departments)

    def row_for(a: Assignment) -> str | None:
        topic = view.topics_by_id.get(a.topic_id)
        return topic.department_id if topic is not None else None

    return _count_heatmap(
        "Department × topic load — students per department-topic pair",
        rows,
        ordered_topics,
        assignments,
        row_for,
    )
