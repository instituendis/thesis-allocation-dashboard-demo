from __future__ import annotations

import csv
import io
from collections.abc import Callable

import pandas as pd
import streamlit as st

from thesis_allocation.app import session as sess
from thesis_allocation.app.main import page_exists, page_object
from thesis_allocation.engine.attribution import resolve_supervision, supervising_coaches
from thesis_allocation.engine.entities import (
    Coach,
    Department,
    Student,
    Topic,
    is_unconstrained,
)
from thesis_allocation.engine.labels import (
    RANK_LABELS,
    capacity_display,
    preference_string,
    rank_label,
)
from thesis_allocation.io.ods import neutralise_formula
from thesis_allocation.vocabulary import RANK_ORDER, natural_sort_key

RANK_OPTIONS: list[str] = [RANK_LABELS[rank] for rank in RANK_ORDER]


# SECURITY: text cells go through neutralise_formula (CWE-1236): the students
# rows carry free-text survey fields.
def _csv_bytes(rows: list[dict[str, object]]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    if rows:
        header = list(rows[0].keys())
        writer.writerow(header)
        for row in rows:
            writer.writerow(
                [
                    neutralise_formula(cell) if isinstance(cell, str) else cell
                    for cell in (row[column] for column in header)
                ]
            )
    return buffer.getvalue().encode("utf-8")


def _table_download(rows: list[dict[str, object]]) -> Callable[[], bytes]:
    return lambda rows=rows: _csv_bytes(rows)


state = sess.get_state()

st.title("🧭 Data Explorer")
st.caption(
    "Every table the session holds, filterable: the parsed survey and "
    "topics master, plus the assignments of the active run."
)

if not state.students and state.topics_data is None:
    st.info("Upload survey and topics data first.")
    if page_exists("upload"):
        st.page_link(page_object("upload"), label="Go to Upload")
    st.stop()

students: list[Student] = state.students or []
td = state.topics_data
topics: list[Topic] = td.topics if td else []
coaches: list[Coach] = td.coaches if td else []
departments: list[Department] = td.departments if td else []
effective = sess.effective_allocation(state)
assignments = effective.assignments if effective else None
assignment_source = effective.label if effective else ""

student_names = {s.student_id: s.display_name for s in students}
topic_by_id = {t.topic_id: t for t in topics}
coach_names = {c.coach_id: c.name for c in coaches}
dept_ids = sorted({d.department_id for d in departments}, key=natural_sort_key)
supervision = resolve_supervision(
    assignments or [], topics, {c.coach_id: c.capacity for c in coaches}
)
assigned_by_coach: dict[str, int] = {}
assigned_by_dept: dict[str, int] = {}
for a in assignments or []:
    topic = topic_by_id.get(a.topic_id)
    if topic is None:
        continue
    for coach_id in supervising_coaches(a, topic, supervision):
        assigned_by_coach[coach_id] = assigned_by_coach.get(coach_id, 0) + 1
    assigned_by_dept[topic.department_id] = assigned_by_dept.get(topic.department_id, 0) + 1

tab_students, tab_topics, tab_coaches, tab_depts, tab_assign = st.tabs(
    ["Students", "Topics", "Coaches", "Departments", "Assignments"],
    key="ta_explorer_tabs",
)

with tab_students:
    if not students:
        st.info("No survey parsed yet — students appear here once it is uploaded.")
    else:
        search = st.text_input("Search (student id or name)", key="ta_explorer_student_search")
        only_thesis = st.checkbox(
            "Only students wanting a thesis this year", value=True, key="ta_explorer_only_thesis"
        )
        needle = search.strip().lower()
        rows = []
        for s in students:
            if only_thesis and not s.wants_thesis_this_year:
                continue
            matches = needle in s.student_id.lower() or needle in s.display_name.lower()
            if needle and not matches:
                continue
            rows.append(
                {
                    "student_id": s.student_id,
                    "display_name": s.display_name,
                    "email": s.email,
                    "wants_thesis_this_year": s.wants_thesis_this_year,
                    "preferences": preference_string(s),
                    "forced_topic": s.forced_topic or "",
                    "banned_topics": ", ".join(s.banned_topics),
                    "comment": s.comment,
                }
            )
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
        st.download_button(
            "Download students (CSV)",
            data=_table_download(rows),
            file_name="explorer-students.csv",
            mime="text/csv",
            key="ta_explorer_students_csv",
        )
        st.caption(f"Showing {len(rows)} of {len(students)} students.")

with tab_topics:
    if not topics:
        st.info("No topics master parsed yet — topics appear here once it is uploaded.")
    else:
        search = st.text_input("Search (topic id or title)", key="ta_explorer_topic_search")
        chosen_depts = st.multiselect("Departments", dept_ids, key="ta_explorer_topic_depts")
        max_capacity = max(
            (t.capacity for t in topics if not is_unconstrained(t.capacity)), default=0
        )
        if max_capacity > 0:
            min_capacity = st.slider(
                "Minimum capacity", 0, max_capacity, 0, key="ta_explorer_topic_min_cap"
            )
        else:
            min_capacity = 0
        needle = search.strip().lower()
        rows = []
        for t in topics:
            if needle and needle not in t.topic_id.lower() and needle not in t.title.lower():
                continue
            if chosen_depts and t.department_id not in chosen_depts:
                continue
            if t.capacity < min_capacity:
                continue
            rows.append(
                {
                    "topic_id": t.topic_id,
                    "short_id": t.short_id or t.topic_id,
                    "survey_code": t.survey_code,
                    "title": t.title,
                    "coaches": ", ".join(f"{coach_names.get(c, c)} ({c})" for c in t.coach_ids),
                    "department_id": t.department_id,
                    "capacity": capacity_display(t.capacity),
                    "min_capacity": t.min_capacity,
                    "target": "—" if t.target is None else str(t.target),
                    "profile": t.profile,
                }
            )
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
        st.download_button(
            "Download topics (CSV)",
            data=_table_download(rows),
            file_name="explorer-topics.csv",
            mime="text/csv",
            key="ta_explorer_topics_csv",
        )
        st.caption(f"Showing {len(rows)} of {len(topics)} topics.")

with tab_coaches:
    if not coaches:
        st.info("No coaches parsed yet.")
    else:
        search = st.text_input("Search (coach id, name or topic)", key="ta_explorer_coach_search")
        needle = search.strip().lower()
        rows = []
        for c in coaches:
            coach_topic_ids = [t.topic_id for t in topics if c.coach_id in t.coach_ids]
            if (
                needle
                and needle not in c.coach_id.lower()
                and needle not in c.name.lower()
                and not any(needle in tid.lower() for tid in coach_topic_ids)
            ):
                continue
            rows.append(
                {
                    "coach_id": c.coach_id,
                    "short_id": c.short_id or c.coach_id,
                    "name": c.name,
                    "capacity": capacity_display(c.capacity),
                    "min_capacity": c.min_capacity,
                    "target": "—" if c.target is None else str(c.target),
                    "n_topics": len(coach_topic_ids),
                    "assigned": assigned_by_coach.get(c.coach_id, 0),
                }
            )
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
        st.caption(f"Showing {len(rows)} of {len(coaches)} coaches.")

with tab_depts:
    if not departments:
        st.info("No departments parsed yet.")
    else:
        search = st.text_input("Search (department id)", key="ta_explorer_dept_search")
        needle = search.strip().lower()
        rows = []
        for d in departments:
            if needle and needle not in d.department_id.lower():
                continue
            dept_topics = [t for t in topics if t.department_id == d.department_id]
            rows.append(
                {
                    "department_id": d.department_id,
                    "desired_min": d.desired_min,
                    "desired_max": "—" if d.desired_max is None else str(d.desired_max),
                    "target": "—" if d.target is None else str(d.target),
                    "n_topics": len(dept_topics),
                    "total_capacity": capacity_display(sum(t.capacity for t in dept_topics)),
                    "assigned": assigned_by_dept.get(d.department_id, 0),
                }
            )
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
        st.caption(f"Showing {len(rows)} of {len(departments)} departments.")

with tab_assign:
    if assignments is None:
        st.info("Run an allocation first — assignments appear here once a run is active.")
    else:
        rank_filter = st.multiselect(
            "Preference ranks", RANK_OPTIONS, key="ta_explorer_assign_rank"
        )
        only_forced = st.checkbox("Only forced", key="ta_explorer_assign_forced")
        chosen_depts = st.multiselect("Departments", dept_ids, key="ta_explorer_assign_depts")
        chosen_coaches = st.multiselect(
            "Coaches",
            sorted(coach_names, key=natural_sort_key),
            format_func=lambda cid: f"{coach_names.get(cid, cid)} ({cid})",
            key="ta_explorer_assign_coaches",
        )
        search = st.text_input("Search (student or topic)", key="ta_explorer_assign_search")
        needle = search.strip().lower()
        rows = []
        for a in assignments:
            topic = topic_by_id.get(a.topic_id)
            name = student_names.get(a.student_id)
            if topic is None or name is None:
                continue
            topic_label = f"{topic.survey_code} — {topic.title}"
            if needle and (needle not in name.lower() and needle not in topic_label.lower()):
                continue
            if chosen_depts and topic.department_id not in chosen_depts:
                continue
            if chosen_coaches and not (
                set(supervising_coaches(a, topic, supervision)) & set(chosen_coaches)
            ):
                continue
            rank = rank_label(a.preference_rank)
            if rank_filter and rank not in rank_filter:
                continue
            if only_forced and not a.forced:
                continue
            coach = ", ".join(
                coach_names.get(c, c) for c in supervising_coaches(a, topic, supervision)
            )
            rows.append(
                {
                    "student": name,
                    "topic": topic_label,
                    "coach": coach,
                    "department_id": topic.department_id,
                    "rank": rank,
                    "effective_cost": a.effective_cost,
                    "forced": a.forced,
                    "via_topic_overflow": a.via_topic_overflow,
                    "via_coach_overflow": a.via_coach_overflow,
                }
            )
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
        st.download_button(
            "Download assignments (CSV)",
            data=_table_download(rows),
            file_name="explorer-assignments.csv",
            mime="text/csv",
            key="ta_explorer_assign_csv",
        )
        st.caption(f"Showing {len(rows)} of {len(assignments)} assignments ({assignment_source}).")
