from __future__ import annotations

import streamlit as st

from thesis_allocation.app import session as sess
from thesis_allocation.app.review_parts.context import ReviewContext


def coach_picker(
    ctx: ReviewContext, label: str, members: tuple[str, ...], auto: str | None, key: str
) -> str | None:
    coach_names = ctx.coach_names
    if len(members) < 2:
        return None
    return st.selectbox(
        label,
        members,
        index=members.index(auto) if auto in members else 0,
        format_func=lambda cid: coach_names.get(cid, cid),
        key=key,
        help="Co-supervised topic: the student counts for exactly one supervising coach. "
        "Defaults to the first coach with room.",
    )


def lock_toggle(ctx: ReviewContext, student_id: str) -> None:
    state = ctx.state
    students = ctx.students
    effective_topic_of = ctx.effective_topic_of
    topic_id = effective_topic_of.get(student_id)
    if topic_id is None:
        return
    student = students.get(student_id)
    name = student.display_name if student else student_id
    is_locked = state.locked_assignments.get(student_id) == topic_id
    if st.button(
        "🔓 Unlock this placement" if is_locked else "🔒 Lock this placement",
        key=f"ta_review_lock:{student_id}",
        help="A locked placement is applied as a forced assignment in every future run.",
    ):
        if is_locked:
            sess.unlock_assignment(state, student_id)
            sess.flash(f"Unlocked {name}: future runs may move them again.", "success")
        else:
            sess.lock_assignment(state, student_id, topic_id)
            sess.flash(
                f"Locked {name} to {ctx.topic_code(topic_id)}: every future run keeps "
                "them there (applied as a forced assignment at solve time).",
                "success",
            )
        st.rerun()
