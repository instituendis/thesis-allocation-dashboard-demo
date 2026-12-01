from __future__ import annotations

import plotly.io as pio

from thesis_allocation.engine.analysis import AnalysisMetrics, UtilizationEntry
from thesis_allocation.engine.bounds import RankCeiling
from thesis_allocation.viz import utilization as viz_utilization
from thesis_allocation.viz.ceiling import build_ceiling_chart
from thesis_allocation.viz.dept_satisfaction import (
    build_coach_satisfaction,
    build_department_satisfaction,
    build_rank_shares,
)


def _ranks(**counts: int) -> dict[str, int]:
    base = {"1": 0, "2": 0, "3": 0, "4": 0, "5": 0, "unranked": 0}
    base.update(counts)
    return base


def _entry(assigned: int, capacity: int | None, target: int | None = None) -> UtilizationEntry:
    known = capacity is not None and capacity > 0
    return UtilizationEntry(
        assigned=assigned,
        capacity=capacity,
        utilization_pct=100.0 * assigned / capacity if known else None,
        overflow=max(0, assigned - capacity) if known else 0,
        shortfall=0,
        target=target,
    )


def _metrics(**per_entity) -> AnalysisMetrics:
    return AnalysisMetrics(
        satisfaction=None,  # type: ignore[arg-type]
        cost=None,  # type: ignore[arg-type]
        fairness=None,  # type: ignore[arg-type]
        per_topic={},
        per_coach=per_entity.get("per_coach", {}),
        per_department=per_entity.get("per_department", {}),
        per_department_ranks={},
        topic_demand={},
    )


def test_coach_satisfaction_uses_names_and_shares() -> None:
    fig = build_coach_satisfaction(
        {"c2": _ranks(**{"1": 1, "3": 1}), "c1": _ranks(**{"2": 2})},
        {"c1": "Dr Alpha", "c2": "Dr Beta"},
    )
    assert fig.layout.title.text == "Coach satisfaction"
    assert len(fig.data) == 6
    assert list(fig.data[0].y) == ["Dr Alpha", "Dr Beta"]
    second = next(trace for trace in fig.data if trace.name == "2nd choice")
    assert list(second.x) == [100.0, 0.0]
    first = next(trace for trace in fig.data if trace.name == "1st choice")
    assert list(first.x) == [0.0, 50.0]
    assert fig.layout.template == pio.templates[pio.templates.default]


def test_department_satisfaction_delegates_to_shared_builder() -> None:
    data = {"d1": _ranks(**{"1": 3})}
    assert build_department_satisfaction(data).layout.title.text == "Department satisfaction"
    assert build_rank_shares(data, title="X").layout.title.text == "X"


def test_rank_shares_empty_renders_note() -> None:
    fig = build_coach_satisfaction({})
    assert fig.data == ()
    assert fig.layout.annotations[0].text == "No assignments"


def test_ceiling_chart_pairs_and_cohort_line() -> None:
    ceilings = [
        RankCeiling(max_rank=1, achievable=60, achieved=55),
        RankCeiling(max_rank=2, achievable=74, achieved=74),
    ]
    fig = build_ceiling_chart(ceilings, n_students=74)
    assert [trace.name for trace in fig.data] == ["Achievable (capacity bound)", "Achieved"]
    assert list(fig.data[0].y) == [60, 74]
    assert list(fig.data[1].y) == [55, 74]
    assert list(fig.data[1].customdata) == [5, 0]
    assert list(fig.data[0].x) == ["Top-1", "Top-2"]
    assert fig.layout.shapes and fig.layout.shapes[0].y0 == 74
    assert fig.layout.barmode == "group"


def test_ceiling_chart_empty_renders_note() -> None:
    fig = build_ceiling_chart([])
    assert fig.data == ()
    assert fig.layout.annotations[0].text == "No data to display"


def test_coach_utilization_marks_set_targets_only() -> None:
    fig = viz_utilization.build_coach_utilization(
        _metrics(
            per_coach={
                "c1": _entry(5, 10, target=4),
                "c2": _entry(2, 10),
            }
        )
    )
    target = next(t for t in fig.data if t.name == "Target")
    assert dict(zip(target.y, target.x, strict=True)) == {"Coach c1": 4}
    assert target.marker.symbol == "diamond"

    plain = viz_utilization.build_coach_utilization(
        _metrics(
            per_coach={
                "c1": _entry(5, 10),
                "u": _entry(7, None),
            }
        )
    )
    assert all(t.name != "Target" for t in plain.data)


def test_department_utilization_marks_set_targets_only() -> None:
    fig = viz_utilization.build_department_utilization(
        _metrics(
            per_department={
                "d1": _entry(4, 8, target=5),
                "d2": _entry(9, 6),
            }
        )
    )
    target = next(t for t in fig.data if t.name == "Target")
    assert dict(zip(target.y, target.x, strict=True)) == {"d1": 5}
    assert [t.name for t in fig.data][:3] == ["Assigned", "Desired minimum", "Desired maximum"]

    plain = viz_utilization.build_department_utilization(
        _metrics(
            per_department={
                "d1": _entry(4, 8),
            }
        )
    )
    assert all(t.name != "Target" for t in plain.data)
