from __future__ import annotations

import io
import runpy
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
import streamlit as st
from streamlit.delta_generator import DeltaGenerator
from streamlit.testing.v1 import AppTest

from thesis_allocation.app import demo
from thesis_allocation.app import session as sess
from thesis_allocation.app.main import PAGE_REGISTRY
from thesis_allocation.app.session import DashboardState
from thesis_allocation.engine.solver import solve_allocation

ROOT = Path(__file__).resolve().parents[1]
APP_DIR = ROOT / "src" / "thesis_allocation" / "app"
DEMO_DIR = ROOT / "samples" / "demo"
GENERATOR = ROOT / "scripts" / "make_demo_samples.py"
EXTRA_SETS = ROOT / "samples" / "extra-sets.json"
TIMEOUT = 120

WORD_LIST_FILE = ROOT / "tests" / "word_list.txt"
WORD_LIST: tuple[str, ...] = (
    tuple(
        line.strip().lower()
        for line in WORD_LIST_FILE.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    )
    if WORD_LIST_FILE.is_file()
    else ()
)
WORD_LIST_SKIP = "the word list is not part of this tree: the word check did not run"


@pytest.fixture(autouse=True)
def _demo_mode_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(demo.ENV_DEMO, "0")


def _demo_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(demo.ENV_DEMO, "1")


def _hits(text: str) -> list[str]:
    low = text.lower()
    return [word for word in WORD_LIST if word in low]


def _bytes_text(data: bytes) -> str:
    if data[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            return "\n".join(zf.read(n).decode("utf-8", "ignore") for n in zf.namelist())
    return data.decode("utf-8", "ignore")


def _tree_text(at: AppTest) -> str:
    parts: list[str] = []

    def walk(node: object) -> None:
        proto = getattr(node, "proto", None)
        if proto is not None and hasattr(proto, "SerializeToString"):
            parts.append(proto.SerializeToString().decode("utf-8", "ignore"))
        children = getattr(node, "children", None)
        if isinstance(children, dict):
            for child in children.values():
                walk(child)

    walk(at._tree)
    return "\n".join(parts)


@pytest.mark.parametrize(
    "value, marker, expected",
    [
        ("1", False, True),
        ("true", False, True),
        ("YES", False, True),
        (" on ", False, True),
        ("0", True, False),
        ("false", True, False),
        ("No", True, False),
        ("off", True, False),
        (None, True, True),
        (None, False, False),
        ("", True, True),
        ("", False, False),
        ("maybe", True, True),
        ("maybe", False, False),
    ],
)
def test_demo_mode_env_and_marker_matrix(monkeypatch, tmp_path, value, marker, expected):
    monkeypatch.setattr(demo, "ROOT_DIR", tmp_path)
    if marker:
        (tmp_path / demo.MARKER_FILE).write_text("", encoding="utf-8")
    if value is None:
        monkeypatch.delenv(demo.ENV_DEMO, raising=False)
    else:
        monkeypatch.setenv(demo.ENV_DEMO, value)
    assert demo.demo_mode() is expected


def test_conftest_forces_demo_mode_off():
    assert demo.demo_mode() is False


@pytest.mark.skipif(not EXTRA_SETS.is_file(), reason="needs the full sample folder")
def test_no_marker_file_without_demo_export():
    assert WORD_LIST, "the full checkout carries the word list"
    assert not (ROOT / demo.MARKER_FILE).exists()


def _generator_constant(name: str):
    if str(GENERATOR.parent) not in sys.path:
        sys.path.insert(0, str(GENERATOR.parent))
    return runpy.run_path(str(GENERATOR), run_name="demo_generator")[name]


def test_generator_reproduces_the_committed_demo_files(tmp_path):
    out = tmp_path / "demo"
    subprocess.run(
        [sys.executable, str(GENERATOR), "--out", str(out)],
        check=True,
        capture_output=True,
        cwd=ROOT,
    )
    produced = sorted(p.name for p in out.iterdir())
    committed = sorted(p.name for p in DEMO_DIR.iterdir() if p.suffix in {".csv", ".ods"})
    assert produced == committed
    for name in produced:
        assert (out / name).read_bytes() == (DEMO_DIR / name).read_bytes(), name


def test_bundled_sweeps_match_the_committed_demo_sets():
    from thesis_allocation.app.grid_examples import EXAMPLE_GLOB, inputs_fingerprint, load_example
    from thesis_allocation.app.session_samples import SAMPLE_SETS

    paths = sorted(DEMO_DIR.glob(EXAMPLE_GLOB))
    assert paths
    for path in paths:
        example = load_example(path)
        assert example is not None and not example.report.legacy, path.name
        survey, topics = SAMPLE_SETS[example.sample_set]
        state = DashboardState()
        sess.ingest_survey(state, survey, (DEMO_DIR / survey).read_bytes())
        sess.ingest_topics(state, topics, (DEMO_DIR / topics).read_bytes())
        assert example.fingerprint == inputs_fingerprint(state), f"{path.name} is stale"


@pytest.mark.skipif(not WORD_LIST, reason=WORD_LIST_SKIP)
def test_demo_files_carry_no_listed_word():
    for path in sorted(DEMO_DIR.iterdir()):
        assert not _hits(_bytes_text(path.read_bytes())), path.name


def test_demo_addresses_use_only_reserved_domains():
    import re

    pattern = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
    seen = 0
    for path in sorted(DEMO_DIR.iterdir()):
        for domain in pattern.findall(_bytes_text(path.read_bytes())):
            seen += 1
            assert domain.endswith(".invalid") or domain.split(".")[0] == "example", (
                path.name,
                domain,
            )
    assert seen


def test_default_set_needs_lower_choices():
    import argparse

    from thesis_allocation import cli
    from thesis_allocation.engine.config import AllocationConfig

    args = argparse.Namespace(
        survey=str(DEMO_DIR / "survey-synthetic.csv"),
        topics=str(DEMO_DIR / "topics-master.csv"),
        capacities=None,
        overrides=None,
        config=None,
    )
    loaded = cli._load_inputs(args, with_overrides=False)
    result = solve_allocation(
        loaded.students, loaded.topics, loaded.coaches, loaded.departments, AllocationConfig()
    )
    assert result.status == "optimal"
    assert len(result.assignments) == _generator_constant("BASE_SIZE")
    ranks = [a.preference_rank for a in result.assignments]
    assert sum(1 for r in ranks if r is not None and r >= 3) >= 10


def test_every_offered_set_exists_in_demo_mode(monkeypatch):
    _demo_on(monkeypatch)
    sets = sess.sample_sets()
    assert set(sets) == set(sess.SAMPLE_SETS)
    assert sess.DEMO_DEFAULT_SET in sets
    for survey_name, topics_name in sets.values():
        assert (sess.samples_dir() / survey_name).is_file()
        assert (sess.samples_dir() / topics_name).is_file()
    for name in sess.UPLOAD_SAMPLES.values():
        assert (sess.samples_dir() / name).is_file(), name


def _demo_state(*, with_run: bool) -> DashboardState:
    state = DashboardState()
    survey_name, topics_name = sess.SAMPLE_SETS[sess.DEMO_DEFAULT_SET]
    sess.ingest_survey(state, survey_name, (sess.samples_dir() / survey_name).read_bytes())
    sess.ingest_topics(state, topics_name, (sess.samples_dir() / topics_name).read_bytes())
    if with_run:
        td = state.topics_data
        assert state.students is not None and td is not None
        result = solve_allocation(
            state.students, td.topics, td.coaches, td.departments, state.config
        )
        assert result.status == "optimal"
        sess.record_run(state, result)
    return state


def test_has_own_upload_separates_bundled_files_from_the_users_own(monkeypatch):
    _demo_on(monkeypatch)
    survey_name, topics_name = sess.SAMPLE_SETS[sess.DEMO_DEFAULT_SET]
    base = sess.samples_dir()
    state = DashboardState()
    state.uploads.survey = (survey_name, (base / survey_name).read_bytes())
    state.uploads.topics = (topics_name, (base / topics_name).read_bytes())
    assert not sess.has_own_upload(state)
    state.uploads.survey = (survey_name, b"my own survey bytes")
    assert sess.has_own_upload(state)
    state.uploads.survey = ("my-survey.ods", (base / survey_name).read_bytes())
    assert sess.has_own_upload(state)


def test_sidebar_caption_appears_only_with_the_users_own_upload(monkeypatch):
    _demo_on(monkeypatch)
    at = AppTest.from_file(str(APP_DIR / "main.py"), default_timeout=TIMEOUT)
    at.run()
    assert not at.exception
    assert not any("your own uploaded data" in c.value for c in at.sidebar.caption)

    own = DashboardState()
    own.uploads.survey = ("my-survey.ods", b"my own survey bytes")
    at = AppTest.from_file(str(APP_DIR / "main.py"), default_timeout=TIMEOUT)
    at.session_state["ta"] = own
    at.session_state[sess._DEMO_PRELOADED_KEY] = True
    at.run()
    assert not at.exception
    assert any("your own uploaded data" in c.value for c in at.sidebar.caption)


def test_main_boots_preloaded_with_the_banner(monkeypatch):
    _demo_on(monkeypatch)
    at = AppTest.from_file(str(APP_DIR / "main.py"), default_timeout=TIMEOUT)
    at.run()
    assert not at.exception
    state = at.session_state["ta"]
    assert state.students is not None
    assert len(state.students) == _generator_constant("BASE_SIZE")
    assert state.topics_data is not None
    assert len(state.topics_data.topics) == _generator_constant("N_TOPICS")
    assert any("the bundled sample data is fictional" in el.value for el in at.sidebar.info)
    assert any("the bundled sample data is fictional" in el.value for el in at.info)
    picker = next(el for el in at.selectbox if el.label == "Sample set")
    assert list(picker.options) == list(sess.sample_sets())
    if not WORD_LIST:
        pytest.skip(WORD_LIST_SKIP)
    assert not _hits(_tree_text(at))


@pytest.mark.parametrize("on", [True, False], ids=["demo", "full"])
def test_grid_search_names_the_demo_limits(monkeypatch, on):
    _demo_on(monkeypatch)
    state = _demo_state(with_run=False)
    if not on:
        monkeypatch.setenv(demo.ENV_DEMO, "0")
    at = AppTest.from_file(str(APP_DIR / "pages" / "grid_search.py"), default_timeout=TIMEOUT)
    at.session_state["ta"] = state
    at.run()
    assert not at.exception
    notes = [el.value for el in at.info if "this server has" in el.value]
    assert bool(notes) is on
    if on:
        assert "thousands of combinations" in notes[0]


@pytest.mark.parametrize("with_run", [False, True], ids=["fresh", "after-run"])
def test_every_page_and_export_renders_fictional_data_only(monkeypatch, with_run):
    _demo_on(monkeypatch)
    captured: list[tuple[str, object]] = []
    originals = {"dg": DeltaGenerator.download_button, "st": st.download_button}

    def capture_dg(self, label, data, *args, **kwargs):
        captured.append((label, data))
        return originals["dg"](self, label, data, *args, **kwargs)

    def capture_st(label, data, *args, **kwargs):
        captured.append((label, data))
        return originals["st"](label, data, *args, **kwargs)

    monkeypatch.setattr(DeltaGenerator, "download_button", capture_dg)
    monkeypatch.setattr(st, "download_button", capture_st)

    state = _demo_state(with_run=with_run)
    rendered: list[tuple[str, str]] = []
    for spec in PAGE_REGISTRY:
        at = AppTest.from_file(str(APP_DIR / spec.path), default_timeout=TIMEOUT)
        at.session_state["ta"] = state
        at.run()
        assert not at.exception, (spec.key, at.exception)
        rendered.append((spec.key, _tree_text(at)))

    if with_run:
        labels = [label for label, _ in captured]
        assert any("allocation ODS" in label for label in labels), labels
    exported: list[tuple[str, bytes]] = []
    for label, data in captured:
        payload = data() if callable(data) else data
        if isinstance(payload, str):
            payload = payload.encode("utf-8")
        assert isinstance(payload, bytes | bytearray), label
        exported.append((label, bytes(payload)))

    if not WORD_LIST:
        pytest.skip(WORD_LIST_SKIP)
    for key, text in rendered:
        assert not _hits(text), (key, _hits(text))
    for label, payload in exported:
        assert not _hits(_bytes_text(payload)), (label, _hits(_bytes_text(payload)))


@pytest.mark.skipif(not EXTRA_SETS.is_file(), reason="needs the full sample folder")
def test_demo_off_keeps_the_default_samples():
    assert sess.samples_dir() == ROOT / "samples"
    offered = sess.sample_sets()
    assert all(offered[label] == files for label, files in sess.SAMPLE_SETS.items())
    at = AppTest.from_file(str(APP_DIR / "main.py"), default_timeout=TIMEOUT)
    at.run()
    assert not at.exception
    assert at.session_state["ta"].students is None
    assert not any("bundled sample data is fictional" in el.value for el in at.sidebar.info)
