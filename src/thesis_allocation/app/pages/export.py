from __future__ import annotations

import json
from datetime import datetime

import streamlit as st

from thesis_allocation.app.attribution_notes import render_attribution_warnings
from thesis_allocation.app.mailing import (
    coach_list_csv_bytes,
    coach_list_rows,
    letters_text,
    student_letters,
)
from thesis_allocation.app.report_html import pseudonym_csv, render_report_html
from thesis_allocation.app.session import (
    effective_allocation,
    get_state,
    missing_inputs,
    page_state,
    report_salt,
    snapshot_state,
)
from thesis_allocation.engine.explain import explain_allocation, explanation_rows
from thesis_allocation.engine.fills import compute_fills
from thesis_allocation.io.allocation_exports import (
    assignment_export_csv_bytes,
    coach_roster_csv_bytes,
    department_summary_csv_bytes,
    explanation_csv_bytes,
)
from thesis_allocation.io.allocation_ods import write_allocation_ods_bytes
from thesis_allocation.io.survey_export import (
    survey_export_csv_bytes,
    survey_export_ods_bytes,
    topic_reference_csv_bytes,
)


def _stamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


state = get_state()
st.header("Export")

effective = effective_allocation(state)
assignments = effective.assignments if effective else None
source_label = effective.label if effective else "no allocation yet"
st.caption(
    f"Exporting **{len(assignments) if assignments else 0} assignments** — source: {source_label}."
)

missing = missing_inputs(state)
if assignments and state.topics_data is not None:
    _td = state.topics_data
    render_attribution_warnings(
        compute_fills(_td.topics, _td.coaches, _td.departments, assignments).warnings,
        coach_names={c.coach_id: c.name for c in _td.coaches},
        student_names={s.student_id: s.display_name for s in state.students or []},
        topic_labels={t.topic_id: t.survey_code or t.topic_id for t in _td.topics},
    )

st.subheader("Survey responses (CSV / ODS)")
if state.students is None:
    st.info("Not available yet — missing: survey.")
else:
    survey_td = state.topics_data
    survey_topics = survey_td.topics if survey_td is not None else None
    survey_coaches = survey_td.coaches if survey_td is not None else ()
    survey_cols = st.columns(3 if survey_td is not None else 2)
    survey_cols[0].download_button(
        "Download survey responses (CSV)",
        data=lambda: survey_export_csv_bytes(state.students),
        file_name=f"survey-responses-{_stamp()}.csv",
        mime="text/csv",
        key="export_survey_csv",
    )
    survey_cols[1].download_button(
        "Download survey responses (ODS)",
        data=lambda: survey_export_ods_bytes(state.students, survey_topics, survey_coaches),
        file_name=f"survey-responses-{_stamp()}.ods",
        mime="application/vnd.oasis.opendocument.spreadsheet",
        key="export_survey_ods",
    )
    if survey_topics is not None:
        survey_cols[2].download_button(
            "Download topic reference (CSV)",
            data=lambda: topic_reference_csv_bytes(survey_topics, survey_coaches),
            file_name=f"topics-reference-{_stamp()}.csv",
            mime="text/csv",
            key="export_topics_reference_csv",
        )
    st.caption(
        "One row per accepted student, sorted by student number and numbered s001, s002, …: "
        "identity fields, all ranked preferences (lowercase topic codes) with prefilled "
        "tier1..tierN (equal numbers tie), forced_topic, banned_topics and the comment. "
        "Hand-edit those columns and re-upload the file as the survey to work with the "
        "changes. assigned_topic, assigned_coach and department_id are left empty as "
        "placeholders. Contains names — not for circulation."
    )

st.subheader("Allocation workbook (ODS)")
if missing:
    st.info("Not available yet — missing: " + ", ".join(missing) + ".")
else:
    assert state.students is not None and state.topics_data is not None
    metrics = effective.metrics if effective else None
    st.download_button(
        "Download allocation ODS",
        data=lambda: write_allocation_ods_bytes(
            state.students,
            state.topics_data.topics,
            state.topics_data.coaches,
            state.topics_data.departments,
            assignments,
            metrics,
            state.config,
        ),
        file_name=f"allocation-{_stamp()}.ods",
        mime="application/vnd.oasis.opendocument.spreadsheet",
        key="export_ods",
    )
    st.caption(
        "Three sheets: the allocation for review, the topics/capacities master, and the "
        "per-student list. Edit the first sheet and re-upload it to apply manual changes."
    )

st.subheader("Pseudonymised HTML report")
salt = report_salt()
if missing:
    st.info("Not available yet — missing: " + ", ".join(missing) + ".")
else:
    assert state.students is not None and state.topics_data is not None and assignments is not None
    st.download_button(
        "Download pseudonymised HTML report",
        data=lambda: render_report_html(
            state.students,
            state.topics_data.topics,
            state.topics_data.coaches,
            state.topics_data.departments,
            assignments,
            (effective.metrics if effective else None),
            salt,
        ).encode("utf-8"),
        file_name=f"allocation-report-{_stamp()}.html",
        mime="text/html",
        key="export_html",
    )
    with st.expander("Pseudonym legend (restricted — decode key, keep out of circulation)"):
        st.download_button(
            "Download pseudonym legend (CSV)",
            data=lambda: pseudonym_csv(state.students, salt).encode("utf-8"),
            file_name=f"pseudonym-legend-{_stamp()}.csv",
            mime="text/csv",
            key="export_legend",
        )
        st.caption(
            "Same session salt as the report. Anyone with this CSV can undo the "
            "pseudonymisation — handle it like the raw survey data."
        )

st.subheader("Student explanations (CSV)")
if missing:
    st.info("Not available yet — missing: " + ", ".join(missing) + ".")
else:
    assert state.students is not None and state.topics_data is not None and assignments is not None
    run_config = effective.config if effective else state.config
    st.download_button(
        "Download student explanations (CSV)",
        data=lambda: explanation_csv_bytes(
            explanation_rows(
                explain_allocation(
                    state.students,
                    state.topics_data.topics,
                    state.topics_data.coaches,
                    state.topics_data.departments,
                    assignments,
                    run_config,
                ),
                state.students,
                state.topics_data.topics,
            )
        ),
        file_name=f"allocation-explanations-{_stamp()}.csv",
        mime="text/csv",
        key="export_explanations",
    )
    st.caption(
        "One row per student: assigned topic, rank and a plain-language explanation of "
        "what blocked every better-ranked choice (full topic, coach at capacity, ban, "
        "forced assignment, rank limit, cost override or trade-off). Contains names — "
        "for coordinator communication, not for circulation."
    )

st.subheader("Assignments, coach roster and department summary (CSV)")
if missing:
    st.info("Not available yet — missing: " + ", ".join(missing) + ".")
else:
    assert state.students is not None and state.topics_data is not None and assignments is not None
    td = state.topics_data
    cols = st.columns(3)
    cols[0].download_button(
        "Download assignments (CSV)",
        data=lambda: assignment_export_csv_bytes(state.students, assignments),
        file_name=f"assignments-{_stamp()}.csv",
        mime="text/csv",
        key="export_assignments_csv",
    )
    cols[1].download_button(
        "Download coach roster (CSV)",
        data=lambda: coach_roster_csv_bytes(td.topics, assignments, td.coaches),
        file_name=f"coach-roster-{_stamp()}.csv",
        mime="text/csv",
        key="export_roster_csv",
    )
    cols[2].download_button(
        "Download department summary (CSV)",
        data=lambda: department_summary_csv_bytes(td.topics, td.departments, assignments),
        file_name=f"department-summary-{_stamp()}.csv",
        mime="text/csv",
        key="export_departments_csv",
    )
    st.caption(
        "Plain tables over the same effective allocation as every other export (manual "
        "edits win), with canonical master-data ids so the files join back to the topics "
        "master. Assignments: one row per assigned student (id, display name, topic, "
        "recorded rank, effective cost), sorted by student id. Coach roster: one row per "
        "(coach, student) supervision attribution — the recorded supervising coach, or "
        "every coach of the topic when the record carries no coach; the flag column marks "
        "recorded vs attributed rows. Department summary: assigned students per department "
        "against its target, with fill percentage and signed deviation (empty without a "
        "target)."
    )

st.subheader("Mailing drafts (contain personal data)")
if missing:
    st.info("Not available yet — missing: " + ", ".join(missing) + ".")
else:
    assert state.students is not None and state.topics_data is not None and assignments is not None
    td = state.topics_data
    topics_by_id = {t.topic_id: t for t in td.topics}
    coaches_by_id = {c.coach_id: c for c in td.coaches}
    run_config = effective.config if effective else state.config
    rank_mode = run_config.costs.tier_rank_mode
    mail_cols = st.columns(2)
    mail_cols[0].download_button(
        "Coach supervision lists (CSV)",
        data=lambda: coach_list_csv_bytes(
            coach_list_rows(
                state.students, topics_by_id, assignments, coaches_by_id, mode=rank_mode
            )
        ),
        file_name=f"coach-supervision-lists-{_stamp()}.csv",
        mime="text/csv",
        key="export_coach_lists_csv",
    )
    mail_cols[1].download_button(
        "Student letters (TXT)",
        data=lambda: letters_text(
            student_letters(
                state.students,
                topics_by_id,
                assignments,
                coaches_by_id,
                explain_allocation(
                    state.students,
                    state.topics_data.topics,
                    state.topics_data.coaches,
                    state.topics_data.departments,
                    assignments,
                    run_config,
                ),
                mode=rank_mode,
            )
        ).encode("utf-8"),
        file_name=f"student-letters-{_stamp()}.txt",
        mime="text/plain",
        key="export_student_letters_txt",
    )
    st.caption(
        "Addressed to the people involved, not the committee: per-coach supervision lists "
        "— one row per (coach, student) supervision pair with names, emails and the "
        "tier-aware rank label — and one plain-text outcome letter per student (the "
        "unassigned get a 'not yet allocated' letter), quoting the same per-student "
        "explanation as the CSV above. Unlike the pseudonymised committee report these "
        "drafts carry names and emails by design — for the coordinator to send, not "
        "for circulation."
    )

st.subheader("Configuration (JSON)")
st.download_button(
    "Download config JSON",
    data=lambda: json.dumps(state.config.to_dict(), indent=2, sort_keys=True).encode("utf-8"),
    file_name=f"allocation-config-{_stamp()}.json",
    mime="application/json",
    key="export_config",
)
st.caption(
    "Costs and capacity settings of this session — feed it back via the CLI for reproducible runs."
)

st.subheader("Session snapshot")
live_pages = page_state()
st.download_button(
    "Download session snapshot (JSON)",
    data=lambda: snapshot_state(state, pages=live_pages),
    file_name=f"ta-session-{_stamp()}.json",
    mime="application/json",
    key="export_snapshot",
)
st.caption(
    "Full dashboard state: uploads registry, parsed data references, all runs and manual edits."
)
