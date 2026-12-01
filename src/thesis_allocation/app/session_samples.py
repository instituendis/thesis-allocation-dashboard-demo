from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

from thesis_allocation.app import demo
from thesis_allocation.app.session_inputs import (
    ingest_survey,
    ingest_topics,
)
from thesis_allocation.app.session_state import (
    DashboardState,
)

REPO_ROOT = Path(__file__).resolve().parents[3]


def samples_dir() -> Path:
    if demo.demo_mode():
        return demo.demo_dir()
    return REPO_ROOT / "samples"


SAMPLE_SETS: dict[str, tuple[str, str]] = {
    "Synthetic base set (with edge cases)": ("survey-synthetic.ods", "topics-master.ods"),
    "Synthetic 100": ("survey-synthetic-100.ods", "topics-master-100.ods"),
    "Synthetic 200": ("survey-synthetic-200.ods", "topics-master-200.ods"),
    "Synthetic 300": ("survey-synthetic-300.ods", "topics-master-300.ods"),
}

EXTRA_SETS_FILE = REPO_ROOT / "samples" / "extra-sets.json"

DEMO_DEFAULT_SET = "Synthetic base set (with edge cases)"

_DEMO_PRELOADED_KEY = "_ta_demo_preloaded"


def _extra_sets() -> dict[str, tuple[str, str]]:
    if not EXTRA_SETS_FILE.is_file():
        return {}
    raw = json.loads(EXTRA_SETS_FILE.read_text(encoding="utf-8"))
    return {str(label): (str(names[0]), str(names[1])) for label, names in raw.items()}


def sample_sets() -> dict[str, tuple[str, str]]:
    sets = dict(SAMPLE_SETS) if demo.demo_mode() else {**SAMPLE_SETS, **_extra_sets()}
    base = samples_dir()
    return {
        label: files
        for label, files in sets.items()
        if all((base / name).is_file() for name in files)
    }


def preload_demo(state: DashboardState) -> bool:
    if not demo.demo_mode() or st.session_state.get(_DEMO_PRELOADED_KEY):
        return False
    st.session_state[_DEMO_PRELOADED_KEY] = True
    if state.students is not None or state.topics_data is not None:
        return False
    survey_name, topics_name = SAMPLE_SETS[DEMO_DEFAULT_SET]
    base = samples_dir()
    ingest_survey(state, survey_name, (base / survey_name).read_bytes())
    ingest_topics(state, topics_name, (base / topics_name).read_bytes())
    return True


def has_own_upload(state: DashboardState) -> bool:
    base = samples_dir()
    for slot in (state.uploads.survey, state.uploads.topics):
        if slot is None:
            continue
        name, data = slot
        path = base / name
        if not path.is_file() or path.read_bytes() != data:
            return True
    return False


UPLOAD_SAMPLES: dict[str, str] = {
    "survey": "survey-synthetic.ods",
    "topics": "topics-master.ods",
    "overrides": "overrides-synthetic.csv",
    "capacity": "topic_coach_department_capacity-synthetic.csv",
}

SURVEY_UPLOAD_KEY = "ta_upload_survey"


def discard_survey_upload() -> None:
    st.session_state.pop(SURVEY_UPLOAD_KEY, None)
