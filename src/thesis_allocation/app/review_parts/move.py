from __future__ import annotations

import dataclasses

import streamlit as st

from thesis_allocation.app import session as sess
from thesis_allocation.app.microadjust import preview_move
from thesis_allocation.app.review_parts.context import ReviewContext
from thesis_allocation.app.review_parts.widgets import coach_picker, lock_toggle
from thesis_allocation.engine.entities import Assignment
from thesis_allocation.engine.labels import capacity_display


def render_move(ctx: ReviewContext, detail_student_id: str) -> None:
    state = ctx.state
    students = ctx.students
    topics = ctx.topics
    coach_names = ctx.coach_names
    coach_capacities = ctx.coach_capacities
    sel_col, topic_col = st.columns(2)
    with sel_col:
        selected_student_id = detail_student_id
        st.caption(f"Moving **{ctx.student_label(selected_student_id)}** (pick the student above).")
    with topic_col:
        selected_topic_id = st.selectbox(
            "New topic",
            sorted(topics),
            format_func=lambda tid: (
                f"{topics[tid].survey_code} — {topics[tid].title} "
                f"({ctx.coaches_label(topics[tid].coach_ids)})"
            ),
            index=None,
            placeholder="Pick a topic…",
            key="ta_review_topic",
        )

    selected_student = students.get(selected_student_id)

    if selected_topic_id is not None and selected_student is not None:
        new_topic = topics[selected_topic_id]
        preview = preview_move(
            ctx.effective(),
            selected_student,
            new_topic,
            topics,
            coach_capacities,
            state.config.costs,
        )
        members = new_topic.coach_ids

        with st.container(border=True):
            move_pick = coach_picker(
                ctx,
                "Supervising coach",
                members,
                preview.auto_coach,
                f"ta_review_move_coach:{selected_student_id}:{selected_topic_id}",
            )
            if move_pick is not None and move_pick != preview.chosen_coach:
                preview = preview_move(
                    ctx.effective(),
                    selected_student,
                    new_topic,
                    topics,
                    coach_capacities,
                    state.config.costs,
                    coach_id=move_pick,
                )
            p1, p2, p3 = st.columns(3)
            p1.metric(
                "New rank", "unranked" if preview.new_rank is None else f"#{preview.new_rank}"
            )
            p2.metric("New cost", preview.new_cost)
            p3.metric(
                "Topic fill",
                f"{preview.fill_before} → {preview.fill_after}"
                f" (cap {capacity_display(new_topic.capacity)})",
            )
            st.caption(
                "Coach fill after: "
                + " · ".join(
                    f"{coach_names.get(cid, cid)} {preview.coach_after[cid]}/"
                    f"{capacity_display(coach_capacities.get(cid))}"
                    for cid in members
                )
                + (
                    f" — supervising: "
                    f"{coach_names.get(preview.chosen_coach, preview.chosen_coach)}."
                    if preview.chosen_coach is not None
                    else "."
                )
            )
            if preview.banned:
                st.warning(
                    "This student **banned** this topic — applying overrides the student's opt-out."
                )
            if preview.topic_overflow:
                st.warning(
                    f"Overflow: {preview.fill_after} students on a topic with "
                    f"capacity {new_topic.capacity}."
                )
            if preview.all_coaches_full:
                st.warning(
                    "Coach capacity exceeded by this edit: every supervising coach ("
                    + ctx.coaches_label(members)
                    + ") would be over capacity."
                )
            elif (
                preview.chosen_coach is not None
                and preview.chosen_coach != preview.auto_coach
                and preview.chosen_coach in preview.full_members
            ):
                st.warning(
                    f"Chosen coach {coach_names.get(preview.chosen_coach, preview.chosen_coach)} "
                    "would be over capacity after this edit."
                )
            lock_toggle(ctx, selected_student_id)

        if st.button("✅ Apply change", type="primary", key="ta_review_apply"):
            updated = [
                Assignment(**dataclasses.asdict(a))
                for a in ctx.effective()
                if a.student_id != selected_student_id
            ]
            updated.append(
                Assignment(
                    student_id=preview.student_id,
                    topic_id=preview.topic_id,
                    preference_rank=preview.new_rank,
                    effective_cost=preview.new_cost,
                    forced=selected_student.forced_topic == preview.topic_id,
                    coach_id=preview.chosen_coach,
                )
            )
            updated.sort(key=lambda a: a.student_id)
            sess.push_undo(state)
            state.manual_edits = updated
            sess.flash(
                f"Moved {selected_student.display_name} to "
                f"{new_topic.survey_code}. Metrics recomputed.",
                "success",
            )
            st.rerun()
        else:
            st.caption("Pick a student and a topic to preview the change.")
