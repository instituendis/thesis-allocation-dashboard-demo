from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from streamlit.testing.v1 import AppTest

APP_DIR = Path(__file__).resolve().parents[1] / "src" / "thesis_allocation" / "app"

RANK_OPTIONS = ["—", "1st choice", "2nd choice", "3rd choice", "4th choice", "5th choice"]


def _run_configure() -> AppTest:
    app_test = AppTest.from_file(str(APP_DIR / "pages" / "configure.py"), default_timeout=60)
    app_test.run()
    return app_test


def test_new_widgets_render_with_defaults() -> None:
    at = _run_configure()
    assert not at.exception
    assert at.checkbox(key="ta_cfg_allow_unranked").value is True
    min_rank = at.selectbox(key="ta_cfg_min_rank")
    assert list(min_rank.options) == RANK_OPTIONS
    assert min_rank.value == "—"
    assert at.selectbox(key="ta_cfg_max_rank").value == "5th choice"
    assert at.multiselect(key="ta_cfg_excluded").value == []
    assert at.slider(key="ta_cfg_epsilon").value == 0.0
    captions = [element.value for element in at.caption]
    assert "Off (exact optimum)" in captions
    state = at.session_state["ta"]
    assert state.config.costs.allow_unranked is True
    assert state.config.rank_limits.min_rank is None
    assert state.config.solver.epsilon_suboptimal is None


def test_min_rank_applies_on_rerun() -> None:
    at = _run_configure()
    at.selectbox(key="ta_cfg_min_rank").set_value("2nd choice").run()
    assert not at.exception
    state = at.session_state["ta"]
    assert state.config.rank_limits.min_rank == 2
    assert state.config.rank_limits.max_rank == 5


def test_epsilon_slider_applies_on_rerun() -> None:
    at = _run_configure()
    at.slider(key="ta_cfg_epsilon").set_value(0.25).run()
    assert not at.exception
    state = at.session_state["ta"]
    assert state.config.solver.epsilon_suboptimal == 0.25


def test_leximin_checkbox_renders_off_and_applies_on_rerun() -> None:
    at = _run_configure()
    assert not at.exception
    checkbox = at.checkbox(key="ta_cfg_leximin")
    assert checkbox.value is False
    assert checkbox.disabled is False
    at.checkbox(key="ta_cfg_leximin").set_value(True).run()
    assert not at.exception
    assert at.session_state["ta"].config.solver.leximin_phase2 is True


def test_leximin_disabled_while_epsilon_set_and_combination_rejected() -> None:
    at = _run_configure()
    at.checkbox(key="ta_cfg_leximin").set_value(True).run()
    state = at.session_state["ta"]
    assert state.config.solver.leximin_phase2 is True

    at.slider(key="ta_cfg_epsilon").set_value(0.25).run()
    assert not at.exception
    errors = " ".join(element.value for element in at.error)
    assert "mutually exclusive" in errors
    state = at.session_state["ta"]
    assert state.config.solver.leximin_phase2 is True
    assert state.config.solver.epsilon_suboptimal is None
    assert at.checkbox(key="ta_cfg_leximin").disabled is True
    assert at.checkbox(key="ta_cfg_leximin").value is True


def test_excluded_ranks_apply_in_natural_order() -> None:
    at = _run_configure()
    at.multiselect(key="ta_cfg_excluded").set_value(["3rd choice", "1st choice"]).run()
    assert not at.exception
    state = at.session_state["ta"]
    assert state.config.rank_limits.excluded == (1, 3)


def test_invalid_rank_window_keeps_previous_config() -> None:
    at = _run_configure()
    at.selectbox(key="ta_cfg_min_rank").set_value("4th choice").run()
    state = at.session_state["ta"]
    assert state.config.rank_limits.min_rank == 4
    at.selectbox(key="ta_cfg_max_rank").set_value("2nd choice").run()
    assert not at.exception
    errors = " ".join(element.value for element in at.error)
    assert "rank_limits.min_rank must not exceed rank_limits.max_rank" in errors
    state = at.session_state["ta"]
    assert state.config.rank_limits.min_rank == 4
    assert state.config.rank_limits.max_rank == 5


def test_dept_max_mode_and_balance_target_apply_on_rerun() -> None:
    at = _run_configure()
    assert at.selectbox(key="ta_cfg_dept_max_mode").value == "soft"
    assert at.selectbox(key="ta_cfg_balance_target").value == "topics"
    assert at.selectbox(key="ta_cfg_balance_target").disabled is True
    assert at.number_input(key="ta_cfg_dept_overflow_penalty").value == 6000

    at.selectbox(key="ta_cfg_dept_max_mode").set_value("hard").run()
    assert at.session_state["ta"].config.capacity.dept_max_mode == "hard"
    at.selectbox(key="ta_cfg_dept_max_mode").set_value("soft").run()
    at.number_input(key="ta_cfg_dept_overflow_penalty").set_value(300).run()
    at.slider(key="ta_cfg_epsilon").set_value(0.1).run()
    at.selectbox(key="ta_cfg_balance_target").set_value("coaches").run()
    assert not at.exception
    state = at.session_state["ta"]
    assert state.config.capacity.dept_max_mode == "soft"
    assert state.config.capacity.dept_overflow_penalty == 300
    assert state.config.solver.epsilon_suboptimal == 0.1
    assert state.config.solver.balance_target == "coaches"
    assert at.selectbox(key="ta_cfg_balance_target").disabled is False


def test_capacity_min_modes_render_with_defaults() -> None:
    at = _run_configure()
    assert not at.exception
    assert at.selectbox(key="ta_cfg_topic_min_mode").value == "soft"
    assert at.selectbox(key="ta_cfg_coach_min_mode").value == "soft"


def test_capacity_min_modes_apply_on_rerun() -> None:
    at = _run_configure()
    at.selectbox(key="ta_cfg_topic_min_mode").set_value("hard").run()
    at.selectbox(key="ta_cfg_coach_min_mode").set_value("hard").run()
    assert not at.exception
    state = at.session_state["ta"]
    assert state.config.capacity.topic_min_mode == "hard"
    assert state.config.capacity.coach_min_mode == "hard"


def test_capacity_penalties_render_with_defaults() -> None:
    at = _run_configure()
    assert not at.exception
    assert at.number_input(key="ta_cfg_topic_shortfall_penalty").value == 900
    assert at.number_input(key="ta_cfg_coach_shortfall_penalty").value == 800
    assert at.number_input(key="ta_cfg_target_deviation_penalty").value == 20


def test_capacity_penalties_apply_on_rerun() -> None:
    at = _run_configure()
    at.number_input(key="ta_cfg_topic_shortfall_penalty").set_value(450).run()
    at.number_input(key="ta_cfg_coach_shortfall_penalty").set_value(400).run()
    at.number_input(key="ta_cfg_target_deviation_penalty").set_value(30).run()
    assert not at.exception
    state = at.session_state["ta"]
    assert state.config.capacity.topic_shortfall_penalty == 450
    assert state.config.capacity.coach_shortfall_penalty == 400
    assert state.config.capacity.target_deviation_penalty == 30


def test_tier_rank_mode_renders_default_and_applies_on_rerun() -> None:
    at = _run_configure()
    assert not at.exception
    mode = at.selectbox(key="ta_cfg_tier_rank_mode")
    assert list(mode.options) == ["competition", "dense"]
    assert mode.value == "competition"
    assert mode.help is not None
    assert mode.help.startswith("How ranks are counted behind a tied group.")
    at.selectbox(key="ta_cfg_tier_rank_mode").set_value("dense").run()
    assert not at.exception
    assert at.session_state["ta"].config.costs.tier_rank_mode == "dense"


def _set_tiebreak_config(at: AppTest, value: bool) -> None:
    state = at.session_state["ta"]
    state.config = replace(
        state.config, costs=replace(state.config.costs, strict_preference_tiebreak=value)
    )


def test_strict_tiebreak_survives_a_render() -> None:
    at = _run_configure()
    _set_tiebreak_config(at, True)
    at.run()
    assert not at.exception
    assert at.session_state["ta"].config.costs.strict_preference_tiebreak is True
    assert at.checkbox(key="ta_cfg_strict_tiebreak").value is True
    at.run()
    assert at.session_state["ta"].config.costs.strict_preference_tiebreak is True


def test_strict_tiebreak_loaded_or_reset_config_is_shown() -> None:
    at = _run_configure()
    _set_tiebreak_config(at, True)
    at.run()
    assert at.checkbox(key="ta_cfg_strict_tiebreak").value is True
    at.button(key="ta_cfg_reset").click().run()
    assert not at.exception
    assert at.session_state["ta"].config.costs.strict_preference_tiebreak is False
    assert at.checkbox(key="ta_cfg_strict_tiebreak").value is False


def test_strict_tiebreak_checkbox_defaults_off_and_applies_on_rerun() -> None:
    at = _run_configure()
    assert not at.exception
    checkbox = at.checkbox(key="ta_cfg_strict_tiebreak")
    assert checkbox.label == "Break exact cost ties in favour of better-ranked choices"
    assert checkbox.value is False
    assert checkbox.help.startswith("When two placements cost exactly the same")
    at.checkbox(key="ta_cfg_strict_tiebreak").set_value(True).run()
    assert not at.exception
    assert at.session_state["ta"].config.costs.strict_preference_tiebreak is True
    at.checkbox(key="ta_cfg_strict_tiebreak").set_value(False).run()
    assert at.session_state["ta"].config.costs.strict_preference_tiebreak is False
