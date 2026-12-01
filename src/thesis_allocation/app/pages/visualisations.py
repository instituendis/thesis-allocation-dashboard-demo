from __future__ import annotations

import pandas as pd
import streamlit as st

from thesis_allocation.app.main import require_inputs, require_run
from thesis_allocation.app.session import (
    effective_allocation,
    get_state,
)
from thesis_allocation.engine.analysis import compute_demand
from thesis_allocation.engine.entities import Topic
from thesis_allocation.engine.labels import topic_label
from thesis_allocation.viz import charts as viz_charts
from thesis_allocation.viz import chord as viz_chord
from thesis_allocation.viz import demand as viz_demand
from thesis_allocation.viz import heatmap as viz_heatmap
from thesis_allocation.viz import network as viz_network
from thesis_allocation.viz import sankey as viz_sankey
from thesis_allocation.vocabulary import natural_sort_key


def _topic_label(topic: Topic | None, fallback: str) -> str:
    if topic is None:
        return fallback
    return topic_label(topic, max_title=None)


state = get_state()
st.title("📊 Visualisations")

require_inputs(state, message="Upload (and validate) the survey and topics master first.")
require_run(
    state, message="Run an allocation first — the charts describe the effective allocation."
)

effective = effective_allocation(state)
assignments = effective.assignments if effective else None
source = effective.label if effective else ""

assert state.students is not None and state.topics_data is not None
students = state.students
topics = state.topics_data.topics
coaches = state.topics_data.coaches
departments = state.topics_data.departments
coach_names = {c.coach_id: c.name for c in coaches}

st.caption(f"Showing {len(assignments)} assignments from {source}.")

tab_sankey, tab_chord, tab_network, tab_heatmaps, tab_dists, tab_demand = st.tabs(
    ["Sankey", "Chord (topic ⇄ department)", "Network", "Heatmaps", "Distributions", "Demand"]
)

with tab_sankey:
    sankey_mode = st.selectbox(
        "Mode",
        ("Aggregate", "Per student"),
        help=(
            "Aggregate shows counts; per student colours every link by the preference rank earned."
        ),
        key="ta_viz_sankey_mode",
    )
    st.plotly_chart(
        viz_sankey.build_sankey(
            students,
            topics,
            coaches,
            departments,
            assignments,
            mode="per_student" if sankey_mode == "Per student" else "aggregate",
        ),
        width="stretch",
    )
    st.caption(
        "Aggregate collapses the cohort into a single Students node; per student draws one "
        "rank-coloured link per assignment — that mode grows tall with the cohort size."
    )

with tab_chord:
    st.plotly_chart(
        viz_chord.build_chord(topics, departments, assignments),
        width="stretch",
    )
    st.caption(
        "Bipartite arc-flow (pure plotly cannot draw circular chords): ribbon width = students, "
        "ribbon colour = the preference rank they got — the legend matches the drawn colours."
    )

with tab_network:
    topic_by_id = {t.topic_id: t for t in topics}
    id_of_name: dict[str, str] = {}
    for student in students:
        id_of_name.setdefault(student.display_name, student.student_id)
    focus_name = st.selectbox(
        "Highlight student",
        ["—"] + sorted(id_of_name, key=natural_sort_key),
        help=(
            "Dims every other flow and draws the chosen student's topic–coach edge "
            "at full rank colour."
        ),
        key="ta_viz_network_focus",
    )
    focus_id = id_of_name.get(focus_name) if focus_name != "—" else None
    st.plotly_chart(
        viz_network.build_network(
            topics, coaches, departments, assignments, focus_student=focus_id
        ),
        width="stretch",
    )
    if focus_id is not None:
        assigned = next((a for a in assignments if a.student_id == focus_id), None)
        detail = (
            f"assigned to {_topic_label(topic_by_id.get(assigned.topic_id), assigned.topic_id)}"
            if assigned is not None
            else "not assigned to any topic"
        )
        st.caption(f"Highlighting **{focus_name}** — {detail}.")
    else:
        st.caption(
            "Nodes sized by assigned students; edges topic–coach and topic–department "
            "coloured by department."
        )

with tab_heatmaps:
    heatmap_kind = st.selectbox(
        "Heatmap kind",
        ("Student × topic", "Coach × topic", "Department × topic"),
        key="ta_viz_heatmap_kind",
    )
    if heatmap_kind == "Coach × topic":
        heatmap_fig = viz_heatmap.build_coach_topic_heatmap(topics, coaches, assignments)
    elif heatmap_kind == "Department × topic":
        heatmap_fig = viz_heatmap.build_department_topic_heatmap(topics, departments, assignments)
    else:
        heatmap_fig = viz_heatmap.build_student_topic_heatmap(students, topics, assignments)
    st.plotly_chart(heatmap_fig, width="stretch")
    st.caption(
        "Filled cells are assigned students only: a student appears once, in the topic (and "
        "its coach/department) they were allocated — every other cell stays empty."
    )

with tab_dists:
    metrics = effective.metrics if effective else None
    if metrics is None:
        st.info("Distribution charts need a completed run's metrics.")
    else:
        st.plotly_chart(viz_charts.build_rank_distribution(metrics), width="stretch")
        st.plotly_chart(viz_charts.build_capacity_fill(metrics), width="stretch")
        st.plotly_chart(viz_charts.build_cost_histogram(assignments), width="stretch")

with tab_demand:
    demand = compute_demand(students, topics, coaches, departments)
    st.plotly_chart(viz_demand.build_hot_topics(demand.topic_demand, topics), width="stretch")
    st.caption(
        "Hot topics: the most-requested offerings from the parsed preferences alone "
        "(no allocation involved). Requests count every student who ranked the topic "
        "at any position; the diamond is the capacity."
    )

    def _pressure(requests: int, capacity: int | None) -> str:
        if capacity is None or capacity <= 0:
            return "—"
        return f"{requests / capacity:.1f}×"

    topic_rows = []
    for t in sorted(
        topics,
        key=lambda t: -int(demand.topic_demand.get(t.topic_id, {}).get("requests", 0)),
    ):
        bucket = demand.topic_demand.get(t.topic_id, {})
        capacity = bucket.get("capacity")
        topic_rows.append(
            {
                "code": t.survey_code,
                "title": t.title,
                "coaches": ", ".join(coach_names.get(c, c) for c in t.coach_ids),
                "department": t.department_id,
                "capacity": "—" if capacity is None else capacity,
                "first_choice": bucket.get("first_choice", 0),
                "top3": bucket.get("top3_requests", 0),
                "requests": bucket.get("requests", 0),
                "pressure": _pressure(bucket.get("requests", 0), capacity),
            }
        )
    st.dataframe(pd.DataFrame(topic_rows), width="stretch", hide_index=True)
    st.caption("All topics by total requests; pressure = requests ÷ capacity.")

    left, right = st.columns(2)
    with left:
        coach_rows = []
        for cid, bucket in sorted(
            demand.coach_demand.items(),
            key=lambda item: -int(item[1].get("requests", 0) or 0),
        ):
            capacity = bucket.get("capacity")
            coach_rows.append(
                {
                    "coach": f"{coach_names.get(cid, cid)} ({cid})",
                    "n_topics": bucket.get("n_topics", 0),
                    "capacity": "—" if capacity is None else capacity,
                    "first_choice": bucket.get("first_choice", 0),
                    "top3": bucket.get("top3_requests", 0),
                    "requests": bucket.get("requests", 0),
                    "pressure": _pressure(int(bucket.get("requests", 0) or 0), capacity),
                }
            )
        st.dataframe(pd.DataFrame(coach_rows), width="stretch", hide_index=True)
        st.caption("Coach demand: sums the demand of their topics (co-supervised count in each).")
    with right:
        dept_rows = []
        for did, bucket in sorted(
            demand.department_demand.items(),
            key=lambda item: -int(item[1].get("requests", 0) or 0),
        ):
            capacity = bucket.get("capacity")
            dept_rows.append(
                {
                    "department": did,
                    "n_topics": bucket.get("n_topics", 0),
                    "capacity": "—" if capacity is None else capacity,
                    "first_choice": bucket.get("first_choice", 0),
                    "top3": bucket.get("top3_requests", 0),
                    "requests": bucket.get("requests", 0),
                    "pressure": _pressure(int(bucket.get("requests", 0) or 0), capacity),
                }
            )
        st.dataframe(pd.DataFrame(dept_rows), width="stretch", hide_index=True)
        st.caption(
            "Department demand: sums its topics' demand; capacity — when any topic "
            "is unconstrained."
        )
