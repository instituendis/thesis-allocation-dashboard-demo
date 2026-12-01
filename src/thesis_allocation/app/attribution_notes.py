from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Literal

from thesis_allocation.engine.attribution import NOT_SUPERVISING, AttributionWarning

Tone = Literal["app", "workbook"]


def attribution_note(
    warning: AttributionWarning,
    *,
    coach_names: Mapping[str, str],
    student_names: Mapping[str, str],
    topic_labels: Mapping[str, str],
    tone: Tone = "app",
) -> str:
    student = student_names.get(warning.student_id, warning.student_id)
    topic = topic_labels.get(warning.topic_id, warning.topic_id)
    resolved = warning.resolved_coach_id
    counted = (
        f"counted for {coach_names.get(resolved, resolved)}"
        if resolved is not None
        else "counted for no coach"
    )
    if warning.kind == NOT_SUPERVISING:
        recorded = warning.recorded_coach_id or ""
        if tone == "workbook":
            return (
                f"{student}: the workbook records coach {coach_names.get(recorded, recorded)} "
                f"on {topic}, who does not supervise it — treated as a blank coach, {counted}."
            )
        return (
            f"{student} on {topic}: recorded coach {coach_names.get(recorded, recorded)} "
            f"does not supervise this topic — {counted}."
        )
    if tone == "workbook":
        return (
            f"{student} on {topic}: no coach recorded — {counted} "
            "(first supervising coach with room)."
        )
    return (
        f"{student} on co-supervised {topic}: no coach recorded — {counted} "
        "(first supervising coach with room)."
    )


def render_attribution_warnings(
    warnings: Sequence[AttributionWarning],
    *,
    coach_names: Mapping[str, str],
    student_names: Mapping[str, str],
    topic_labels: Mapping[str, str],
) -> None:
    if not warnings:
        return
    import streamlit as st

    with st.expander(f"⚠️ Coach attribution warnings ({len(warnings)})", expanded=False):
        st.caption(
            "Each student counts for exactly one supervising coach. These assignments "
            "had no usable recorded coach, so one was resolved for them."
        )
        for warning in warnings:
            note = attribution_note(
                warning,
                coach_names=coach_names,
                student_names=student_names,
                topic_labels=topic_labels,
            )
            if warning.kind == NOT_SUPERVISING:
                st.warning(note)
            else:
                st.caption(note)
