from __future__ import annotations

from plotly import graph_objects as go

from thesis_allocation.engine.labels import RANK_BUCKET_LABELS
from thesis_allocation.engine.prefs import RANK_BUCKETS
from thesis_allocation.viz.conventions import empty_figure, scaled_height
from thesis_allocation.viz.palette import RANK_BUCKET_COLORS
from thesis_allocation.vocabulary import natural_sort_key

_HEIGHT_CAP = 900
_MIN_HEIGHT = 400
_PER_DEPT = 60


def build_rank_shares(
    per_entity_ranks: dict[str, dict[str, int]],
    *,
    title: str,
    labels: dict[str, str] | None = None,
) -> go.Figure:
    labels = labels or {}
    ids = sorted(per_entity_ranks, key=natural_sort_key)
    if not ids:
        return empty_figure(title, text="No assignments")

    y = [labels.get(eid, eid) for eid in ids]
    totals = {
        eid: sum(int(per_entity_ranks[eid].get(bucket, 0)) for bucket in RANK_BUCKETS)
        for eid in ids
    }

    fig = go.Figure()
    for bucket in RANK_BUCKETS:
        counts = [int(per_entity_ranks[eid].get(bucket, 0)) for eid in ids]
        shares = [
            (count / totals[eid] * 100.0) if totals[eid] else 0.0
            for eid, count in zip(ids, counts, strict=True)
        ]
        fig.add_trace(
            go.Bar(
                y=y,
                x=shares,
                name=RANK_BUCKET_LABELS[bucket],
                orientation="h",
                marker=dict(color=RANK_BUCKET_COLORS[bucket]),
                customdata=list(zip(counts, shares, strict=True)),
                hovertemplate=(
                    "%{y}<br>"
                    f"{RANK_BUCKET_LABELS[bucket]}: "
                    "%{customdata[0]} students (%{customdata[1]:.1f}%)"
                    "<extra></extra>"
                ),
            )
        )
    fig.update_layout(
        title=dict(text=title, x=0.01),
        barmode="stack",
        bargap=0.35,
        height=scaled_height(_PER_DEPT, len(ids), minimum=_MIN_HEIGHT, cap=_HEIGHT_CAP),
        xaxis=dict(title="Share of assigned students", range=(0, 100)),
        yaxis=dict(autorange="reversed"),
    )
    return fig


def build_department_satisfaction(
    per_department_ranks: dict[str, dict[str, int]],
) -> go.Figure:
    return build_rank_shares(per_department_ranks, title="Department satisfaction")


def build_coach_satisfaction(
    per_coach_ranks: dict[str, dict[str, int]],
    coach_names: dict[str, str] | None = None,
) -> go.Figure:
    return build_rank_shares(per_coach_ranks, title="Coach satisfaction", labels=coach_names)
