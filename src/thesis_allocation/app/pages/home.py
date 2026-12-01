from __future__ import annotations

import os

import streamlit as st

from thesis_allocation.app import demo
from thesis_allocation.app import session as sess
from thesis_allocation.app.main import config_summary, page_exists, page_object

STATUS_ICONS = {"done": "✅", "todo": "⬜", "warning": "⚠️", "error": "❌", "info": "ℹ️"}

ENV_SOURCE_URL = "THESIS_ALLOCATION_SOURCE_URL"

state = sess.get_state()


def step(
    number: int,
    title: str,
    status: str,
    detail: str,
    links: list[tuple[str, str]],
    extra: list[str] | None = None,
) -> None:
    with st.container(border=True):
        icon_col, text_col, link_col = st.columns([0.5, 5, 2.2], vertical_alignment="center")
        icon_col.markdown(f"### {STATUS_ICONS.get(status, '⬜')}")
        with text_col:
            st.markdown(f"**{number}. {title}**  \n{detail}")
            for line in extra or []:
                st.caption(line)
        with link_col:
            for key, label in links:
                if page_exists(key):
                    st.page_link(page_object(key), label=label)


def _report_lists(reports: list) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    for report in reports:
        if report is None:
            continue
        errors += list(getattr(report, "errors", []) or [])
        warnings += list(getattr(report, "warnings", []) or [])
    return errors, warnings


def load_sample_data(set_label: str) -> None:
    survey_name, topics_name = sess.sample_sets()[set_label]
    survey_path = sess.samples_dir() / survey_name
    topics_path = sess.samples_dir() / topics_name
    missing = [p.name for p in (survey_path, topics_path) if not p.is_file()]
    if missing:
        st.error(f"Sample files missing: {', '.join(missing)}.")
        return
    survey_report = sess.ingest_survey(state, survey_path.name, survey_path.read_bytes())
    topics_report = sess.ingest_topics(state, topics_path.name, topics_path.read_bytes())
    if state.uploads.overrides is not None:
        sess.clear_overrides(state)
    skipped = len(getattr(survey_report, "skipped", []) or [])
    note = f" ({skipped} survey rows skipped)" if skipped else ""
    sess.flash(
        f"Loaded {set_label}: {len(survey_report.students)} students, "
        f"{len(topics_report.topics)} topics{note}.",
        "success",
    )


st.title("🎓 Thesis Allocation")
st.markdown(
    "*Assign each student a thesis topic, as high on their ranking as the "
    "seats allow — within the topic and coach capacities, with department "
    "minimums and maximums weighed in — and review the result.*"
)

if demo.demo_mode():
    st.info(
        f"{demo.BANNER_TEXT}: the students, topics, coaches and departments in "
        "the bundled sets are invented. The base set is already loaded; pick another below."
    )

offered_sets = sess.sample_sets()
extra_labels = [label for label in offered_sets if label not in sess.SAMPLE_SETS]
col1, col2 = st.columns([1, 3])
with col1:
    if offered_sets:
        set_label = st.selectbox(
            "Sample set",
            options=list(offered_sets),
            help="Synthetic surveys: the base set, then 100/200/300 students (same edge cases; "
            "capacities scale with the cohort)"
            + (f", or {' and '.join(extra_labels)}." if extra_labels else "."),
        )
        if st.button(
            "🧪 Load sample data",
            help="Load the selected sample survey and topics master.",
        ):
            load_sample_data(set_label)
            st.rerun()
with col2:
    st.caption(
        "Sample data never leaves your session; real student data should never be committed to git."
    )

st.subheader("🧭 Workflow")

report_objs = [state.survey_report, state.topics_data, state.overrides_report]
errors, warnings = _report_lists(report_objs)
skipped = list(getattr(state.survey_report, "skipped", []) or []) if state.survey_report else []
data_ready = bool(state.students) and state.topics_data is not None
active = sess.active_record(state)

step1_extra = []
if skipped:
    step1_extra.append(
        f"{len(skipped)} survey row(s) skipped (unfinished, not "
        f"thesis-bound, …) — see the Upload page."
    )
for w in warnings[:2]:
    step1_extra.append(f"⚠️ {w}")
for e in errors[:2]:
    step1_extra.append(f"❌ {e}")
if errors:
    step1_status, step1_detail = "error", "Fatal data problems — fix them before allocating."
elif data_ready:
    step1_status = "done"
    source = (
        "capacity file"
        if state.uploads.capacity is not None
        and state.capacity_report is not None
        and not state.capacity_report.errors
        else "topics master"
    )
    step1_detail = (
        f"**{len(state.students)} students** · "
        f"**{len(state.topics_data.topics)} topics** · "
        f"**{len(state.topics_data.coaches)} coaches** · "
        f"**{len(state.topics_data.departments)} departments** "
        f"(from the {source})"
    )
else:
    step1_status, step1_detail = (
        "todo",
        (
            "Upload the Qualtrics survey plus a topics master — or a capacity file "
            "as the alternative topics source."
        ),
    )
step(
    1,
    "Upload & validate",
    step1_status,
    step1_detail,
    [("upload", "Upload & Validate")],
    step1_extra,
)

step2_detail = config_summary(state.config)
step(2, "Configure", "done" if data_ready else "todo", step2_detail, [("configure", "Configure")])

allocate_status = sess.input_status(state)
if allocate_status.errors:
    step3_status, step3_detail = (
        "error",
        "Blocked by data errors — the Upload page lists them.",
    )
elif active is not None:
    step3_status = "done"
    step3_detail = (
        f"Active run **{active.label}** — {active.status}, "
        f"{active.metrics.n_assigned}/{active.metrics.n_students} assigned."
    )
else:
    step3_status, step3_detail = "todo", "Run the ILP solver once data is validated."
step(3, "Allocate", step3_status, step3_detail, [("allocate", "Allocate")])

if state.manual_edits is not None:
    step4_status = "done"
    n_edited = len(state.manual_edits)
    step4_detail = (
        f"Manual edits active over run {active.label}."
        if active
        else f"{n_edited} edited assignment(s) active."
    )
elif active is not None:
    step4_status = "info"
    step4_detail = f"Run {active.label} ready for review — no manual edits yet."
else:
    step4_status, step4_detail = "todo", "Allocate first, then review the assignments."
step(4, "Review & adjust", step4_status, step4_detail, [("review", "Review & Adjust")])

if active is not None:
    step5_status = "done"
    step5_detail = f"Active run {active.label} ready for export."
else:
    step5_status, step5_detail = "todo", "Export the 3-sheet review workbook (after allocating)."
step(5, "Export", step5_status, step5_detail, [("export", "Export")])

with st.expander("ℹ️ About this app"):
    st.markdown(
        "Students rank up to five thesis topics in a Qualtrics survey. An "
        "integer program (PuLP/CBC) assigns every student "
        "to a topic while honouring per-topic and per-coach capacities and "
        "department minimums and maximums; preference ranks drive the cost, with configurable "
        "overflow and shortfall penalties.\n\n"
        "The result is exported as a 3-sheet ODS workbook for programme review. "
        "A manually edited workbook can be re-uploaded and is validated against "
        "capacities and preferences — closing the loop between solver and "
        "human judgement.\n\n"
        "**Workflow:** Upload & Validate → Configure → Allocate → Review & Adjust → "
        "Export. Your session is kept in the app server's memory (no database, "
        "no saved copy) and is lost when the tab closes or the server restarts; "
        "use *Download snapshot* in the sidebar to save and restore it."
    )
    st.markdown(
        "This app is licensed under the GNU Affero General Public License, version 3 or "
        "(at your option) any later version (AGPL-3.0-or-later)."
    )
    source_url = os.environ.get(ENV_SOURCE_URL, "").strip()
    if source_url.startswith(("https://", "http://")) and " " not in source_url:
        st.markdown(f"Source code: [{source_url}]({source_url})")
