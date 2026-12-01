from __future__ import annotations

import pandas as pd
import streamlit as st

from thesis_allocation.app.review_parts.context import ReviewContext
from thesis_allocation.engine.explain import StudentExplanation
from thesis_allocation.engine.labels import RANK_LABELS, capacity_display
from thesis_allocation.engine.prefs import ranked_topics
from thesis_allocation.vocabulary import natural_sort_key


def render_assignment_table(ctx: ReviewContext) -> None:
    state = ctx.state
    active = ctx.active
    students = ctx.students
    topics = ctx.topics
    edited_mode = ctx.edited_mode
    st.subheader("Assignments")
    search = (
        st.text_input("Filter (student, topic, coach or department)", key="ta_review_filter")
        .strip()
        .lower()
    )

    rows = []
    active_topic_of = {a.student_id: a.topic_id for a in active.assignments}
    for a in ctx.effective():
        topic = topics.get(a.topic_id)
        student = students.get(a.student_id)
        if topic is None or student is None:
            continue
        flags = []
        if a.forced:
            flags.append("forced")
        if a.via_topic_overflow or a.via_coach_overflow:
            flags.append("overflow")
        if edited_mode and active_topic_of.get(a.student_id) != a.topic_id:
            flags.append("edited")
        if a.student_id in state.locked_assignments:
            flags.append("locked")
        rows.append(
            {
                "Student": student.display_name,
                "Topic": f"{topic.survey_code} — {topic.title}",
                "Coach": ctx.coach_cell(a, topic),
                "Department": topic.department_id,
                "Rank": "—" if a.preference_rank is None else str(a.preference_rank),
                "Cost": a.effective_cost,
                "Flags": ", ".join(flags),
            }
        )
    if search:
        rows = [r for r in rows if any(search in str(v).lower() for v in r.values())]
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    if not rows:
        st.caption("No assignments match.")


def render_student_detail(ctx: ReviewContext, explanations: dict[str, StudentExplanation]) -> str:
    active = ctx.active
    students = ctx.students
    topics = ctx.topics
    coach_names = ctx.coach_names
    effective_supervision = ctx.effective_supervision
    unassigned_ids = ctx.unassigned_ids
    st.subheader("🧑‍🎓 Student detail")

    assignment_by_student = {a.student_id: a for a in ctx.effective()}
    options = sorted(
        [*assignment_by_student, *unassigned_ids],
        key=lambda sid: natural_sort_key(ctx.student_label(sid)),
    )
    topic_fills: dict[str, int] = {}
    for _a in ctx.effective():
        topic_fills[_a.topic_id] = topic_fills.get(_a.topic_id, 0) + 1
    coach_fills_now = ctx.coach_fills(ctx.effective())

    detail_student_id = st.selectbox(
        "Student", options, format_func=ctx.student_label, key="ta_review_student"
    )
    detail_student = students.get(detail_student_id)
    detail_explanation = explanations.get(detail_student_id)
    if detail_student is not None and detail_explanation is not None:
        st.markdown(f"**{detail_explanation.summary}**")
        blocked_by_topic = {b.topic_id: b for b in detail_explanation.blocked}
        pref_rows = []
        for position, tid in ranked_topics(detail_student, mode=active.config.costs.tier_rank_mode):
            topic = topics.get(tid)
            fill = topic_fills.get(tid, 0)
            if detail_explanation.topic_id == tid:
                status = "✅ assigned"
            elif tid in blocked_by_topic:
                status = blocked_by_topic[tid].detail
            elif topic is None:
                status = "not an offered topic"
            else:
                status = "ranked below the assigned topic"
            coach_cell, room_cell = "—", "—"
            if topic is not None:
                coach_cell = ctx.coaches_label(topic.coach_ids)
                room_cell = ctx.rooms_note(topic.coach_ids, coach_fills_now)
                assigned_a = assignment_by_student.get(detail_student_id)
                resolved_coach = (
                    effective_supervision.coach_of(assigned_a, topic)
                    if assigned_a is not None and assigned_a.topic_id == tid
                    else None
                )
                if resolved_coach is not None:
                    coach_cell = coach_names.get(resolved_coach, resolved_coach)
                    room_cell = ctx.coach_room(resolved_coach, coach_fills_now)
            pref_rows.append(
                {
                    "Rank": RANK_LABELS.get(position, str(position)),
                    "Topic": f"{topic.survey_code} — {topic.title}" if topic else tid,
                    "Coach": coach_cell,
                    "Seats": f"{fill}/{capacity_display(topic.capacity)}" if topic else "—",
                    "Coach room": room_cell,
                    "Status": status,
                }
            )
        if pref_rows:
            st.dataframe(pd.DataFrame(pref_rows), width="stretch", hide_index=True)
        else:
            st.caption("This student ranked no topics.")
        if detail_student.banned_topics:
            st.caption(
                "Banned: "
                + ", ".join(
                    topics[t].survey_code if t in topics else t
                    for t in detail_student.banned_topics
                )
            )
        if detail_student.comment:
            st.caption(f"Survey comment: {detail_student.comment}")
    return detail_student_id
