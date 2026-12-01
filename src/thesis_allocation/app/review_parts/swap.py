from __future__ import annotations

import dataclasses

import streamlit as st

from thesis_allocation.app import session as sess
from thesis_allocation.app.microadjust import preview_swap
from thesis_allocation.app.review_parts.context import ReviewContext
from thesis_allocation.app.review_parts.widgets import coach_picker, lock_toggle
from thesis_allocation.engine.entities import Assignment
from thesis_allocation.engine.labels import capacity_display
from thesis_allocation.vocabulary import natural_sort_key


def _rank_label(rank: int | None) -> str:
    return "unranked" if rank is None else f"#{rank}"


def render_swap(ctx: ReviewContext, detail_student_id: str) -> None:
    state = ctx.state
    students = ctx.students
    topics = ctx.topics
    coach_names = ctx.coach_names
    coach_capacities = ctx.coach_capacities
    assignment_by_student = {a.student_id: a for a in ctx.effective()}
    assigned_ids = sorted(
        assignment_by_student, key=lambda sid: natural_sort_key(ctx.student_label(sid))
    )

    if not assigned_ids:
        st.caption("A swap trades two assigned students' topics — none in the current allocation.")
    else:
        default_a = (
            detail_student_id if detail_student_id in assignment_by_student else assigned_ids[0]
        )
        swap_a_col, swap_b_col = st.columns(2)
        with swap_a_col:
            swap_a_id = st.selectbox(
                "Student A (gives their topic)",
                assigned_ids,
                index=assigned_ids.index(default_a),
                format_func=ctx.student_label,
                key="ta_review_swap_a",
            )
        with swap_b_col:
            swap_b_id = st.selectbox(
                "Student B (takes A's topic)",
                assigned_ids,
                index=None,
                placeholder="Pick student B…",
                format_func=ctx.student_label,
                key="ta_review_swap_b",
            )

        swap_a = students.get(swap_a_id)
        swap_b = students.get(swap_b_id)
        if swap_a_id == swap_b_id:
            st.caption("Pick two different students — a swap trades two assignments.")
        elif swap_a is None or swap_b is None:
            st.caption("Pick a second student to preview the swap.")
        else:
            swap = preview_swap(
                ctx.effective(),
                swap_a,
                swap_b,
                topics,
                coach_capacities,
                state.config.costs,
            )
            if swap is None:
                st.caption(
                    "Both students must hold assignments to swap — an unassigned "
                    "student uses the Move mode."
                )
            else:
                with st.container(border=True):
                    st.caption(
                        f"Trade: {ctx.student_label(swap.student_a_id)} ↔ "
                        f"{ctx.student_label(swap.student_b_id)} — "
                        "each takes over the other's topic."
                    )
                    card_a, card_b = st.columns(2)
                    swap_picks: dict[str, str | None] = {}
                    for side, card, sid, tid, r_before, c_before, rank, cost, chosen, auto in (
                        (
                            "a",
                            card_a,
                            swap.student_a_id,
                            swap.topic_a_id,
                            swap.a_rank_before,
                            swap.a_cost_before,
                            swap.a_rank,
                            swap.a_cost,
                            swap.chosen_coach_a,
                            swap.auto_coach_a,
                        ),
                        (
                            "b",
                            card_b,
                            swap.student_b_id,
                            swap.topic_b_id,
                            swap.b_rank_before,
                            swap.b_cost_before,
                            swap.b_rank,
                            swap.b_cost,
                            swap.chosen_coach_b,
                            swap.auto_coach_b,
                        ),
                    ):
                        with card:
                            st.markdown(f"**{ctx.student_label(sid)}** → {ctx.topic_label(tid)}")
                            st.metric("Rank", f"{_rank_label(r_before)} → {_rank_label(rank)}")
                            st.metric("Cost", f"{c_before} → {cost}")
                            target = topics.get(tid)
                            pick = coach_picker(
                                ctx,
                                "Supervising coach",
                                target.coach_ids if target else (),
                                auto,
                                f"ta_review_swap_coach_{side}:{sid}:{tid}",
                            )
                            swap_picks[side] = pick
                            if pick is None:
                                st.caption(
                                    "Supervising: "
                                    + (
                                        coach_names.get(chosen, chosen)
                                        if chosen is not None
                                        else "—"
                                    )
                                )
                            lock_toggle(ctx, sid)
                    if (
                        swap_picks["a"] or swap.chosen_coach_a,
                        swap_picks["b"] or swap.chosen_coach_b,
                    ) != (swap.chosen_coach_a, swap.chosen_coach_b):
                        swap = preview_swap(
                            ctx.effective(),
                            swap_a,
                            swap_b,
                            topics,
                            coach_capacities,
                            state.config.costs,
                            coach_id_a=swap_picks["a"],
                            coach_id_b=swap_picks["b"],
                        )
                        assert swap is not None
                    target_a = topics.get(swap.topic_a_id)
                    target_b = topics.get(swap.topic_b_id)
                    st.caption(
                        "Fills — "
                        f"{ctx.topic_label(swap.topic_a_id)}: {swap.fill_a_before} → "
                        f"{swap.fill_a_after} (cap "
                        f"{capacity_display(target_a.capacity if target_a else None)}); "
                        f"{ctx.topic_label(swap.topic_b_id)}: {swap.fill_b_before} → "
                        f"{swap.fill_b_after} (cap "
                        f"{capacity_display(target_b.capacity if target_b else None)})."
                    )
                    st.caption(
                        "Coach fill after: "
                        + " · ".join(
                            f"{coach_names.get(cid, cid)} {load}/"
                            f"{capacity_display(coach_capacities.get(cid))}"
                            for cid, load in swap.coach_after.items()
                        )
                        + "."
                    )
                    swap_warnings: list[str] = []
                    for label, tid, banned, overflow, all_full, fill_after in (
                        (
                            ctx.student_label(swap.student_a_id),
                            swap.topic_a_id,
                            swap.a_banned,
                            swap.a_topic_overflow,
                            swap.a_all_coaches_full,
                            swap.fill_a_after,
                        ),
                        (
                            ctx.student_label(swap.student_b_id),
                            swap.topic_b_id,
                            swap.b_banned,
                            swap.b_topic_overflow,
                            swap.b_all_coaches_full,
                            swap.fill_b_after,
                        ),
                    ):
                        target = topics.get(tid)
                        code = ctx.topic_code(tid)
                        if banned:
                            swap_warnings.append(
                                f"{label} **banned** {code} — "
                                "applying overrides the student's opt-out."
                            )
                        if overflow:
                            cap = target.capacity if target else "—"
                            swap_warnings.append(
                                f"Overflow on {code}: {fill_after} students on a topic with "
                                f"capacity {cap}."
                            )
                        if all_full:
                            members = target.coach_ids if target else ()
                            swap_warnings.append(
                                "Coach capacity exceeded by this edit: every supervising coach "
                                f"of {code} ({ctx.coaches_label(members)}) would be over capacity."
                            )
                    for sid, chosen, auto in (
                        (swap.student_a_id, swap.chosen_coach_a, swap.auto_coach_a),
                        (swap.student_b_id, swap.chosen_coach_b, swap.auto_coach_b),
                    ):
                        if chosen is not None and chosen != auto and chosen in swap.full_members:
                            swap_warnings.append(
                                f"Chosen coach {coach_names.get(chosen, chosen)} for "
                                f"{ctx.student_label(sid)} would be over capacity."
                            )
                    for problem in swap_warnings:
                        st.warning(problem)

                if st.button("✅ Apply swap", type="primary", key="ta_review_apply_swap"):
                    updated = [
                        Assignment(**dataclasses.asdict(a))
                        for a in ctx.effective()
                        if a.student_id not in (swap.student_a_id, swap.student_b_id)
                    ]
                    updated.append(
                        Assignment(
                            student_id=swap.student_a_id,
                            topic_id=swap.topic_a_id,
                            preference_rank=swap.a_rank,
                            effective_cost=swap.a_cost,
                            forced=swap_a.forced_topic == swap.topic_a_id,
                            coach_id=swap.chosen_coach_a,
                        )
                    )
                    updated.append(
                        Assignment(
                            student_id=swap.student_b_id,
                            topic_id=swap.topic_b_id,
                            preference_rank=swap.b_rank,
                            effective_cost=swap.b_cost,
                            forced=swap_b.forced_topic == swap.topic_b_id,
                            coach_id=swap.chosen_coach_b,
                        )
                    )
                    updated.sort(key=lambda a: a.student_id)
                    sess.push_undo(state)
                    state.manual_edits = updated
                    sess.flash(
                        f"Swapped {swap_a.display_name} ↔ {swap_b.display_name} "
                        f"({ctx.topic_code(swap.topic_a_id)} ↔ {ctx.topic_code(swap.topic_b_id)}). "
                        "Metrics recomputed.",
                        "success",
                    )
                    st.rerun()
