from __future__ import annotations

import streamlit as st

from thesis_allocation.app import session as sess
from thesis_allocation.app.review_parts.context import ReviewContext


def render_locks(ctx: ReviewContext) -> None:
    state = ctx.state
    students = ctx.students
    effective_topic_of = ctx.effective_topic_of
    locks = list(state.locked_assignments.items())
    with st.expander(f"🔒 Locked placements ({len(locks)})", expanded=bool(locks)):
        st.caption(
            "A lock pins one student's placement: every future run keeps them on the "
            "locked topic (applied as a forced assignment at solve time). Lock one from "
            "a preview card below — locking records their current effective topic. "
            "Locks survive re-runs and re-ingests; a lock whose topic no longer exists "
            "is dropped."
        )
        if not locks:
            st.caption("Nothing locked yet.")
        for locked_sid, locked_tid in locks:
            student = students.get(locked_sid)
            name = student.display_name if student else locked_sid
            stale = effective_topic_of.get(locked_sid) not in (None, locked_tid)
            lock_col, unlock_col = st.columns([4, 1])
            lock_col.markdown(
                f"**{name}** → {ctx.topic_label(locked_tid)}"
                + (" · *their current placement differs*" if stale else "")
            )
            if unlock_col.button("🔓 Unlock", key=f"ta_review_unlock:{locked_sid}"):
                sess.unlock_assignment(state, locked_sid)
                sess.flash(f"Unlocked {name}: future runs may move them again.", "success")
                st.rerun()
