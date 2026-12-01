from __future__ import annotations

import math

import plotly.graph_objects as go
import plotly.io as pio

from thesis_allocation.engine.entities import Assignment
from thesis_allocation.engine.labels import RANK_LABELS
from thesis_allocation.viz import heatmap
from thesis_allocation.viz.palette import ACCENT_COLOR


def _assignment(
    sid: str, tid: str, rank: int | None, cost: int, forced: bool = False
) -> Assignment:
    return Assignment(sid, tid, rank, cost, forced=forced)


def _single_heatmap(fig: go.Figure) -> go.Heatmap:
    assert len(fig.data) == 1
    trace = fig.data[0]
    assert isinstance(trace, go.Heatmap)
    return trace


def _has_no_data_annotation(fig: go.Figure) -> bool:
    return any(a.text == "No data to display" for a in fig.layout.annotations)


def test_student_topic_heatmap_matrix_and_costs(small_world):
    assignments = [
        _assignment("s1", "t1", 1, 1),
        _assignment("s2", "t3", None, 6),
        _assignment("s3", "t3", None, 2, forced=True),
    ]
    fig = heatmap.build_student_topic_heatmap(
        small_world["students"], small_world["topics"], assignments
    )
    trace = _single_heatmap(fig)

    assert list(trace.x) == ["T1", "T2", "T3"]
    assert len(trace.y) == 3
    assert trace.y[0].endswith("(s1)")
    assert trace.y[1].endswith("(s2)") and trace.y[2].endswith("(s3)")
    assert trace.z[0][0] == 1
    assert trace.z[1][2] == 6
    assert trace.z[2][2] == 2
    unassigned = [(0, 1), (0, 2), (1, 0), (1, 1), (2, 0), (2, 1)]
    assert all(math.isnan(trace.z[r][c]) for r, c in unassigned)
    assert trace.zmin == 0
    assert trace.zmax == 6


def test_student_topic_heatmap_hover_fields(small_world):
    assignments = [_assignment("s1", "t1", 1, 1), _assignment("s3", "t3", None, 2, forced=True)]
    fig = heatmap.build_student_topic_heatmap(
        small_world["students"], small_world["topics"], assignments
    )
    trace = _single_heatmap(fig)

    assert trace.hovertemplate
    customdata = trace.customdata
    assert customdata[0][0][0] == small_world["students"][0].display_name
    assert customdata[0][0][1].startswith("T1 · ")
    assert customdata[0][0][2] == RANK_LABELS[1]
    assert customdata[0][0][3] == "no"
    assert customdata[1][2][2] == RANK_LABELS[None]
    assert customdata[1][2][3] == "no"
    assert customdata[2][2][2] == RANK_LABELS[None]
    assert customdata[2][2][3] == "yes"


def test_student_topic_heatmap_layout_scale_and_template(small_world):
    fig = heatmap.build_student_topic_heatmap(
        small_world["students"], small_world["topics"], [_assignment("s1", "t1", 1, 1)]
    )
    trace = _single_heatmap(fig)

    assert fig.layout.template == pio.templates[pio.templates.default]
    assert fig.layout.paper_bgcolor is None and fig.layout.plot_bgcolor is None
    assert "assigned" in fig.layout.title.text.lower()
    assert fig.layout.height == 500
    assert fig.layout.xaxis.tickangle == -45
    assert trace.reversescale is True
    scale_colors = [stop[1] for stop in trace.colorscale]
    assert scale_colors[0] == "#D73027" and scale_colors[-1] == "#1A9850"


def test_student_topic_heatmap_height_formula(factories):
    students = [factories.make_student(f"s{i:03d}", preferences=("t1",)) for i in range(120)]
    topics = [factories.make_topic("t1")]
    tall = heatmap.build_student_topic_heatmap(students, topics, [])
    short = heatmap.build_student_topic_heatmap(students[:2], topics, [])
    assert tall.layout.height == 1400
    assert short.layout.height == 500


def test_student_topic_heatmap_natural_order(factories):
    topics = [
        factories.make_topic("t10", survey_code="T10"),
        factories.make_topic("t2", survey_code="T2"),
        factories.make_topic("t1", survey_code="T1"),
    ]
    students = [factories.make_student("s10"), factories.make_student("s2")]
    fig = heatmap.build_student_topic_heatmap(students, topics, [])
    trace = _single_heatmap(fig)
    assert list(trace.x) == ["T1", "T2", "T10"]
    assert trace.y[0].endswith("(s2)") and trace.y[1].endswith("(s10)")


def test_student_topic_heatmap_truncates_long_title(factories):
    topic = factories.make_topic("t9", survey_code="T9", title="x" * 60)
    fig = heatmap.build_student_topic_heatmap([factories.make_student("s1")], [topic], [])
    assert _single_heatmap(fig).customdata[0][0][1] == "T9 · " + "x" * 39 + "…"


def test_student_topic_heatmap_ignores_unknown_topic(small_world):
    fig = heatmap.build_student_topic_heatmap(
        small_world["students"], small_world["topics"], [_assignment("s1", "tX", 1, 1)]
    )
    trace = _single_heatmap(fig)
    assert all(math.isnan(value) for row in trace.z for value in row)
    assert trace.zmax == 1


def test_student_topic_heatmap_empty_inputs(small_world):
    no_students = heatmap.build_student_topic_heatmap([], small_world["topics"], [])
    no_topics = heatmap.build_student_topic_heatmap(small_world["students"], [], [])
    for fig in (no_students, no_topics):
        assert _has_no_data_annotation(fig)


def test_coach_topic_heatmap_counts_and_hover(small_world):
    assignments = [
        _assignment("s1", "t1", 1, 0),
        _assignment("s2", "t1", 2, 1),
        _assignment("s3", "t3", None, 200),
    ]
    fig = heatmap.build_coach_topic_heatmap(
        small_world["topics"], small_world["coaches"], assignments
    )
    trace = _single_heatmap(fig)

    assert fig.layout.template == pio.templates[pio.templates.default]
    assert list(trace.x) == ["T1", "T2", "T3"]
    assert list(trace.y) == ["c1", "c2"]
    assert fig.layout.height == 500
    assert trace.z[0][0] == 2
    assert trace.z[1][2] == 1
    assert math.isnan(trace.z[0][1]) and math.isnan(trace.z[1][0]) and math.isnan(trace.z[1][1])
    assert trace.zmin == 0 and trace.zmax == 2
    assert trace.colorbar.title.text == "Students"
    scale_colors = [stop[1] for stop in trace.colorscale]
    assert "#4B5563" in scale_colors and ACCENT_COLOR in scale_colors

    assert trace.hovertemplate
    assert trace.customdata[0][0][0] == "Coach c1"
    assert trace.customdata[1][2][1].startswith("T3 · ")


def test_coach_topic_heatmap_ignores_unknown_topic_and_empty_inputs(small_world):
    sparse = heatmap.build_coach_topic_heatmap(
        small_world["topics"], small_world["coaches"], [_assignment("s1", "tX", 1, 1)]
    )
    trace = _single_heatmap(sparse)
    assert all(math.isnan(value) for row in trace.z for value in row)

    no_coaches = heatmap.build_coach_topic_heatmap(small_world["topics"], [], [])
    no_topics = heatmap.build_coach_topic_heatmap([], small_world["coaches"], [])
    for fig in (no_coaches, no_topics):
        assert _has_no_data_annotation(fig)


def test_department_topic_heatmap_counts_and_hover(small_world):
    assignments = [
        _assignment("s1", "t1", 1, 0),
        _assignment("s2", "t2", 2, 1),
        _assignment("s3", "t3", None, 200),
    ]
    fig = heatmap.build_department_topic_heatmap(
        small_world["topics"], small_world["departments"], assignments
    )
    trace = _single_heatmap(fig)

    assert fig.layout.template == pio.templates[pio.templates.default]
    assert list(trace.y) == ["d1", "d2"]
    assert trace.z[0][0] == 1 and trace.z[0][1] == 1 and trace.z[1][2] == 1
    assert math.isnan(trace.z[0][2]) and math.isnan(trace.z[1][0]) and math.isnan(trace.z[1][1])
    assert trace.zmin == 0 and trace.zmax == 1
    assert trace.colorbar.title.text == "Students"

    assert trace.hovertemplate
    assert trace.customdata[0][0][0] == "d1"
    assert "desired min 1" in trace.customdata[0][2][2]
    assert "desired min 0" in trace.customdata[1][2][2]


def test_department_topic_heatmap_empty_inputs(small_world):
    no_depts = heatmap.build_department_topic_heatmap(small_world["topics"], [], [])
    no_topics = heatmap.build_department_topic_heatmap([], small_world["departments"], [])
    for fig in (no_depts, no_topics):
        assert _has_no_data_annotation(fig)
