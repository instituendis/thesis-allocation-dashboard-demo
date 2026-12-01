from __future__ import annotations

import plotly.graph_objects as go
import plotly.io as pio

from thesis_allocation.engine.entities import Assignment
from thesis_allocation.viz import network
from thesis_allocation.viz.palette import RANK_COLORS, rgba


def _assignment(sid: str, tid: str, rank: int | None) -> Assignment:
    cost = 0 if rank == 1 else (rank - 1 if rank is not None else 200)
    return Assignment(student_id=sid, topic_id=tid, preference_rank=rank, effective_cost=cost)


def _assignments() -> list[Assignment]:
    return [_assignment("s1", "t1", 1), _assignment("s2", "t2", 1), _assignment("s3", "t3", 3)]


def _network(small_world: dict[str, list], assignments: list[Assignment], **kwargs) -> go.Figure:
    return network.build_network(
        small_world["topics"],
        small_world["coaches"],
        small_world["departments"],
        assignments,
        **kwargs,
    )


def _node_traces(fig: go.Figure) -> list[go.Scatter]:
    return [
        t
        for t in fig.data
        if t.mode in ("markers", "markers+text") and any(v is not None for v in t.x)
    ]


def _flow_traces(fig: go.Figure) -> list[go.Scatter]:
    return [t for t in fig.data if t.mode == "lines" and t.hoverinfo != "skip"]


def test_single_figure_with_symbol_grouped_nodes(small_world):
    fig = _network(small_world, _assignments())
    assert isinstance(fig, go.Figure)
    node_traces = _node_traces(fig)
    assert [t.marker.symbol for t in node_traces] == ["circle", "square", "diamond"]
    assert [len(t.x) for t in node_traces] == [3, 2, 2]


def test_layout_is_deterministic(small_world):
    first = _network(small_world, _assignments())
    second = _network(small_world, _assignments())
    assert first.to_json() == second.to_json()


def test_student_edges_coloured_by_dominant_rank(small_world):
    fig = _network(small_world, _assignments())
    flows = {t.name: t for t in _flow_traces(fig)}
    assert flows["flow T1→c1"].line.color == rgba(RANK_COLORS[1], 0.55)
    assert flows["flow T1→c1"].line.width == 2.5
    assert flows["flow T3→c2"].line.color == rgba(RANK_COLORS[3], 0.55)
    assert flows["flow T3→c2"].line.width == 2.5


def test_focus_student_highlights_edge_and_dims_others(small_world):
    fig = _network(small_world, _assignments(), focus_student="s1")
    flows = {t.name: t for t in _flow_traces(fig)}
    assert flows["flow T1→c1"].line.color == rgba(RANK_COLORS[1], 1.0)
    assert flows["flow T1→c1"].line.width == 5
    assert flows["flow T3→c2"].line.color == rgba(RANK_COLORS[3], 0.12)
    assert flows["flow T3→c2"].line.width == 1
    assert fig.layout.annotations and "s1" in fig.layout.annotations[0].text


def test_unknown_focus_id_behaves_like_none(small_world):
    plain = _network(small_world, _assignments())
    ghost = _network(small_world, _assignments(), focus_student="ghost")
    assert ghost.to_json() == plain.to_json()
    assert not plain.layout.annotations


def test_empty_assignments_fall_back_to_full_graph(small_world):
    fig = _network(small_world, [])
    assert [len(t.x) for t in _node_traces(fig)] == [3, 2, 2]
    assert "no assignments" in fig.layout.title.text


def test_axes_hidden_hover_closest_and_no_template_pinned(small_world):
    fig = _network(small_world, _assignments())
    assert fig.layout.xaxis.visible is False
    assert fig.layout.yaxis.visible is False
    assert fig.layout.hovermode == "closest"
    assert fig.layout.template == pio.templates[pio.templates.default]
