from __future__ import annotations

import streamlit as st

from thesis_allocation.app import session as sess
from thesis_allocation.app.review_parts.context import ReviewContext
from thesis_allocation.app.review_parts.move import render_move
from thesis_allocation.app.review_parts.swap import render_swap


def render_manual_adjustment(ctx: ReviewContext, detail_student_id: str) -> None:
    state = ctx.state
    edited_mode = ctx.edited_mode
    st.subheader("✏️ Manual adjustment")

    adjust_mode = st.radio(
        "Adjustment mode",
        ("Move", "Swap"),
        horizontal=True,
        key="ta_review_adjust_mode",
        help="Move: send one student to another topic. Swap: trade two assigned students' topics.",
    )

    if adjust_mode == "Swap":
        render_swap(ctx, detail_student_id)
    else:
        render_move(ctx, detail_student_id)

    col_apply, col_revert = st.columns(2)
    with col_apply:
        if state.manual_edits is not None:
            st.caption(
                f"{len(state.manual_edits)} assignment(s) in the edited set "
                "(derived from the active run)."
            )
    with col_revert:
        if st.button("↩️ Revert all manual edits", disabled=not edited_mode, key="ta_review_revert"):
            state.manual_edits = None
            sess.clear_undo()
            sess.flash(
                "Manual edits reverted; the active run's assignments are shown again.", "success"
            )
            st.rerun()
