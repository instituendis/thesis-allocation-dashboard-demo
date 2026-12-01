from __future__ import annotations

import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

from thesis_allocation.app import session as sess
from thesis_allocation.app.review_parts.context import ReviewContext
from thesis_allocation.app.roundtrip_outcome import evaluate_roundtrip
from thesis_allocation.io.allocation_ods import TOPICS_SHEET, read_allocation_ods
from thesis_allocation.io.ods import read_ods_rows


def _diff_student_name(ctx: ReviewContext, sid: str) -> str:
    student = ctx.students.get(sid)
    return student.display_name if student else sid


def render_ods_validation(ctx: ReviewContext) -> None:
    state = ctx.state
    td = ctx.td
    active = ctx.active
    coach_names = ctx.coach_names
    st.subheader("📥 Validate an edited ODS")

    ods_file = st.file_uploader(
        "Upload an edited allocation workbook "
        "(3-sheet ODS from the Export page, possibly hand-edited)",
        type=["ods"],
        key="ta_review_ods",
    )
    if ods_file is None:
        st.stop()

    with tempfile.TemporaryDirectory() as tmp_dir:
        path = Path(tmp_dir) / ods_file.name
        path.write_bytes(ods_file.getvalue())
        try:
            round_trip = read_allocation_ods(path, students=state.students or None)
        except Exception as exc:
            st.error(f"Could not read the workbook: {exc}")
            st.stop()
        try:
            topics_header = (read_ods_rows(path, TOPICS_SHEET) or [[]])[0]
        except Exception:  # noqa: BLE001 — a missing sheet is already a reader error
            topics_header = []

    outcome = evaluate_roundtrip(
        students=state.students,
        td=td,
        coach_names=coach_names,
        shown=ctx.effective(),
        active_costs=active.config.costs,
        costs=state.config.costs,
        round_trip=round_trip,
        topics_header=topics_header,
    )

    for error in round_trip.errors:
        st.error(f"ODS: {error}")
    if outcome.ods_warnings:
        with st.expander(f"⚠️ ODS warnings ({len(outcome.ods_warnings)})", expanded=False):
            for warning in outcome.ods_warnings:
                st.warning(warning)
    if outcome.capacities_note:
        st.info(outcome.capacities_note)

    for error in round_trip.adjustments.errors:
        st.error(f"ODS adjustments: {error}")

    if outcome.has_changes:
        st.subheader("🧾 What this workbook changes")
        if outcome.move_rows:
            st.dataframe(pd.DataFrame(list(outcome.move_rows)), width="stretch", hide_index=True)
            st.caption(
                "Ranks re-derived tier-aware under each side's own tier-rank mode. "
                "🟢 better rank, 🔴 worse, no marker when not comparable."
            )
        if outcome.edit_rows:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Student": _diff_student_name(ctx, row.student_id),
                            "Kind": row.kind,
                            "Value": row.value,
                        }
                        for row in outcome.edit_rows
                    ]
                ),
                width="stretch",
                hide_index=True,
            )
        summary_bits = [
            f"**{len(outcome.moves.moves)} moved**",
            f"{len(outcome.moves.newly_assigned)} new in workbook",
            f"{len(outcome.moves.dropped)} not in workbook",
        ]
        edit_bits = ", ".join(
            f"{count} {action}" for action, count in outcome.edit_counts.items() if count
        )
        if edit_bits:
            summary_bits.append(f"adjustment edits: {edit_bits}")
        st.caption(" · ".join(summary_bits) + ".")
    no_change = not outcome.has_changes and not outcome.trial_errors
    if no_change and not round_trip.adjustments.errors and not round_trip.errors:
        st.success("The workbook matches the current adjustments — nothing to apply.")
    elif outcome.has_changes or round_trip.adjustments.rows:
        n_students = outcome.adjusted_students
        n_sheet = outcome.sheet_changes
        if outcome.trial_errors:
            summary = ""
        elif any(outcome.edit_counts.values()):
            summary = (
                " Edits: "
                + ", ".join(
                    f"{count} {action}" for action, count in outcome.edit_counts.items() if count
                )
                + "."
            )
        else:
            summary = ""
        if n_sheet and n_students:
            lead = (
                f"The workbook moves {n_sheet} assignment(s) on the dashboard sheet and "
                f"carries tier / forced / banned entries for {n_students} student(s)."
            )
        elif n_sheet:
            lead = f"The workbook moves {n_sheet} assignment(s) on the dashboard sheet."
        else:
            lead = (
                f"The workbook carries tier / forced / banned entries for {n_students} student(s)."
            )
        st.info(
            lead
            + summary
            + (
                " Applying adopts the dashboard sheet as manual edits (undoable)."
                if n_sheet
                else ""
            )
            + (
                " Apply them to the live students, then re-run the allocation."
                if round_trip.adjustments.rows
                else ""
            )
        )
        if st.button(
            "Apply the workbook's changes" if n_sheet else "Apply student adjustments",
            key="ta_review_apply_adjustments",
        ):
            if not outcome.moves.is_empty:
                sess.push_undo(state)
                adopted = sorted(outcome.recovered, key=lambda a: a.student_id)
                state.manual_edits = adopted
                sess.flash(
                    f"Adopted the workbook's dashboard sheet as manual edits "
                    f"({n_sheet} assignment change(s)); metrics recomputed.",
                    "success",
                )
            if round_trip.adjustments.rows:
                applied = sess.apply_adjustments(state, round_trip.adjustments)
                for error in applied.errors:
                    sess.flash(f"Adjustment: {error}", "error")
                sess.flash(
                    f"Applied {len(round_trip.adjustments.rows)} adjustment row(s); "
                    "run the allocation again.",
                    "success",
                )
            st.rerun()

    if not round_trip.assignments:
        st.warning("No assignments recovered from the workbook.")
        st.stop()

    edited_metrics = outcome.edited_metrics
    assert edited_metrics is not None
    st.subheader("Metrics of the edited allocation")
    v1, v2, v3, v4, v5 = st.columns(5)
    v1.metric("Assigned", f"{edited_metrics.n_assigned}/{edited_metrics.n_students}")
    v2.metric("Unassigned", edited_metrics.n_unassigned)
    v3.metric(
        "Top-1", "—" if edited_metrics.top1_pct is None else f"{edited_metrics.top1_pct:.0f}%"
    )
    v4.metric(
        "Mean rank", "—" if edited_metrics.mean_rank is None else f"{edited_metrics.mean_rank:.2f}"
    )
    v5.metric("Cost Gini", f"{edited_metrics.gini_effective_cost:.3f}")
    if outcome.inferred_coach_notes:
        with st.expander(
            f"ℹ️ Inferred coaches ({len(outcome.inferred_coach_notes)})", expanded=False
        ):
            st.caption(
                "These co-supervised assignments carry no coach in the workbook; each counts "
                "for the first supervising coach with room."
            )
            for note in outcome.inferred_coach_notes:
                st.caption(note)

    st.subheader("Verdict")
    if outcome.blockers:
        for blocker in outcome.blockers:
            st.error(blocker)
        st.error("❌ The workbook could not be validated — fix the problems above.")
    elif outcome.warnings:
        for problem in outcome.warnings:
            st.warning(problem)
        st.warning("⚠️ Usable, but review the warnings above before exporting.")
    else:
        st.success(
            "✅ Valid: every student assigned, all topic, coach and department capacities "
            "respected."
        )
