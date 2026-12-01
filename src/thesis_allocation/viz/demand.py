from __future__ import annotations

from collections.abc import Sequence

from plotly import graph_objects as go

from thesis_allocation.engine.entities import Topic, is_unconstrained
from thesis_allocation.engine.labels import capacity_display
from thesis_allocation.viz.conventions import scaled_height
from thesis_allocation.viz.palette import ACCENT_COLOR, GREY, RANK_COLORS
from thesis_allocation.vocabulary import natural_sort_key

_HEIGHT_CAP = 1400
_MIN_HEIGHT = 500
_PER_TOPIC = 18


def build_demand_vs_capacity(
    topic_demand: dict[str, dict[str, int]],
    topics: Sequence[Topic],
) -> go.Figure:
    ordered = sorted(topics, key=lambda t: natural_sort_key(t.survey_code))

    y = []
    first_choice = []
    assigned = []
    capacity = []
    customdata = []
    for topic in ordered:
        bucket = topic_demand.get(
            topic.topic_id,
            {
                "first_choice": 0,
                "top3_requests": 0,
                "requests": 0,
                "assigned": 0,
                "capacity": topic.capacity,
            },
        )
        raw_capacity = bucket.get("capacity", topic.capacity)
        unbounded = raw_capacity is not None and is_unconstrained(raw_capacity)
        capacity.append(None if raw_capacity is None or unbounded else raw_capacity)
        cap_display = capacity_display(raw_capacity)
        y.append(topic.survey_code)
        first_choice.append(bucket.get("first_choice", 0))
        assigned.append(bucket.get("assigned", 0))
        customdata.append(
            (
                topic.title,
                bucket.get("first_choice", 0),
                bucket.get("top3_requests", 0),
                bucket.get("requests", 0),
                bucket.get("assigned", 0),
                cap_display,
                "—" if topic.target is None else topic.target,
            )
        )
    hover_lines = (
        "%{customdata[0]}<br>"
        "First-choice requests: %{customdata[1]}<br>"
        "Top-3 requests: %{customdata[2]}<br>"
        "Requests: %{customdata[3]}<br>"
        "Assigned: %{customdata[4]}<br>"
        "Capacity: %{customdata[5]}<br>"
        "Target: %{customdata[6]}"
        "<extra></extra>"
    )

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            y=y,
            x=first_choice,
            name="First-choice requests",
            orientation="h",
            marker=dict(color=RANK_COLORS[1]),
            customdata=customdata,
            hovertemplate=hover_lines,
        )
    )
    fig.add_trace(
        go.Bar(
            y=y,
            x=assigned,
            name="Assigned",
            orientation="h",
            marker=dict(color=ACCENT_COLOR),
            customdata=customdata,
            hovertemplate=hover_lines,
        )
    )
    fig.add_trace(
        go.Scatter(
            y=y,
            x=capacity,
            name="Capacity",
            mode="markers",
            marker=dict(color=GREY, symbol="diamond", size=10),
            customdata=customdata,
            hovertemplate=hover_lines,
        )
    )
    if any(topic.target is not None for topic in ordered):
        fig.add_trace(
            go.Scatter(
                y=y,
                x=[topic.target for topic in ordered],
                name="Target",
                mode="markers",
                marker=dict(color=RANK_COLORS[2], symbol="diamond", size=10),
                customdata=customdata,
                hovertemplate=hover_lines,
            )
        )
    fig.update_layout(
        barmode="group",
        height=scaled_height(_PER_TOPIC, len(ordered), minimum=_MIN_HEIGHT, cap=_HEIGHT_CAP),
        xaxis=dict(title="Students"),
        yaxis=dict(autorange="reversed"),
    )
    return fig


def build_hot_topics(
    topic_demand: dict[str, dict[str, int]],
    topics: Sequence[Topic],
    top_n: int = 15,
) -> go.Figure:
    by_id = {t.topic_id: t for t in topics}
    ranked = sorted(
        by_id.values(),
        key=lambda t: (
            -int(topic_demand.get(t.topic_id, {}).get("requests", 0)),
            -int(topic_demand.get(t.topic_id, {}).get("first_choice", 0)),
            natural_sort_key(t.survey_code),
        ),
    )[:top_n]

    y: list[str] = []
    first_choice: list[int] = []
    requests: list[int] = []
    capacity: list[int | None] = []
    customdata: list[tuple] = []
    for topic in ranked:
        bucket = topic_demand.get(topic.topic_id, {})
        raw_capacity = bucket.get("capacity", topic.capacity)
        unbounded = raw_capacity is not None and is_unconstrained(raw_capacity)
        capacity.append(None if raw_capacity is None or unbounded else raw_capacity)
        cap_display = capacity_display(raw_capacity)
        y.append(topic.survey_code)
        first_choice.append(int(bucket.get("first_choice", 0)))
        requests.append(int(bucket.get("requests", 0)))
        customdata.append(
            (
                topic.title,
                int(bucket.get("first_choice", 0)),
                int(bucket.get("top3_requests", 0)),
                int(bucket.get("requests", 0)),
                cap_display,
            )
        )
    hover_lines = (
        "%{customdata[0]}<br>"
        "First-choice requests: %{customdata[1]}<br>"
        "Top-3 requests: %{customdata[2]}<br>"
        "Requests: %{customdata[3]}<br>"
        "Capacity: %{customdata[4]}"
        "<extra></extra>"
    )

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            y=y,
            x=requests,
            name="Requests (any rank)",
            orientation="h",
            marker=dict(color=ACCENT_COLOR),
            customdata=customdata,
            hovertemplate=hover_lines,
        )
    )
    fig.add_trace(
        go.Bar(
            y=y,
            x=first_choice,
            name="First-choice requests",
            orientation="h",
            marker=dict(color=RANK_COLORS[1]),
            customdata=customdata,
            hovertemplate=hover_lines,
        )
    )
    fig.add_trace(
        go.Scatter(
            y=y,
            x=capacity,
            name="Capacity",
            mode="markers",
            marker=dict(color=GREY, symbol="diamond", size=10),
            customdata=customdata,
            hovertemplate=hover_lines,
        )
    )
    fig.update_layout(
        barmode="overlay",
        height=scaled_height(_PER_TOPIC, len(ranked), minimum=_MIN_HEIGHT, cap=_HEIGHT_CAP),
        xaxis=dict(title="Students requesting the topic"),
        yaxis=dict(autorange="reversed"),
    )
    return fig
