from __future__ import annotations

import plotly.io as pio
from plotly import graph_objects as go

from thesis_allocation.engine.analysis import AnalysisMetrics, UtilizationEntry
from thesis_allocation.viz import utilization as util
from thesis_allocation.viz.palette import ACCENT_COLOR, rgba


def _metrics(
    per_coach: dict[str, UtilizationEntry] | None = None,
    per_department: dict[str, UtilizationEntry] | None = None,
) -> AnalysisMetrics:
    return AnalysisMetrics(
        fairness=None,  # type: ignore[arg-type]
        satisfaction=None,  # type: ignore[arg-type]
        cost=None,  # type: ignore[arg-type]
        per_topic={},  # type: ignore[arg-type]
        per_coach=per_coach or {},
        per_department=per_department or {},
        per_department_ranks={},
        topic_demand={},
    )


def _entry(assigned: int, capacity: int | None, shortfall: int = 0) -> UtilizationEntry:
    known = capacity is not None and capacity > 0
    return UtilizationEntry(
        assigned=assigned,
        capacity=capacity,
        utilization_pct=100.0 * assigned / capacity if known else None,
        overflow=max(0, assigned - capacity) if known else 0,
        shortfall=shortfall,
    )


def _no_template(fig: go.Figure) -> None:
    assert fig.layout.template == pio.templates[pio.templates.default]


def _annotation_texts(fig: go.Figure) -> list[str]:
    return [a.text for a in fig.layout.annotations]


def test_coach_stacking_and_overflow():
    m = _metrics(
        per_coach={
            "a": _entry(assigned=12, capacity=10),
            "b": _entry(assigned=5, capacity=10),
        }
    )
    fig = util.build_coach_utilization(m)
    assigned, free, over = fig.data[0], fig.data[1], fig.data[2]
    assert list(assigned.x) == [10, 5]
    assert list(free.x) == [0, 5]
    assert list(over.x) == [2, 0]
    assert assigned.marker.color == ACCENT_COLOR
    assert over.marker.color == "#B3261E"
    _no_template(fig)


def test_coach_unconstrained_single_translucent_bar():
    m = _metrics(per_coach={"u": _entry(assigned=7, capacity=None)})
    fig = util.build_coach_utilization(m)
    assert len(fig.data) == 4
    assigned, free, over, unconst = fig.data
    assert list(assigned.x) == []
    assert list(free.x) == []
    assert list(over.x) == []
    assert list(unconst.x) == [7]
    assert unconst.marker.color == rgba(ACCENT_COLOR, 0.45)
    assert unconst.marker.color != ACCENT_COLOR


def test_coach_ordering():
    m = _metrics(
        per_coach={
            "low": _entry(assigned=2, capacity=10),
            "high": _entry(assigned=9, capacity=10),
            "zz-free": _entry(assigned=15, capacity=None),
            "aa-free": _entry(assigned=3, capacity=None),
        }
    )
    fig = util.build_coach_utilization(m)
    ys = [y.replace("Coach ", "") for y in fig.data[0].y]
    assert ys == ["high", "low", "zz-free", "aa-free"]
    assert fig.layout.height == min(1000, max(400, 28 * 4))


def test_coach_hover_text():
    m = _metrics(
        per_coach={
            "a": _entry(assigned=12, capacity=10),
            "u": _entry(assigned=7, capacity=None),
        }
    )
    fig = util.build_coach_utilization(m)
    template = fig.data[0].hovertemplate
    assert "Capacity: %{customdata[2]}" in template
    assert "Utilization: %{customdata[3]}" in template
    assert "Overflow: %{customdata[4]}" in template
    assert fig.data[0].customdata[0] == ["a", 12, "10", "120.0", 2]
    assert fig.data[0].customdata[1] == ["u", 7, "∞", "—", 0]


def test_coach_empty_input():
    fig = util.build_coach_utilization(_metrics())
    assert _annotation_texts(fig) == ["No data to display"]
    assert fig.layout.title.text == "Coach utilization"
    _no_template(fig)


def test_department_bars_and_markers():
    m = _metrics(
        per_department={
            "d1": _entry(assigned=4, capacity=8, shortfall=2),
            "d2": _entry(assigned=9, capacity=6),
            "d3": _entry(assigned=2, capacity=None, shortfall=0),
        }
    )
    fig = util.build_department_utilization(m)
    assert isinstance(fig.data[0], go.Bar)
    bar = fig.data[0]
    assert sorted(bar.y) == ["d1", "d2", "d3"]
    vals = dict(zip(bar.y, bar.x, strict=True))
    assert vals == {"d1": 4, "d2": 9, "d3": 2}
    assert bar.marker.color == ACCENT_COLOR

    min_trace, max_trace = fig.data[1], fig.data[2]
    assert dict(zip(min_trace.y, min_trace.x, strict=True)) == {"d1": 6}
    assert dict(zip(max_trace.y, max_trace.x, strict=True)) == {"d1": 8, "d2": 6}
    assert min_trace.marker.symbol == "diamond"
    assert max_trace.marker.symbol == "diamond"
    _no_template(fig)


def test_department_ordering():
    m = _metrics(
        per_department={
            "half": _entry(assigned=4, capacity=8),
            "full": _entry(assigned=8, capacity=8),
            "nofree": _entry(assigned=5, capacity=None),
        }
    )
    fig = util.build_department_utilization(m)
    assert list(fig.data[0].y) == ["full", "half", "nofree"]
    assert fig.layout.height == min(700, max(350, 60 * 3))


def test_department_hover_shortfall_note():
    m = _metrics(
        per_department={
            "d1": _entry(assigned=4, capacity=8, shortfall=2),
            "d3": _entry(assigned=2, capacity=None, shortfall=0),
        }
    )
    fig = util.build_department_utilization(m)
    rows = {row[0]: row for row in fig.data[0].customdata}
    assert rows["d1"][5] == "2 below minimum"
    assert rows["d1"][3] == 8
    assert rows["d3"][3] == "—"
    assert rows["d3"][5] == "—"


def test_department_empty_input():
    fig = util.build_department_utilization(_metrics())
    assert _annotation_texts(fig) == ["No data to display"]
    assert fig.layout.title.text == "Department load vs targets"
    _no_template(fig)
