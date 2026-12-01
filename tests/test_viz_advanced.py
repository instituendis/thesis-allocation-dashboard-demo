from __future__ import annotations

import re

import pytest
from plotly import graph_objects as go

from thesis_allocation.engine.analysis import FairnessStats, SatisfactionStats
from thesis_allocation.engine.grid_search import GridCombo, GridRunResult, GridSearchReport
from thesis_allocation.viz import demand, dept_satisfaction, funnel, grid_charts, radar
from thesis_allocation.viz.palette import ACCENT_COLOR, GREY, RANK_COLORS, rgba


def _satisfaction(rank_counts: dict[str, int]) -> SatisfactionStats:
    return SatisfactionStats(
        n_assigned=sum(v for k, v in rank_counts.items() if k != "unranked"),
        n_unassigned=rank_counts.get("unranked", 0),
        forced=0,
        rank_counts=rank_counts,
        top1_pct=0.0,
        top2_pct=0.0,
        top3_pct=0.0,
        ranked_pct=0.0,
        unranked_pct=0.0,
        mean_rank=None,
        median_rank=None,
    )


def _fairness(**overrides: float) -> FairnessStats:
    fields: dict[str, float] = {
        "gini_cost": 0.2,
        "gini_topic_load": 0.1,
        "gini_coach_load": 0.1,
        "gini_dept_load": 0.1,
        "balance_topic": 0.8,
        "balance_coach": 0.9,
        "balance_dept": 0.7,
        "preference_fairness": 0.6,
        "overall_score": 0.7,
    }
    fields.update(overrides)
    return FairnessStats(**fields)


def _annotation_texts(fig: go.Figure) -> list[str]:
    return [a.text for a in fig.layout.annotations]


def _no_template(fig: go.Figure) -> None:
    import plotly.io as pio

    assert fig.layout.template == pio.templates[pio.templates.default]


def test_funnel_trace_and_order():
    fig = funnel.build_satisfaction_funnel(_satisfaction({"1": 10, "2": 8, "3": 5, "unranked": 2}))
    assert len(fig.data) == 1
    trace = fig.data[0]
    assert isinstance(trace, go.Funnel)
    assert list(trace.y) == ["1st choice", "2nd choice", "3rd choice", "Unranked"]
    assert list(trace.x) == [10, 8, 5, 2]
    assert trace.textposition == "inside"
    assert "value+percent initial" in trace.textinfo
    assert fig.layout.xaxis.title.text == "Number of students"
    assert fig.layout.height == 500
    assert fig.layout.title.text == "Satisfaction funnel"
    _no_template(fig)


def test_funnel_drops_zero_stages():
    fig = funnel.build_satisfaction_funnel(_satisfaction({"1": 5, "2": 0, "3": 3, "4": 0, "5": 1}))
    assert list(fig.data[0].x) == [5, 3, 1]


def test_funnel_empty_annotation():
    fig = funnel.build_satisfaction_funnel(
        _satisfaction({k: 0 for k in ("1", "2", "3", "4", "5", "unranked")})
    )
    assert len(fig.data) == 0
    assert "No assignments" in _annotation_texts(fig)


def test_funnel_uses_rank_colors():
    counts = {k: 1 for k in ("1", "2", "3", "4", "5", "unranked")}
    fig = funnel.build_satisfaction_funnel(_satisfaction(counts))
    colors = list(fig.data[0].marker.color)
    assert colors[0] == rgba(RANK_COLORS[1], 0.85)
    assert colors[-1] == rgba(GREY, 0.85)


def test_radar_traces_values_and_layout():
    fig = radar.build_fairness_radar(_fairness(gini_cost=0.25))
    assert len(fig.data) == 2
    assert all(isinstance(t, go.Scatterpolar) for t in fig.data)
    assert fig.data[0].r[0] == pytest.approx(75.0)
    assert fig.data[0].r[1] == pytest.approx(80.0)
    assert fig.data[0].fill == "toself"
    assert fig.data[1].opacity == 0.5
    assert fig.data[1].r == (75, 80, 80, 80, 70, 75)
    assert fig.layout.height == 600
    assert fig.layout.polar.radialaxis.range == (0, 100)
    assert fig.layout.polar.radialaxis.visible
    names = {t.name for t in fig.data}
    assert names == {"This run", "Benchmark"}
    _no_template(fig)


def test_radar_keeps_room_for_its_axis_names():
    fig = radar.build_fairness_radar(_fairness())
    assert fig.layout.margin.l == fig.layout.margin.r >= 80
    assert fig.layout.legend.orientation == "h"
    assert fig.layout.legend.xanchor == "center" and fig.layout.legend.x == 0.5
    assert fig.layout.polar.bgcolor == "rgba(0,0,0,0)"
    assert fig.layout.polar.radialaxis.angle == 90


def test_radar_clamps_to_100():
    fig = radar.build_fairness_radar(_fairness(balance_topic=1.2, gini_cost=-0.5))
    assert fig.data[0].r[0] == 100.0
    assert fig.data[0].r[1] == 100.0


def test_radar_clamps_negative_to_zero():
    fig = radar.build_fairness_radar(_fairness(preference_fairness=-0.1))
    assert fig.data[0].r[4] == 0.0


def test_gauge_value_steps_threshold():
    fig = radar.build_fairness_gauge(_fairness(overall_score=0.72))
    assert len(fig.data) == 1
    assert isinstance(fig.data[0], go.Indicator)
    assert fig.data[0].mode == "gauge"
    assert fig.data[0].value == pytest.approx(72.0)
    steps = fig.data[0].gauge.steps
    assert [s.range for s in steps] == [(0, 60), (60, 80), (80, 100)]
    assert fig.data[0].gauge.threshold.value == 75
    assert fig.data[0].title.text == "Overall fairness"
    assert fig.layout.height == 350
    assert fig.layout.margin.l == fig.layout.margin.r > 0


def test_gauge_score_is_a_centred_annotation():
    fig = radar.build_fairness_gauge(_fairness(overall_score=0.7234))
    assert "number" not in fig.data[0].mode
    (score,) = fig.layout.annotations
    assert score.text == "72.3"
    assert (score.xref, score.yref) == ("paper", "paper")
    assert (score.x, score.xanchor) == (0.5, "center")
    assert (score.y, score.yanchor) == (0.0, "bottom")
    assert not score.showarrow
    capped = radar.build_fairness_gauge(_fairness(overall_score=1.4))
    assert capped.layout.annotations[0].text == "100.0"


def test_demand_traces_colors_and_hover(factories):
    topics = [
        factories.make_topic("t1", survey_code="T1", title="Alpha", capacity=4),
        factories.make_topic("t2", survey_code="T2", title="Beta", capacity=2),
    ]
    topic_demand = {
        "t1": {"first_choice": 3, "top3_requests": 6, "requests": 8, "assigned": 4, "capacity": 4},
        "t2": {"first_choice": 1, "top3_requests": 2, "requests": 5, "assigned": 2, "capacity": 2},
    }
    fig = demand.build_demand_vs_capacity(topic_demand, topics)
    assert len(fig.data) == 3
    assert isinstance(fig.data[0], go.Bar) and isinstance(fig.data[1], go.Bar)
    assert isinstance(fig.data[2], go.Scatter)
    assert fig.data[0].name == "First-choice requests"
    assert fig.data[0].marker.color == RANK_COLORS[1]
    assert fig.data[1].marker.color == ACCENT_COLOR
    assert fig.data[2].marker.color == GREY
    assert fig.data[2].marker.size == 10
    assert list(fig.data[0].x) == [3, 1]
    assert list(fig.data[1].x) == [4, 2]
    assert list(fig.data[2].x) == [4, 2]
    for trace in fig.data:
        assert "hovertemplate" in trace
        assert trace.hovertemplate and "Alpha" in trace.customdata[0][0]
    assert fig.layout.xaxis.title.text == "Students"
    _no_template(fig)


def test_demand_zero_fills_missing_topics(factories):
    topics = [factories.make_topic("t9", survey_code="T9", capacity=7)]
    fig = demand.build_demand_vs_capacity({}, topics)
    assert list(fig.data[0].x) == [0]
    assert list(fig.data[1].x) == [0]
    assert list(fig.data[2].x) == [7]
    assert fig.data[0].customdata[0][3] == 0


def test_demand_natural_order_and_height(factories):
    topics = [factories.make_topic(f"t{i}", survey_code=f"T{i}") for i in (1, 10, 2)]
    fig = demand.build_demand_vs_capacity({}, topics)
    assert list(fig.data[0].y) == ["T1", "T2", "T10"]
    many = [factories.make_topic(f"t{i:03d}", survey_code=f"T{i:03d}") for i in range(50)]
    tall = demand.build_demand_vs_capacity({}, many)
    assert tall.layout.height == 50 * 18
    capped = demand.build_demand_vs_capacity(
        {}, [factories.make_topic(f"t{i:03d}", survey_code=f"T{i:03d}") for i in range(200)]
    )
    assert capped.layout.height == 1400


def test_dept_satisfaction_stacks_and_hover():
    per_dept = {"d2": {"1": 1, "unranked": 1}, "d1": {"1": 3, "2": 1}}
    fig = dept_satisfaction.build_department_satisfaction(per_dept)
    bars = [t for t in fig.data if isinstance(t, go.Bar)]
    assert len(bars) == 6
    assert list(bars[0].y) == ["d1", "d2"]
    assert bars[0].x[0] == pytest.approx(75.0)
    assert bars[0].x[1] == pytest.approx(50.0)
    assert [t.name for t in bars][0] == "1st choice"
    assert bars[-1].marker.color == GREY
    for trace in bars:
        assert trace.hovertemplate and "students" in trace.hovertemplate
    assert fig.layout.xaxis.title.text == "Share of assigned students"
    _no_template(fig)


def test_dept_satisfaction_missing_buckets_zero():
    fig = dept_satisfaction.build_department_satisfaction({"d1": {"1": 2}})
    bars = list(fig.data)
    assert len(bars) == 6
    assert bars[0].x[0] == pytest.approx(100.0)
    assert all(t.x[0] == 0.0 for t in bars[1:])


def test_dept_satisfaction_empty_annotation():
    fig = dept_satisfaction.build_department_satisfaction({})
    assert len(fig.data) == 0
    assert "No assignments" in _annotation_texts(fig)


def test_dept_satisfaction_height_formula():
    fig = dept_satisfaction.build_department_satisfaction(
        {f"d{i:02d}": {"1": 1} for i in range(10)}
    )
    assert fig.layout.height == 10 * 60
    capped = dept_satisfaction.build_department_satisfaction(
        {f"d{i:02d}": {"1": 1} for i in range(40)}
    )
    assert capped.layout.height == 900


def _combo(r1: int, unranked: int) -> GridCombo:
    return GridCombo(
        rank_costs=(r1, r1, r1, r1, r1 + 1),
        unranked_cost=unranked,
    )


def _result(
    r1: int, unranked: int, sat: float, fair: float, objective: float | None = None
) -> GridRunResult:
    return GridRunResult(
        combo=_combo(r1, unranked),
        status="optimal",
        objective=objective,
        n_assigned=6,
        satisfaction_score=sat,
        fairness_score=fair,
        rank_counts={"1": 4, "2": 1, "3": 1, "4": 0, "5": 0, "unranked": 0},
        solve_time_sec=0.01,
    )


def _report() -> GridSearchReport:
    results = [
        _result(1, 0, 0.90, 0.50),
        _result(2, 0, 0.80, 0.80),
        _result(3, 0, 0.70, 0.90),
        _result(4, 0, 0.60, 0.60),
        _result(5, 0, 0.0, 0.0, objective=None),
    ]
    results[4] = GridRunResult(
        combo=_combo(5, 0),
        status="error",
        objective=None,
        n_assigned=0,
        satisfaction_score=0.0,
        fairness_score=0.0,
        rank_counts={"1": 0, "2": 0, "3": 0, "4": 0, "5": 0, "unranked": 0},
        solve_time_sec=0.0,
        error="boom",
    )
    return GridSearchReport(
        results=results,
        pareto=[0, 1, 2],
        best_satisfaction=0,
        best_fairness=2,
        balanced=1,
    )


def test_pareto_scatter_traces_and_hover():
    fig = grid_charts.build_pareto_scatter(_report())
    assert len(fig.data) == 2
    assert all(isinstance(t, go.Scatter) for t in fig.data)
    assert list(fig.data[0].x) == [4, 4, 4, 4]
    assert list(fig.data[1].x) == [4, 4, 4]
    assert list(fig.data[0].y) == [0.50, 0.80, 0.90, 0.60]
    assert fig.data[1].marker.color == "#D73027"
    assert fig.data[1].marker.size == 12
    for trace in fig.data:
        assert trace.hovertemplate
        cd = trace.customdata[0]
        assert cd[0] == [1, 1, 1, 1, 2]
        assert cd[1] == 0
        assert cd[3] == 6
    assert fig.layout.xaxis.title.text.startswith("First choices")
    assert "Atkinson, ε = 5" in fig.layout.yaxis.title.text
    assert fig.data[0].customdata[0][4] == "—"
    assert fig.layout.height == 550
    _no_template(fig)


def test_pareto_scatter_empty_report():
    fig = grid_charts.build_pareto_scatter(
        GridSearchReport(
            results=[],
            pareto=[],
            best_satisfaction=None,
            best_fairness=None,
            balanced=None,
        )
    )
    assert len(fig.data) == 0
    assert _annotation_texts(fig)


def test_pareto_hovertemplate_fields_present():
    fig = grid_charts.build_pareto_scatter(_report())
    template = fig.data[0].hovertemplate
    assert "objective" in template
    assert "unranked" in template
    assert "rank costs" in template
    assert "assigned" in template
    assert re.search(r"customdata\[3\]", template)
