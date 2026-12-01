from __future__ import annotations

from thesis_allocation.viz.conventions import (
    HORIZONTAL_LEGEND,
    MARGIN,
    NO_DATA_NOTE,
    empty_figure,
    scaled_height,
)
from thesis_allocation.viz.palette import GREY


def test_empty_figure_carries_the_grey_centred_note_and_title() -> None:
    fig = empty_figure("Coach utilization", margin=MARGIN)
    assert [a.text for a in fig.layout.annotations] == [NO_DATA_NOTE]
    note = fig.layout.annotations[0]
    assert (note.x, note.y, note.xref, note.yref) == (0.5, 0.5, "paper", "paper")
    assert note.font.color == GREY
    assert fig.layout.title.text == "Coach utilization"
    assert fig.layout.margin.l == MARGIN["l"]


def test_empty_figure_with_custom_note_and_height_and_no_title() -> None:
    fig = empty_figure(text="No grid results", height=550)
    assert fig.layout.annotations[0].text == "No grid results"
    assert fig.layout.height == 550
    assert fig.layout.title.text is None


def test_scaled_height_grows_then_clamps() -> None:
    assert scaled_height(60, 2, minimum=350, cap=700) == 350
    assert scaled_height(60, 8, minimum=350, cap=700) == 480
    assert scaled_height(60, 50, minimum=350, cap=700) == 700


def test_horizontal_legend_is_one_row_above_the_plot() -> None:
    assert HORIZONTAL_LEGEND == dict(orientation="h", yanchor="bottom", y=1.0, x=0.0)
