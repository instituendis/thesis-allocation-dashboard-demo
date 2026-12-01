from __future__ import annotations

import pandas as pd
import streamlit as st

from thesis_allocation.app import session as sess
from thesis_allocation.app.analysis_helpers import (
    DEFAULT_WORST_OFF_RANK,
    _fairness_rows,
    _headlines,
    _mean_rank,
    _mean_rank_from_buckets,
    _pct,
    _ranked_by_entity,
    _render_callouts,
    _topic_cell,
    _worst_off_rows,
)
from thesis_allocation.app.attribution_notes import render_attribution_warnings
from thesis_allocation.app.main import require_run
from thesis_allocation.app.runs_diff import assignments_diff, rank_change_cell
from thesis_allocation.app.whatif import delta_rows, whatif_seat
from thesis_allocation.engine.analysis import Bottleneck
from thesis_allocation.engine.analysis_bundle import analyse_allocation
from thesis_allocation.engine.entities import (
    UNCONSTRAINED_CAPACITY,
    Coach,
    Department,
    Student,
    Topic,
)
from thesis_allocation.engine.labels import RANK_LABELS, capacity_display, rank_label
from thesis_allocation.viz import ceiling as viz_ceiling
from thesis_allocation.viz import charts as viz_charts
from thesis_allocation.viz import demand as viz_demand
from thesis_allocation.viz import dept_satisfaction as viz_satisfaction
from thesis_allocation.viz import funnel as viz_funnel
from thesis_allocation.viz import radar as viz_radar
from thesis_allocation.viz import utilization as viz_utilization
from thesis_allocation.vocabulary import RANK_BUCKETS, RANK_ORDER, natural_sort_key, rank_bucket

state = sess.get_state()

st.title("📈 Analysis")
st.caption("Students, coaches, departments, capacity and fairness of the effective allocation.")

require_run(
    state,
    message="Run an allocation first — the analysis describes a completed allocation run.",
)

effective = sess.effective_allocation(state)
assignments = effective.assignments if effective else None
source = effective.label if effective else ""
run_config = effective.config if effective else state.config
assert assignments is not None

assert state.students is not None and state.topics_data is not None
students: list[Student] = state.students
topics: list[Topic] = state.topics_data.topics
coaches: list[Coach] = state.topics_data.coaches
departments: list[Department] = state.topics_data.departments
topics_by_id = {t.topic_id: t for t in topics}
coach_names = {c.coach_id: c.name for c in coaches}
student_names = {s.student_id: s.display_name for s in students}

phase_run = effective.run if effective and not effective.edited else None
described = analyse_allocation(
    students,
    topics,
    coaches,
    departments,
    assignments,
    run_config,
    epsilon_phase2=bool(phase_run and phase_run.epsilon_phase2),
    leximin_applied=bool(phase_run and phase_run.leximin_applied),
)
m = described.analysis
record_metrics = described.metrics
ceilings = described.ceilings
explanations = described.explanations
ranked_by_dept = _ranked_by_entity(assignments, topics_by_id, "department_id")
render_attribution_warnings(
    described.view.fills.warnings,
    coach_names=coach_names,
    student_names=student_names,
    topic_labels={t.topic_id: t.survey_code or t.topic_id for t in topics},
)

tab_summary, tab_students, tab_coaches, tab_departments, tab_capacity, tab_fairness = st.tabs(
    ["Summary", "Students", "Coaches", "Departments", "Capacity", "Fairness"]
)

with tab_summary:
    satisfaction = m.satisfaction
    col1, col2, col3, col4, col5, col6 = st.columns(6)
    col1.metric("Assigned", f"{satisfaction.n_assigned}/{len(students)}")
    col2.metric("Top-1 choice %", f"{satisfaction.top1_pct:.1f}")
    col3.metric("Top-3 %", f"{satisfaction.top3_pct:.1f}")
    col4.metric(
        "Mean rank", "—" if satisfaction.mean_rank is None else f"{satisfaction.mean_rank:.2f}"
    )
    col5.metric(
        "4th choice or worse",
        m.fairness.n_bottom,
        help="Students at their 4th or 5th choice, or placed off their list.",
    )
    col6.metric("Fairness score", f"{m.fairness.overall_score * 100:.1f}")
    st.caption(f"{len(assignments)} assignments ({source}).")

    _render_callouts(_headlines(m, ceilings, len(students), topics_by_id, coach_names))

    left, right = st.columns(2)
    with left:
        st.plotly_chart(viz_charts.build_rank_distribution(record_metrics), width="stretch")
    with right:
        st.plotly_chart(viz_ceiling.build_ceiling_chart(ceilings, len(students)), width="stretch")
        st.caption(
            "Achievable = the most students who could get a top-k choice at once under the "
            "topic and coach capacities (max-flow bound; department targets and penalties "
            "ignored). The gap is what the other constraints and cost weights cost."
        )

with tab_students:
    st.plotly_chart(viz_funnel.build_satisfaction_funnel(m.satisfaction), width="stretch")
    rank_rows = []
    for rank in RANK_ORDER:
        key = rank_bucket(rank)
        count = m.satisfaction.rank_counts.get(key, 0)
        ceiling = next((c for c in ceilings if c.max_rank == rank), None)
        rank_rows.append(
            {
                "Rank": RANK_LABELS[rank],
                "Count": count,
                "Tied": m.satisfaction.tied_counts.get(key, 0),
                "Share %": round(100.0 * count / m.satisfaction.n_assigned, 1)
                if m.satisfaction.n_assigned
                else 0.0,
                "Cumulative": sum(
                    m.satisfaction.rank_counts.get(k, 0)
                    for k in RANK_BUCKETS[: RANK_ORDER.index(rank) + 1]
                ),
                "Ceiling (≤ rank)": "—" if ceiling is None else str(ceiling.achievable),
            }
        )
    st.dataframe(pd.DataFrame(rank_rows), width="stretch", hide_index=True)
    st.caption(
        "Tied marks placements on an indifference tier: they keep "
        "their rank bucket — a tied 1st still counts as a first choice — and "
        "are additionally counted as tied."
    )

    st.subheader("Worst-off students")
    min_rank = st.selectbox(
        "Show students at this rank or worse",
        options=[2, 3, 4, 5],
        index=[2, 3, 4, 5].index(DEFAULT_WORST_OFF_RANK),
        format_func=lambda r: RANK_LABELS[r],
        key="ta_analysis_worst_rank",
        help="Unranked placements and unassigned students are always listed.",
    )
    worst = _worst_off_rows(explanations, students, topics_by_id, coach_names, int(min_rank))
    if worst:
        st.dataframe(pd.DataFrame(worst), width="stretch", hide_index=True)
        st.caption(
            "The *Why* column names what blocked each better-ranked choice: full topic, "
            "coach at capacity, ban, forced assignment, rank limit, cost override, or a "
            "trade-off the optimum made. The Review page shows the same detail per "
            "student; the Export page offers it as a CSV."
        )
    else:
        st.success(f"Nobody is at their {RANK_LABELS[int(min_rank)]} or worse.")

with tab_coaches:
    st.plotly_chart(viz_utilization.build_coach_utilization(m), width="stretch")
    st.plotly_chart(
        viz_satisfaction.build_coach_satisfaction(m.per_coach_ranks, coach_names), width="stretch"
    )

    coach_rows = []
    for cid in sorted(m.per_coach, key=natural_sort_key):
        entry = m.per_coach[cid]
        demand = m.coach_demand.get(cid, {})
        coach_rows.append(
            {
                "coach_id": cid,
                "name": coach_names.get(cid, cid),
                "topics": demand.get("n_topics", 0),
                "assigned": entry.assigned,
                "capacity": capacity_display(
                    entry.capacity if entry.capacity is not None else UNCONSTRAINED_CAPACITY
                ),
                "min_capacity": entry.min_capacity,
                "target": "—" if entry.target is None else str(entry.target),
                "utilization %": _pct(entry.utilization_pct),
                "overflow": entry.overflow,
                "first-choice demand": demand.get("first_choice", 0),
                "unmet first choice": demand.get("unmet_first_choice", 0),
                "mean rank": _mean_rank_from_buckets(m.per_coach_ranks[cid]),
            }
        )
    st.dataframe(pd.DataFrame(coach_rows), width="stretch", hide_index=True)
    st.caption(
        "First-choice demand counts students who ranked one of the coach's topics "
        "first; *unmet* are those who ended up elsewhere. Mean rank is over the "
        "coach's assigned students (ranked placements only)."
    )

    with st.expander("Coach roster"):
        roster_coach = st.selectbox(
            "Coach",
            options=sorted(coach_names, key=natural_sort_key),
            format_func=lambda cid: f"{coach_names.get(cid, cid)} ({cid})",
            key="ta_analysis_roster_coach",
        )
        roster = []
        for a in assignments:
            topic = topics_by_id.get(a.topic_id)
            if topic is None:
                continue
            if roster_coach not in described.view.coaches_of(a):
                continue
            roster.append(
                {
                    "Student": student_names.get(a.student_id, a.student_id),
                    "Topic": f"{topic.survey_code} — {topic.title}",
                    "Rank": rank_label(a.preference_rank),
                    "Forced": a.forced,
                }
            )
        roster.sort(
            key=lambda r: (natural_sort_key(str(r["Topic"])), natural_sort_key(str(r["Student"])))
        )
        if roster:
            st.dataframe(pd.DataFrame(roster), width="stretch", hide_index=True)
        else:
            st.caption("No students assigned to this coach.")

with tab_departments:
    st.plotly_chart(viz_utilization.build_department_utilization(m), width="stretch")
    st.plotly_chart(
        viz_satisfaction.build_department_satisfaction(m.per_department_ranks), width="stretch"
    )
    dept_by_id = {d.department_id: d for d in departments}
    dept_rows = []
    for did in sorted(m.per_department, key=natural_sort_key):
        entry = m.per_department[did]
        demand = m.department_demand.get(did, {})
        dept = dept_by_id.get(did)
        dept_rows.append(
            {
                "department_id": did,
                "topics": demand.get("n_topics", 0),
                "seats": demand.get("capacity", 0),
                "assigned": entry.assigned,
                "desired_min": dept.desired_min if dept else "—",
                "desired_max": "—"
                if dept is None or dept.desired_max is None
                else dept.desired_max,
                "target": "—" if dept is None or dept.target is None else dept.target,
                "shortfall": entry.shortfall,
                "over max": entry.overflow,
                "first-choice demand": demand.get("first_choice", 0),
                "unmet first choice": demand.get("unmet_first_choice", 0),
                "mean rank": _mean_rank(ranked_by_dept.get(did, [])),
            }
        )
    st.dataframe(pd.DataFrame(dept_rows), width="stretch", hide_index=True)
    st.caption(
        "Seats = total capacity of the department's topics. Shortfall counts students "
        "missing to the desired minimum; *over max* counts those above the desired "
        "maximum."
    )

with tab_capacity:
    st.plotly_chart(viz_charts.build_capacity_fill(record_metrics), width="stretch")
    st.plotly_chart(viz_demand.build_demand_vs_capacity(m.topic_demand, topics), width="stretch")

    st.subheader("Bottlenecks")
    if m.bottlenecks:
        bottleneck_rows = []
        bottleneck_labels: dict[Bottleneck, str] = {}
        for b in m.bottlenecks:
            if b.kind == "topic":
                topic = topics_by_id.get(b.entity_id)
                label = f"{topic.survey_code} — {topic.title}" if topic is not None else b.entity_id
            else:
                label = coach_names.get(b.entity_id, b.entity_id)
            bottleneck_labels[b] = label
            bottleneck_rows.append(
                {
                    "Kind": b.kind,
                    "Entity": label,
                    "Assigned / capacity": f"{b.assigned}/{b.capacity}",
                    "Unmet first choice": b.unmet_first_choice,
                }
            )
        st.dataframe(pd.DataFrame(bottleneck_rows), width="stretch", hide_index=True)
        st.caption(
            "Full topics and coaches that still had students ranking them first. "
            "Each extra seat there can serve one more first choice — the cheapest "
            "lever before changing cost weights."
        )

        with st.expander("What if +1 seat?"):
            chosen = st.selectbox(
                "Bottleneck to widen",
                options=m.bottlenecks,
                format_func=lambda b: bottleneck_labels[b],
                key="ta_whatif_entity",
                help="Bounded topics and coaches at capacity with unmet first-choice demand.",
            )
            if st.button("Run", key="ta_whatif_run"):
                try:
                    outcome = whatif_seat(
                        students,
                        topics,
                        coaches,
                        departments,
                        run_config,
                        chosen.kind,
                        chosen.entity_id,
                    )
                except ValueError as exc:
                    st.error(f"What-if failed: {exc}")
                else:
                    st.dataframe(
                        pd.DataFrame(delta_rows(outcome)), width="stretch", hide_index=True
                    )
                    diff = assignments_diff(
                        students,
                        topics_by_id,
                        outcome.baseline.assignments,
                        outcome.variant.assignments,
                        mode_a=run_config.costs.tier_rank_mode,
                        mode_b=run_config.costs.tier_rank_mode,
                    )
                    if diff.moves:
                        move_rows = [
                            {
                                "Student": student_names.get(mv.student_id, mv.student_id),
                                "Move": (
                                    f"{_topic_cell(mv.from_topic_id, topics_by_id)} → "
                                    f"{_topic_cell(mv.to_topic_id, topics_by_id)}"
                                ),
                                "Rank change": rank_change_cell(mv.from_rank, mv.to_rank),
                            }
                            for mv in diff.moves
                        ]
                        st.dataframe(pd.DataFrame(move_rows), width="stretch", hide_index=True)
                    else:
                        st.caption("No student moves: the extra seat is not taken.")
                    st.caption(
                        "What-if only — NOT saved: no run is recorded. To keep the extra "
                        "seat, change the capacity input and run the allocation again."
                    )
    else:
        st.success("No bottlenecks: no full topic or coach left first-choice demand unmet.")

    with st.expander("All topics"):
        topic_rows = []
        for tid in sorted(m.per_topic, key=natural_sort_key):
            entry = m.per_topic[tid]
            demand = m.topic_demand.get(tid, {})
            topic = topics_by_id.get(tid)
            topic_rows.append(
                {
                    "topic_id": tid,
                    "code": topic.survey_code if topic else "",
                    "coach": ", ".join(coach_names.get(c, c) for c in topic.coach_ids)
                    if topic
                    else "",
                    "department_id": topic.department_id if topic else "",
                    "assigned": entry.assigned,
                    "capacity": "—" if entry.capacity is None else entry.capacity,
                    "min_capacity": entry.min_capacity,
                    "target": "—" if entry.target is None else entry.target,
                    "utilization %": _pct(entry.utilization_pct),
                    "overflow": entry.overflow,
                    "first-choice demand": demand.get("first_choice", 0),
                    "top-3 demand": demand.get("top3_requests", 0),
                    "unmet first choice": demand.get("unmet_first_choice", 0),
                }
            )
        st.dataframe(pd.DataFrame(topic_rows), width="stretch", hide_index=True)

with tab_fairness:
    left, right = st.columns(2)
    with left:
        st.plotly_chart(viz_radar.build_fairness_radar(m.fairness), width="stretch")
    with right:
        st.plotly_chart(viz_radar.build_fairness_gauge(m.fairness), width="stretch")
    st.dataframe(pd.DataFrame(_fairness_rows(m.fairness)), width="stretch", hide_index=True)
    st.caption(
        "Justified envy: a student ranked a topic strictly better than their own outcome "
        "*and* higher than the student who holds it (forced placements never count). "
        "A sum-optimal allocation can still contain envy; the count shows how much "
        "individual fairness the cost weights traded away."
    )
    if m.fairness.equal_claim_students:
        st.caption(
            f"{m.fairness.equal_claim_students} student(s) share an equal claim on a topic "
            f"someone else holds ({m.fairness.equal_claim_pairs} pair(s)) — they ranked it "
            "at the same tier as the holder and did not get it. Not an injustice, shown "
            "for transparency: the tied contest was decided by the capacities and costs, "
            "not by a stronger claim."
        )
    st.plotly_chart(viz_charts.build_cost_histogram(assignments), width="stretch")

    if m.fairness.envy_students or m.fairness.n_bottom or m.bottlenecks:
        st.subheader("What would help")
        tips: list[str] = []
        if m.bottlenecks:
            tips.append(
                "Add seats where the Capacity tab shows unmet first-choice demand; "
                "that improves outcomes without changing any weight."
            )
        if m.fairness.n_bottom:
            tips.append(
                "Raise the 4th/5th-choice costs (or set a maximum acceptable rank "
                "on the Configure page) to push the worst-off students up, at the "
                "price of a few more 2nd/3rd choices elsewhere."
            )
        if m.fairness.envy_students:
            tips.append(
                "Try the epsilon-suboptimal second phase with *coaches* or "
                "*departments* as the balance target: it keeps the total cost "
                "within the chosen slack while spreading the load."
            )
        tips.append(
            "Compare candidate runs side by side on the Compare Runs page before exporting."
        )
        st.markdown("\n".join(f"- {tip}" for tip in tips))
