from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from thesis_allocation.app import demo
from thesis_allocation.app import session as sess
from thesis_allocation.app.grid_examples import (
    EXAMPLE_PREFIX,
    example_bytes,
    find_example,
    inputs_fingerprint,
    load_example,
)
from thesis_allocation.app.session import DashboardState
from thesis_allocation.app.session_samples import SAMPLE_SETS
from thesis_allocation.engine.config import AllocationConfig
from thesis_allocation.engine.grid_search import (
    GRANULARITY_PRESETS,
    QUICK_LEVEL,
    GridCombo,
    GridRunResult,
    count_combos,
    run_grid_search,
    summarise,
)

ROOT = Path(__file__).resolve().parents[1]
APP_DIR = ROOT / "src" / "thesis_allocation" / "app"
DEMO_DIR = ROOT / "samples" / "demo"
EXAMPLE_SET = "Synthetic 300"
EXAMPLE_FILE = DEMO_DIR / "grid-example-synthetic-300.json"
BUTTON = "ta_grid_example"


def _state(label: str = EXAMPLE_SET) -> DashboardState:
    survey, topics = SAMPLE_SETS[label]
    state = DashboardState()
    sess.ingest_survey(state, survey, (DEMO_DIR / survey).read_bytes())
    sess.ingest_topics(state, topics, (DEMO_DIR / topics).read_bytes())
    return state


def _page(monkeypatch: pytest.MonkeyPatch, state: DashboardState) -> AppTest:
    monkeypatch.setenv(demo.ENV_DEMO, "1")
    at = AppTest.from_file(str(APP_DIR / "pages" / "grid_search.py"), default_timeout=120)
    at.session_state["ta"] = state
    at.run()
    assert not at.exception
    return at


def _tiny_report():
    combo = GridCombo((0, 1, 100, 1500, 2500), 5000)
    result = GridRunResult(
        combo=combo,
        status="optimal",
        objective=1.0,
        n_assigned=1,
        satisfaction_score=1.0,
        fairness_score=1.0,
        rank_counts={"1": 1},
        solve_time_sec=0.1,
    )
    return summarise([result])


def test_bundled_example_loads_with_the_current_scoring_and_a_real_front():
    example = load_example(EXAMPLE_FILE)
    assert example is not None
    assert not example.report.legacy
    assert example.sample_set == EXAMPLE_SET
    assert len(example.report.results) == 661
    assert len(example.report.frontier_outcomes()) >= 4


def test_bundled_example_matches_its_sample_set_only():
    state = _state()
    found = find_example(state, DEMO_DIR)
    assert found is not None
    assert found[0] == EXAMPLE_PREFIX + EXAMPLE_FILE.stem
    assert find_example(_state("Synthetic 100"), DEMO_DIR) is None
    state.config = AllocationConfig.from_dict(
        {
            **state.config.to_dict(),
            "solver": {**state.config.to_dict()["solver"], "leximin_phase2": True},
        }
    )
    assert find_example(state, DEMO_DIR) is None


def test_example_file_round_trip_and_rejects(tmp_path):
    state = _state("Synthetic 100")
    path = tmp_path / "grid-example-x.json"
    path.write_bytes(example_bytes(_tiny_report(), inputs_fingerprint(state), "Synthetic 100", 4))
    found = find_example(state, tmp_path)
    assert found is not None and found[1].cores == 4
    assert "on 4 workstation cores" in found[1].label
    (tmp_path / "grid-example-y.json").write_text("{not json", encoding="utf-8")
    assert load_example(tmp_path / "grid-example-y.json") is None
    assert find_example(DashboardState(), tmp_path) is None


def test_page_offers_the_example_only_for_matching_inputs(monkeypatch):
    at = _page(monkeypatch, _state())
    button = at.button(key=BUTTON)
    assert "on 16 workstation cores" in button.label and "661 settings" in button.label
    other = _page(monkeypatch, _state("Synthetic 100"))
    assert BUTTON not in {b.key for b in other.button}


def test_loading_the_example_renders_the_front_labelled_as_precomputed(monkeypatch):
    at = _page(monkeypatch, _state())
    at.button(key=BUTTON).click().run()
    assert not at.exception
    assert sess_report_id(at).startswith(EXAMPLE_PREFIX)
    assert any("Precomputed example sweep" in info.value for info in at.info)
    outcomes = [m for m in at.metric if m.label == "Pareto outcomes"]
    assert outcomes and int(outcomes[0].value) >= 4
    assert at.get("plotly_chart")
    assert BUTTON not in {b.key for b in at.button}
    assert not any("last sweep's average" in c.value for c in at.caption)


def sess_report_id(at: AppTest) -> str:
    return str(at.session_state["ta_grid_report_id"])


def test_quick_ladder_gives_a_multi_point_front_in_about_twenty_solves():
    state = _state()
    td = state.topics_data
    levels = dict(GRANULARITY_PRESETS[QUICK_LEVEL])
    levels["unranked"] = (state.config.costs.unranked_cost,)
    assert count_combos(levels) <= 40
    report = run_grid_search(
        state.students,
        td.topics,
        td.coaches,
        td.departments,
        state.config,
        levels=levels,
        max_workers=4,
    )
    assert len(report.frontier_outcomes()) >= 4


def test_page_offers_the_quick_ladder(monkeypatch):
    at = _page(monkeypatch, _state())
    assert "Quick" in at.selectbox(key="ta_grid_preset").options[-1]
    at.multiselect(key="ta_grid_axes").set_value(["rank1", "rank2", "rank3", "rank4", "rank5"])
    at.selectbox(key="ta_grid_preset").set_value(at.selectbox(key="ta_grid_preset").options[-1])
    at.run()
    assert not at.exception
    assert any("(22 after)" in c.value for c in at.caption)
