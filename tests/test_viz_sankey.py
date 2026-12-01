from __future__ import annotations

import plotly.graph_objects as go
import plotly.io as pio
import pytest

from thesis_allocation.engine.entities import Assignment
from thesis_allocation.engine.labels import RANK_LABELS
from thesis_allocation.viz import sankey
from thesis_allocation.viz.palette import GREY, RANK_COLORS, rgba

_NEUTRAL = rgba("#6B7280", 0.35)


def _assignment(sid: str, tid: str, rank: int | None) -> Assignment:
    return Assignment(
        student_id=sid,
        topic_id=tid,
        preference_rank=rank,
        effective_cost=0 if rank == 1 else ((rank - 1) if rank is not None else 200),
    )


def _build(small_world, assignments: list[Assignment], mode: str = "aggregate") -> go.Figure:
    return sankey.build_sankey(
        small_world["students"],
        small_world["topics"],
        small_world["coaches"],
        small_world["departments"],
        assignments,
        mode=mode,
    )


def _links_between(trace: go.Sankey, src_label: str, dst_prefix: str) -> list[int]:
    labels = list(trace.node.label)
    return [
        i
        for i, (s, t) in enumerate(zip(trace.link.source, trace.link.target, strict=True))
        if labels[s] == src_label and labels[t].startswith(dst_prefix)
    ]


def _column_indices(trace: go.Sankey, x: float) -> list[int]:
    return [i for i, value in enumerate(trace.node.x) if value == x]


def test_aggregate_single_trace_four_columns(small_world):
    assignments = [
        _assignment("s1", "t1", 1),
        _assignment("s2", "t1", 2),
        _assignment("s3", "t3", 1),
    ]
    fig = _build(small_world, assignments)
    assert isinstance(fig, go.Figure)
    assert len(fig.data) == 1
    trace = fig.data[0]
    assert trace.type == "sankey"

    labels = list(trace.node.label)
    assert len(labels) == 7
    assert labels.count("Students") == 1
    xs = list(trace.node.x)
    assert xs.count(0.0) == 1
    assert xs.count(0.33) == 2
    assert xs.count(0.66) == 2
    assert xs.count(1.0) == 2
    topic_ys = [trace.node.y[i] for i in _column_indices(trace, 0.33)]
    assert min(topic_ys) == pytest.approx(0.05)


def test_per_student_single_trace_student_nodes(small_world):
    assignments = [
        _assignment("s1", "t1", 1),
        _assignment("s2", "t2", 2),
        _assignment("s3", "t3", None),
    ]
    fig = _build(small_world, assignments, mode="per_student")
    assert len(fig.data) == 1
    trace = fig.data[0]
    assert trace.type == "sankey"

    labels = list(trace.node.label)
    assert len(_column_indices(trace, 0.0)) == 3
    assert "Last-s1, First (s1)" in labels
    assert {"Coach c1", "Coach c2"} <= set(labels)


def test_aggregate_students_topic_values_sum_to_assignments(small_world):
    assignments = [
        _assignment("s1", "t1", 1),
        _assignment("s2", "t1", 2),
        _assignment("s3", "t3", 1),
    ]
    trace = _build(small_world, assignments).data[0]
    indices = _links_between(trace, "Students", "T")
    assert len(indices) == 2
    assert sum(trace.link.value[i] for i in indices) == 3


def test_per_student_one_link_per_assignment(small_world):
    assignments = [
        _assignment("s1", "t1", 1),
        _assignment("s2", "t2", 2),
        _assignment("s3", "t3", None),
    ]
    trace = _build(small_world, assignments, mode="per_student").data[0]
    student_links = [i for i, s in enumerate(trace.link.source) if trace.node.x[s] == 0.0]
    assert len(student_links) == 3
    assert all(trace.link.value[i] == 1 for i in student_links)
    assert len(trace.link.source) == 3 + 5


def test_aggregate_dominant_rank_link_colour(small_world):
    assignments = [
        _assignment("s1", "t1", 2),
        _assignment("s2", "t1", 1),
        _assignment("s3", "t2", None),
    ]
    trace = _build(small_world, assignments).data[0]
    t1 = _links_between(trace, "Students", "T1")[0]
    t2 = _links_between(trace, "Students", "T2")[0]
    assert trace.link.color[t1] == rgba(RANK_COLORS[1], 0.45)
    assert trace.link.color[t2] == rgba(GREY, 0.45)
    assert trace.link.value[t1] == 2
    assert trace.link.value[t2] == 1


def test_aggregate_dominant_rank_tie_and_majority(small_world):
    assignments = [
        _assignment("s1", "t1", 2),
        _assignment("s2", "t1", 2),
        _assignment("s3", "t1", 1),
    ]
    trace = _build(small_world, assignments).data[0]
    t1 = _links_between(trace, "Students", "T1")[0]
    assert trace.link.color[t1] == rgba(RANK_COLORS[2], 0.45)


def test_per_student_rank_colour_and_hover(small_world):
    assignments = [
        _assignment("s1", "t1", 1),
        _assignment("s2", "t2", 3),
        _assignment("s3", "t3", None),
    ]
    trace = _build(small_world, assignments, mode="per_student").data[0]
    first = _links_between(trace, "Last-s1, First (s1)", "T1")[0]
    third = _links_between(trace, "Last-s3, First (s3)", "T3")[0]
    assert trace.link.color[first] == rgba(RANK_COLORS[1], 0.55)
    assert trace.link.customdata[first][0] == "Last-s1, First (s1) → T1 · Topic t1 — 1st choice"
    assert trace.link.color[third] == rgba(RANK_COLORS[None], 0.55)
    assert trace.link.customdata[third][0].endswith("— Unranked")
    downstream = [
        trace.link.color[i]
        for i, s in enumerate(trace.link.source)
        if trace.node.x[s] in (0.33, 0.66)
    ]
    assert downstream and set(downstream) == {_NEUTRAL}


def test_topic_column_ordered_by_volume_descending(small_world):
    assignments = [
        _assignment("s1", "t2", 1),
        _assignment("s2", "t2", 2),
        _assignment("s3", "t1", 1),
    ]
    trace = _build(small_world, assignments).data[0]
    labels = list(trace.node.label)
    topic_ids = _column_indices(trace, 0.33)
    assert len(topic_ids) == 2
    busiest = min(topic_ids, key=lambda i: trace.node.y[i])
    assert labels[busiest].startswith("T2 ·")
    assert not any(label.startswith("T3 ·") for label in labels)


def test_unassigned_bucket_present_only_when_needed(small_world):
    assignments = [_assignment("s1", "t1", 1)]
    fig = _build(small_world, assignments)
    trace = fig.data[0]
    labels = list(trace.node.label)
    unassigned_idx = labels.index("Unassigned")
    assert trace.node.x[unassigned_idx] == 1.0
    assert trace.node.color[unassigned_idx] == rgba(GREY, 0.8)
    (link,) = _links_between(trace, "Students", "Unassigned")
    assert trace.link.value[link] == 2

    pfig = _build(small_world, assignments, mode="per_student")
    ptrace = pfig.data[0]
    assert "Unassigned" in list(ptrace.node.label)
    s2_link = _links_between(ptrace, "Last-s2, First (s2)", "Unassigned")[0]
    assert ptrace.link.value[s2_link] == 1
    assert ptrace.link.color[s2_link] == rgba(GREY, 0.55)

    full = [
        _assignment("s1", "t1", 1),
        _assignment("s2", "t2", 2),
        _assignment("s3", "t3", 3),
    ]
    for mode in ("aggregate", "per_student"):
        assert "Unassigned" not in list(_build(small_world, full, mode).data[0].node.label)


def test_rank_legend_annotation_and_margins(small_world):
    assignments = [_assignment("s1", "t1", 1), _assignment("s2", "t2", 2)]
    for mode in ("aggregate", "per_student"):
        fig = _build(small_world, assignments, mode)
        legends = [a for a in fig.layout.annotations if "1st choice" in (a.text or "")]
        assert len(legends) == 1
        text = legends[0].text
        for rank in (1, 2, 3, 4, 5, None):
            assert f"■</span> {RANK_LABELS[rank]}" in text
            assert RANK_COLORS[rank] in text
        assert fig.layout.margin.b == 110


def test_title_includes_mode(small_world):
    assignments = [_assignment("s1", "t1", 1)]
    for mode in ("aggregate", "per_student"):
        fig = _build(small_world, assignments, mode)
        assert mode in fig.layout.title.text


def test_heights(small_world, factories):
    assignments = [_assignment("s1", "t1", 1)]
    assert _build(small_world, assignments).layout.height == 700
    assert _build(small_world, assignments, mode="per_student").layout.height == 900

    students = [factories.make_student(f"s{i}") for i in range(250)]
    few = [_assignment("s0", "t1", 1)]
    big = sankey.build_sankey(
        students,
        small_world["topics"],
        small_world["coaches"],
        small_world["departments"],
        few,
        mode="per_student",
    )
    assert big.layout.height == 1500


def test_no_template_override(small_world):
    assignments = [_assignment("s1", "t1", 1)]
    for mode in ("aggregate", "per_student"):
        fig = _build(small_world, assignments, mode)
        assert fig.layout.template == pio.templates[pio.templates.default]


def test_rejects_unknown_mode(small_world):
    with pytest.raises(ValueError):
        _build(small_world, [], mode="bogus")


def test_empty_assignments_show_annotation(small_world):
    for mode in ("aggregate", "per_student"):
        fig = _build(small_world, [], mode=mode)
        assert len(fig.data) == 1
        trace = fig.data[0]
        assert trace.type == "sankey"
        assert not list(trace.link.source)
        assert any("No assignments yet" in (a.text or "") for a in fig.layout.annotations)
