from __future__ import annotations

import streamlit as st

from thesis_allocation.app import session as sess
from thesis_allocation.engine.validate import validate_inputs
from thesis_allocation.io.pipeline import SurveyReuploadDiff, survey_reupload_diff
from thesis_allocation.io.qualtrics import parse_survey_bytes

state = sess.get_state()

UPLOAD_TYPES = ["csv", "ods"]


def _render_report(report, title: str) -> None:
    if report is None:
        return
    errors = list(getattr(report, "errors", []) or [])
    warnings = list(getattr(report, "warnings", []) or [])
    for error in errors:
        st.error(f"{title}: {error}")
    if warnings:
        with st.expander(f"⚠️ {title}: {len(warnings)} warning(s)", expanded=False):
            for warning in warnings:
                st.warning(warning)


def _ingest(slot: str, uploaded, ingest) -> None:
    if uploaded is None:
        return
    data = uploaded.getvalue()
    current = getattr(state.uploads, slot)
    if current == (uploaded.name, data):
        return
    report = ingest(state, uploaded.name, data)
    errors = list(getattr(report, "errors", []) or [])
    if errors:
        sess.flash(f"{uploaded.name}: " + sess.join_capped(errors), "error")
    else:
        sess.flash(f"Loaded {uploaded.name}.", "success")


def _ingest_survey(uploaded) -> None:
    if uploaded is None:
        return
    data = uploaded.getvalue()
    if state.uploads.survey == (uploaded.name, data):
        return
    try:
        parsed = parse_survey_bytes(uploaded.name, data)
    except Exception:
        _ingest("survey", uploaded, sess.ingest_survey)
        return
    if parsed.errors or not state.students:
        _ingest("survey", uploaded, sess.ingest_survey)
        return
    incoming = sess.survey_reupload_students(state, uploaded.name, data)
    diff = survey_reupload_diff(state.students, incoming)
    _render_survey_reupload_preview(uploaded.name, data, diff)


def _render_survey_reupload_preview(name: str, data: bytes, diff: SurveyReuploadDiff) -> None:
    counts = f"{len(diff.added)} new - {len(diff.removed)} removed - {len(diff.changed)} changed"
    with st.expander("What changed vs the currently loaded survey", expanded=True):
        st.markdown(f"**{counts}**")
        if diff.changed:
            st.dataframe(
                {
                    "Student": [student_id for student_id, _ in diff.changed],
                    "What changed": [", ".join(field_names) for _, field_names in diff.changed],
                },
                width="stretch",
                hide_index=True,
            )
        replace_col, keep_col = st.columns(2)
        replace_clicked = replace_col.button(
            "Replace current survey", key="ta_survey_replace", type="primary"
        )
        keep_clicked = keep_col.button("Keep current survey", key="ta_survey_keep")
    if replace_clicked:
        report = sess.ingest_survey(state, name, data)
        errors = list(getattr(report, "errors", []) or [])
        if errors:
            sess.flash(f"{name}: " + sess.join_capped(errors), "error")
        else:
            sess.flash(f"Replaced the survey with {name}: {counts}.", "success")
        st.rerun()
    if keep_clicked:
        sess.flash(f"Kept the currently loaded survey; {name} was discarded.", "info")
        sess.discard_survey_upload()
        st.rerun()


def _load_sample(slot: str) -> None:
    name = sess.UPLOAD_SAMPLES[slot]
    path = sess.samples_dir() / name
    if not path.is_file():
        st.error(f"Sample file missing: {name}.")
        return
    data = path.read_bytes()
    if slot == "survey":
        sess.ingest_survey(state, path.name, data)
    elif slot == "topics":
        sess.ingest_topics(state, path.name, data)
    elif slot == "capacity":
        sess.ingest_capacities(state, path.name, data)
    else:
        sess.ingest_overrides(state, path.name, data)
    sess.flash(f"Sample loaded: {name}.", "success")


st.title("📤 Upload & Validate")
st.caption(
    "CSV or ODS. The survey slot takes the Qualtrics export **or** this app's "
    "own survey export (e.g. after hand-editing tiers, forced or banned "
    "topics there); entities come from the topics master **or** the capacity "
    "file (the master is optional once a capacity file is loaded); overrides "
    "are optional (forced/banned/cost per student)."
)

row1c1, row1c2 = st.columns(2)
row2c1, row2c2 = st.columns(2)
with row1c1:
    survey_file = st.file_uploader(
        "Student survey (Qualtrics export)", type=UPLOAD_TYPES, key=sess.SURVEY_UPLOAD_KEY
    )
    if st.button(
        "🧪 Use sample",
        key="ta_sample_survey",
        help="Load survey-synthetic.ods (the base synthetic set).",
    ):
        _load_sample("survey")
        st.rerun()
with row1c2:
    topics_file = st.file_uploader("Topics master", type=UPLOAD_TYPES, key="ta_upload_topics")
    if st.button(
        "🧪 Use sample",
        key="ta_sample_topics",
        help="Load topics-master.ods (the fictional demo topics).",
    ):
        _load_sample("topics")
        st.rerun()
with row2c1:
    capacity_file = st.file_uploader(
        "Topic / coach / department capacities",
        type=UPLOAD_TYPES,
        key="ta_upload_capacity",
        help="Alternative to the topics master: standalone "
        "entities with min/target/max capacities.",
    )
    if st.button(
        "🧪 Use sample",
        key="ta_sample_capacity",
        help="Load topic_coach_department_capacity-synthetic.csv "
        "(entities for the base synthetic set).",
    ):
        _load_sample("capacity")
        st.rerun()
with row2c2:
    overrides_file = st.file_uploader(
        "Overrides (optional)", type=UPLOAD_TYPES, key="ta_upload_overrides"
    )
    if st.button(
        "🧪 Use sample",
        key="ta_sample_overrides",
        help="Load overrides-synthetic.csv (2 forced, 2 banned, 2 cost rows against the base set).",
    ):
        _load_sample("overrides")
        st.rerun()

_ingest_survey(survey_file)
_ingest("topics", topics_file, sess.ingest_topics)
_ingest("capacity", capacity_file, sess.ingest_capacities)
_ingest("overrides", overrides_file, sess.ingest_overrides)

if state.uploads.overrides is not None and overrides_file is None:
    if st.button("✖️ Remove overrides file", key="ta_clear_overrides"):
        sess.clear_overrides(state)
        sess.flash("Overrides removed; students re-parsed from the survey.", "success")
        st.rerun()

if state.uploads.capacity is not None and capacity_file is None:
    if st.button("✖️ Remove capacities file", key="ta_clear_capacity"):
        sess.clear_capacities(state)
        sess.flash(
            "Capacities removed; entities re-parsed from the topics master when available.",
            "success",
        )
        st.rerun()

st.subheader("📋 Parsed inputs")

survey = state.uploads.survey
if survey is None:
    st.info("No survey uploaded yet.")
else:
    st.markdown(f"**Survey** — `{survey[0]}`")
    report = state.survey_report
    if report is None:
        st.warning("Survey not parsed yet.")
    else:
        students = state.students or []
        skipped = list(getattr(report, "skipped", []) or [])
        c1, c2, c3 = st.columns(3)
        c1.metric("Students", len(students))
        c2.metric("Skipped rows", len(skipped))
        c3.metric("Errors", len(report.errors))
        _render_report(report, "Survey")
        if skipped:
            with st.expander(f"Skipped rows ({len(skipped)})", expanded=False):
                st.dataframe(
                    {"Row": [s[0] for s in skipped], "Reason": [s[1] for s in skipped]},
                    width="stretch",
                    hide_index=True,
                )

topics = state.uploads.topics
if topics is None:
    st.info("No topics master uploaded yet.")
else:
    st.markdown(f"**Topics master** — `{topics[0]}`")
    td = state.topics_data
    if td is None:
        st.warning("Topics master not parsed yet.")
    else:
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Topics", len(td.topics))
        c2.metric("Coaches", len(td.coaches))
        c3.metric("Departments", len(td.departments))
        c4.metric("Errors", len(td.errors))
        _render_report(td, "Topics master")
        if (
            state.uploads.capacity is not None
            and state.capacity_report is not None
            and not state.capacity_report.errors
        ):
            st.caption(
                "Capacity file loaded — the topics master is optional; the "
                "capacity file drives the entities."
            )

capacity = state.uploads.capacity
if capacity is None:
    st.info("No capacities file uploaded yet (optional alternative to the topics master).")
else:
    st.markdown(f"**Capacities** — `{capacity[0]}`")
    cap_report = state.capacity_report
    if cap_report is None:
        st.warning("Capacities not parsed yet.")
    else:
        cap_topics = list(getattr(cap_report, "topics", []) or [])
        cap_coaches = list(getattr(cap_report, "coaches", []) or [])
        cap_depts = list(getattr(cap_report, "departments", []) or [])
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Topics", len(cap_topics))
        c2.metric("Coaches", len(cap_coaches))
        c3.metric("Departments", len(cap_depts))
        c4.metric("Errors", len(cap_report.errors))
        _render_report(cap_report, "Capacity file")
        if not cap_report.errors and state.topics_data is not None:
            st.caption(
                f"Capacities file drives the entities: "
                f"{len(state.topics_data.topics)} topics, "
                f"{len(state.topics_data.coaches)} coaches, "
                f"{len(state.topics_data.departments)} departments in effect."
            )

overrides = state.uploads.overrides
if overrides is not None:
    st.markdown(f"**Overrides** — `{overrides[0]}`")
    if state.overrides_report is None:
        st.warning(
            "Overrides are stored but not applied yet — they need a parsed "
            "survey **and** topics master (student ids and topic ids/codes "
            "must match)."
        )
    else:
        applied = state.overrides_report
        _render_report(applied, "Overrides")
        if not applied.errors:
            st.success(f"Overrides applied onto {len(state.students or [])} students.")

st.subheader("✅ Validation")

if not state.students or state.topics_data is None:
    st.info("Validation starts once the survey and the topics master are parsed.")
elif not state.topics_data.topics:
    st.info("Validation starts once a topic is loaded: see the errors of the topics file above.")
else:
    td = state.topics_data
    validation = validate_inputs(
        state.students, td.topics, td.coaches, td.departments, state.config
    )
    for error in validation.errors:
        st.error(f"Validation: {error}")
    if validation.errors:
        st.error("Allocation is blocked until the validation errors above are fixed.")
    if validation.warnings:
        with st.expander(f"⚠️ Validation: {len(validation.warnings)} warning(s)", expanded=False):
            for warning in validation.warnings:
                st.warning(warning)
    if not validation.errors and not validation.warnings:
        st.success("All inputs validated cleanly — ready to allocate.")
    elif not validation.errors:
        st.success("Inputs validated (with warnings) — ready to allocate.")
