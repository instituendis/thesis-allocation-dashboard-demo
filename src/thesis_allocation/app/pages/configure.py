from __future__ import annotations

import json

import streamlit as st

from thesis_allocation.app import session as sess
from thesis_allocation.engine.config import (
    BALANCE_TARGETS,
    MAX_MODES,
    MIN_MODES,
    TIE_COST_POLICIES,
    TIER_RANK_MODES,
    AllocationConfig,
)

_RANK_OPTIONS = ("—", "1st choice", "2nd choice", "3rd choice", "4th choice", "5th choice")


def _rank_label(rank: int | None) -> str:
    return _RANK_OPTIONS[0] if rank is None else _RANK_OPTIONS[rank]


def _rank_value(label: str) -> int | None:
    return None if label == _RANK_OPTIONS[0] else _RANK_OPTIONS.index(label)


state = sess.get_state()

st.title("⚙️ Configure")
st.caption(
    "Costs, capacity policy and solver settings for the next allocation run. "
    "This configuration is exactly what **Allocate** uses."
)

st.subheader("Preference costs")
st.caption(
    "Cost per preference rank (rank 1 = best); unranked fallback cost applies "
    "when a student is assigned off their list."
)
rank_cols = st.columns(len(state.config.costs.rank_costs))
rank_values = []
for i, (col, cost) in enumerate(zip(rank_cols, state.config.costs.rank_costs, strict=True)):
    with col:
        rank_values.append(
            int(
                st.number_input(
                    f"Rank {i + 1}", min_value=0, step=1, value=int(cost), key=f"ta_cfg_rank_{i}"
                )
            )
        )
unranked_cost = int(
    st.number_input(
        "Unranked cost",
        min_value=0,
        step=1,
        value=int(state.config.costs.unranked_cost),
        help="Cost of assigning a student to a topic they did not rank.",
    )
)
allow_unranked = st.checkbox(
    "Allow unranked topics",
    value=state.config.costs.allow_unranked,
    help="When off, students can only be assigned to topics they ranked",
    key="ta_cfg_allow_unranked",
)
tie_options = list(TIE_COST_POLICIES)
tie_cost = st.selectbox(
    "Tied topics cost",
    tie_options,
    index=tie_options.index(state.config.costs.tie_cost),
    help="When a student marks topics as equally good (tier columns in the exported "
    "workbook), a tied group costs the best, average or worst of the rank slots it spans.",
    key="ta_cfg_tie_cost",
)
mode_options = list(TIER_RANK_MODES)
tier_rank_mode = st.selectbox(
    "Tier rank mode",
    mode_options,
    index=mode_options.index(state.config.costs.tier_rank_mode),
    help="How ranks are counted behind a tied group. Competition: tiers "
    "(1, 1, 2) give ranks (1, 1, 3), so the topic after a tie keeps its slot and cost. "
    "Dense: ranks (1, 1, 2) — the topic after a tie becomes much cheaper; rank limits, "
    "satisfaction ceilings and rank distributions all follow the mode.",
    key="ta_cfg_tier_rank_mode",
)
_TIEBREAK_KEY = "ta_cfg_strict_tiebreak"
_TIEBREAK_APPLIED = "ta_cfg_strict_tiebreak_applied"
tiebreak_now = state.config.costs.strict_preference_tiebreak
if (
    _TIEBREAK_KEY not in st.session_state
    or st.session_state.get(_TIEBREAK_APPLIED, tiebreak_now) != tiebreak_now
):
    st.session_state[_TIEBREAK_KEY] = tiebreak_now
strict_tiebreak = st.checkbox(
    "Break exact cost ties in favour of better-ranked choices",
    help="When two placements cost exactly the same, prefer the one that gives students "
    "their better-ranked topics (a first choice over a second). It only decides between "
    "placements that already cost the same.",
    key=_TIEBREAK_KEY,
)

st.subheader("Capacity policy")
c1, c2 = st.columns(2)
allow_topic = c1.checkbox(
    "Allow topic overflow",
    value=state.config.capacity.allow_topic_overflow,
    help="Exceed a topic's capacity at a penalty when needed.",
)
allow_coach = c2.checkbox(
    "Allow coach overflow",
    value=state.config.capacity.allow_coach_overflow,
    help="Exceed a coach's total capacity at a penalty when needed.",
)
min_mode_options = list(MIN_MODES)
max_mode_options = list(MAX_MODES)
dept_mode = st.selectbox(
    "Department minimum mode",
    min_mode_options,
    index=min_mode_options.index(state.config.capacity.dept_min_mode),
    help="Soft: shortfall allowed at a penalty. Hard: constraint "
    "must hold (can make the model infeasible).",
)
t1, c1m = st.columns(2)
topic_min_mode = t1.selectbox(
    "Topic minimum mode",
    min_mode_options,
    key="ta_cfg_topic_min_mode",
    index=min_mode_options.index(state.config.capacity.topic_min_mode),
    help="Soft: topic minimum shortfall allowed at a penalty. Hard: constraint must hold.",
)
coach_min_mode = c1m.selectbox(
    "Coach minimum mode",
    min_mode_options,
    key="ta_cfg_coach_min_mode",
    index=min_mode_options.index(state.config.capacity.coach_min_mode),
    help="Soft: coach minimum shortfall allowed at a penalty. Hard: constraint must hold.",
)
e1, e2 = st.columns(2)
enforce_max = e1.checkbox(
    "Enforce department maximum",
    value=state.config.capacity.enforce_dept_max,
    help="Cap each department at its desired maximum (hard, or soft at a penalty).",
)
dept_max_mode = e2.selectbox(
    "Department maximum mode",
    max_mode_options,
    index=max_mode_options.index(state.config.capacity.dept_max_mode),
    help="Only used while the maximum is enforced. Soft (default): students above the "
    "maximum are allowed at the department overflow penalty, which by default is "
    "higher than any preference cost, so the maximum holds whenever keeping it costs "
    "less than the penalty. Hard: "
    "a strict cap; a cohort the maxima cannot hold makes the run infeasible.",
    key="ta_cfg_dept_max_mode",
)

p1, p2, p3, p4 = st.columns(4)
shortfall_penalty = int(
    p1.number_input(
        "Dept shortfall penalty",
        min_value=0,
        step=100,
        value=int(state.config.capacity.dept_shortfall_penalty),
    )
)
dept_overflow_penalty = int(
    p2.number_input(
        "Dept overflow penalty",
        min_value=0,
        step=100,
        value=int(state.config.capacity.dept_overflow_penalty),
        help="Per student above an enforced soft department maximum.",
        key="ta_cfg_dept_overflow_penalty",
    )
)
topic_penalty = int(
    p3.number_input(
        "Topic overflow penalty",
        min_value=0,
        step=100,
        value=int(state.config.capacity.topic_overflow_penalty),
    )
)
coach_penalty = int(
    p4.number_input(
        "Coach overflow penalty",
        min_value=0,
        step=100,
        value=int(state.config.capacity.coach_overflow_penalty),
    )
)
q1, q2, q3 = st.columns(3)
topic_shortfall_penalty = int(
    q1.number_input(
        "Topic shortfall penalty",
        min_value=0,
        step=100,
        value=int(state.config.capacity.topic_shortfall_penalty),
        key="ta_cfg_topic_shortfall_penalty",
        help="Penalty per missing student under a topic's minimum (soft mode).",
    )
)
coach_shortfall_penalty = int(
    q2.number_input(
        "Coach shortfall penalty",
        min_value=0,
        step=100,
        value=int(state.config.capacity.coach_shortfall_penalty),
        key="ta_cfg_coach_shortfall_penalty",
        help="Penalty per missing student under a coach's minimum (soft mode).",
    )
)
target_deviation_penalty = int(
    q3.number_input(
        "Target deviation penalty",
        min_value=0,
        step=10,
        value=int(state.config.capacity.target_deviation_penalty),
        key="ta_cfg_target_deviation_penalty",
        help="Penalty per student of |assigned - target| for topics, coaches and "
        "departments; keep below the shortfall/overflow penalties.",
    )
)

st.subheader("Rank limits")
st.caption(
    "Hard constraints: students may only be assigned topics at an admissible preference rank."
)
min_rank = _rank_value(
    st.selectbox(
        "Minimum acceptable rank",
        _RANK_OPTIONS,
        index=_RANK_OPTIONS.index(_rank_label(state.config.rank_limits.min_rank)),
        help="Lowest preference position that may receive an assignment.",
        key="ta_cfg_min_rank",
    )
)
max_rank = _rank_value(
    st.selectbox(
        "Maximum acceptable rank",
        _RANK_OPTIONS,
        index=_RANK_OPTIONS.index(_rank_label(state.config.rank_limits.max_rank)),
        help="Highest preference position that may receive an assignment.",
        key="ta_cfg_max_rank",
    )
)
excluded_labels = st.multiselect(
    "Excluded ranks",
    list(_RANK_OPTIONS[1:]),
    default=[_rank_label(rank) for rank in state.config.rank_limits.excluded],
    help="Preference positions that may never receive an assignment.",
    key="ta_cfg_excluded",
)
excluded = tuple(sorted(_rank_value(label) for label in excluded_labels))

st.subheader("Solver")
time_limit = int(
    st.number_input(
        "Time limit (seconds)",
        min_value=1,
        step=5,
        value=int(state.config.solver.time_limit_sec),
        help="The solver's time limit: one deadline for every solve of a run, checked "
        "between solves. Building the model and passing it to the solver are not "
        "counted; they grow with students × topics, so a large cohort takes longer "
        "than the limit.",
    )
)
epsilon_raw = st.slider(
    "Epsilon suboptimal",
    min_value=0.0,
    max_value=0.5,
    step=0.05,
    value=float(state.config.solver.epsilon_suboptimal or 0.0),
    format="%.2f",
    help="Allow the solver to trade up to this much extra objective (preference "
    "costs plus capacity penalties, relative to the optimum) for better load "
    "balance (two-phase solve).",
    key="ta_cfg_epsilon",
)
epsilon = None if epsilon_raw == 0.0 else round(epsilon_raw, 2)
if epsilon is None:
    st.caption("Off (exact optimum)")
balance_target = st.selectbox(
    "Balance target (phase 2)",
    list(BALANCE_TARGETS),
    index=list(BALANCE_TARGETS).index(state.config.solver.balance_target),
    help="What the epsilon phase spreads evenly: topic fills, coach loads in proportion "
    "to each coach's capacity, or department loads in proportion to their seats.",
    key="ta_cfg_balance_target",
    disabled=epsilon is None,
)
leximin = st.checkbox(
    "Leximin (worst-off first)",
    value=state.config.solver.leximin_phase2,
    help="Alternative second phase: among the allocations with the optimal objective "
    "and no higher total student cost, pick the one that is kindest to the "
    "worst-off: first as few students as possible at the highest cost, then at "
    "the next highest, and so on (one solver pass per cost level). Cannot be "
    "combined with the epsilon balance phase.",
    key="ta_cfg_leximin",
    disabled=epsilon is not None,
)

candidate: AllocationConfig | None = None
config_errors: list[str] = []
try:
    candidate = AllocationConfig.from_dict(
        {
            "costs": {
                "rank_costs": rank_values,
                "unranked_cost": unranked_cost,
                "allow_unranked": allow_unranked,
                "tie_cost": tie_cost,
                "tier_rank_mode": tier_rank_mode,
                "strict_preference_tiebreak": strict_tiebreak,
            },
            "capacity": {
                "allow_topic_overflow": allow_topic,
                "allow_coach_overflow": allow_coach,
                "dept_min_mode": dept_mode,
                "topic_min_mode": topic_min_mode,
                "coach_min_mode": coach_min_mode,
                "enforce_dept_max": enforce_max,
                "dept_max_mode": dept_max_mode,
                "dept_shortfall_penalty": shortfall_penalty,
                "dept_overflow_penalty": dept_overflow_penalty,
                "topic_overflow_penalty": topic_penalty,
                "coach_overflow_penalty": coach_penalty,
                "topic_shortfall_penalty": topic_shortfall_penalty,
                "coach_shortfall_penalty": coach_shortfall_penalty,
                "target_deviation_penalty": target_deviation_penalty,
            },
            "solver": {
                "time_limit_sec": time_limit,
                "epsilon_suboptimal": epsilon,
                "balance_target": balance_target,
                "leximin_phase2": leximin,
            },
            "rank_limits": {"min_rank": min_rank, "max_rank": max_rank, "excluded": excluded},
        }
    )
except ValueError as exc:
    config_errors = str(exc).removeprefix("invalid config: ").split("; ")

if config_errors:
    for error in config_errors:
        st.error(f"Config: {error}")
    st.error("Fix the values above; the invalid configuration is not applied.")
elif candidate is not None:
    state.config = candidate
st.session_state[_TIEBREAK_APPLIED] = state.config.costs.strict_preference_tiebreak

st.subheader("Manage")
reset_col, save_col, load_col = st.columns(3)

with reset_col:
    if st.button("↩️ Reset to defaults", key="ta_cfg_reset"):
        state.config = AllocationConfig.default()
        sess.flash("Configuration reset to defaults.", "success")
        st.rerun()

with save_col:
    st.download_button(
        "⬇️ Save config (JSON)",
        data=json.dumps(state.config.to_dict(), indent=2).encode("utf-8"),
        file_name="allocation_config.json",
        mime="application/json",
        key="ta_cfg_download",
    )

with load_col:
    config_file = st.file_uploader("⬆️ Load config (JSON)", type=["json"], key="ta_cfg_upload")
    if config_file is not None:
        try:
            loaded = AllocationConfig.from_dict(json.loads(config_file.getvalue()))
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            st.error(f"Could not load config: {exc}")
        else:
            state.config = loaded
            sess.flash(f"Configuration loaded from {config_file.name}.", "success")
            st.rerun()

with st.expander("Effective configuration (JSON)", expanded=False):
    st.json(state.config.to_dict())
