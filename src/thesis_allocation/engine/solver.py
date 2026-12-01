from __future__ import annotations

import contextlib
import math
import os
import re
import tempfile
import time
from decimal import Decimal
from pathlib import Path

import pulp

from thesis_allocation.engine.config import AllocationConfig
from thesis_allocation.engine.costs import compute_costs
from thesis_allocation.engine.entities import Coach, Department, Student, Topic
from thesis_allocation.engine.fills import compute_fills
from thesis_allocation.engine.results import SolverResult
from thesis_allocation.engine.solver_common import (
    INFEASIBLE_REASON,
    NO_ADMISSIBLE_REASON,
    NOT_ASSIGNED_REASON,
    _expr_value,
)
from thesis_allocation.engine.solver_model import (
    _build_model,
    _extract_assignments,
    _rank_admissible,
)
from thesis_allocation.engine.solver_phase2 import (
    _balance_groups,
    _solve_epsilon_phase2,
    _solve_leximin_phase2,
)

_CBC_TOTAL_TIME = re.compile(
    r"Total time \(CPU seconds\):\s*([0-9.]+)\s*\(Wallclock seconds\):\s*([0-9.]+)"
)


_CBC_LIMIT_SHARE = 0.5


def _cbc_status(model: pulp.LpProblem, pulp_status: int, *, hit_limit: bool = False) -> str:
    if pulp_status == pulp.LpStatusInfeasible:
        if hit_limit and model.sol_status != pulp.LpSolutionInfeasible:
            return "time_limit"
        return "infeasible"
    if pulp_status == pulp.LpStatusOptimal and model.sol_status == pulp.LpSolutionOptimal:
        return "optimal"
    return "time_limit"


def epsilon_cost_bound(optimum: float, epsilon: float) -> int:
    opt = Decimal(repr(round(optimum, 6)))
    return math.floor(opt + Decimal(repr(epsilon)) * abs(opt))


def _cbc_seconds(log_path: str) -> float | None:
    try:
        text = Path(log_path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    totals = _CBC_TOTAL_TIME.findall(text)
    if not totals:
        return None
    try:
        return max(float(value) for value in totals[-1])
    except ValueError:
        return None


def _used_time_limit(time_limit_sec: float, elapsed: float, cbc_seconds: float | None) -> bool:
    used = elapsed if cbc_seconds is None else cbc_seconds
    return used >= _CBC_LIMIT_SHARE * time_limit_sec


def _cbc_solve(model: pulp.LpProblem, time_limit_sec: float) -> str:
    handle, log_path = tempfile.mkstemp(prefix="thesis-allocation-cbc-", suffix=".log")
    os.close(handle)
    started = time.perf_counter()
    try:
        pulp_status = model.solve(
            pulp.PULP_CBC_CMD(msg=0, timeLimit=time_limit_sec, logPath=log_path)
        )
        elapsed = time.perf_counter() - started
        cbc_seconds = _cbc_seconds(log_path)
    finally:
        with contextlib.suppress(OSError):
            os.unlink(log_path)
    hit_limit = _used_time_limit(time_limit_sec, elapsed, cbc_seconds)
    return _cbc_status(model, pulp_status, hit_limit=hit_limit)


def solve_allocation(
    students: list[Student],
    topics: list[Topic],
    coaches: list[Coach],
    departments: list[Department],
    cfg: AllocationConfig,
) -> SolverResult:
    started = time.perf_counter()
    deadline = started + cfg.solver.time_limit_sec
    topics_by_id = {t.topic_id: t for t in topics}

    costs: dict[str, dict[str, int]] = {}
    unassigned: list[tuple[str, str]] = []
    modelled: list[Student] = []
    broken_forced: list[tuple[str, str, str]] = []
    mode = cfg.costs.tier_rank_mode
    for student in students:
        forced = student.forced_topic
        if forced is not None and (
            forced not in topics_by_id or forced in set(student.banned_topics)
        ):
            broken_forced.append((student.student_id, forced, "is banned or unknown"))
            continue
        student_costs = {
            topic_id: cost
            for topic_id, cost in compute_costs(student, topics_by_id, cfg.costs).items()
            if _rank_admissible(student, topic_id, cfg.costs.allow_unranked, cfg.rank_limits, mode)
        }
        if forced is not None and forced not in student_costs:
            broken_forced.append((student.student_id, forced, "is outside the rank limits"))
            continue
        if not student_costs:
            unassigned.append((student.student_id, NO_ADMISSIBLE_REASON))
            continue
        costs[student.student_id] = student_costs
        modelled.append(student)

    if broken_forced:
        broken_ids = {sid for sid, _, _ in broken_forced}
        unassigned = [(sid, f"forced topic '{tid}' {reason}") for sid, tid, reason in broken_forced]
        unassigned.extend(
            (s.student_id, INFEASIBLE_REASON) for s in students if s.student_id not in broken_ids
        )
        return SolverResult(
            assignments=[],
            unassigned=unassigned,
            status="infeasible",
            objective=None,
            solve_time_sec=time.perf_counter() - started,
            diagnostics=compute_fills(topics, coaches, departments, []),
            epsilon_phase2=False,
            leximin_applied=False,
            leximin_passes=0,
        )

    built = _build_model(modelled, costs, topics, coaches, departments, cfg)
    model = built.problem
    x = built.x
    z = built.z
    topic_overflow = built.topic_overflow
    coach_overflow = built.coach_overflow
    slack_families = built.slack_families
    cost_expr = built.cost_expr
    status = _cbc_solve(model, cfg.solver.time_limit_sec)

    if status == "infeasible":
        unassigned.extend((s.student_id, INFEASIBLE_REASON) for s in modelled)
        return SolverResult(
            assignments=[],
            unassigned=unassigned,
            status="infeasible",
            objective=None,
            solve_time_sec=time.perf_counter() - started,
            diagnostics=compute_fills(topics, coaches, departments, []),
            epsilon_phase2=False,
            leximin_applied=False,
            leximin_passes=0,
        )

    if status == "time_limit" and model.sol_status not in (
        pulp.LpSolutionIntegerFeasible,
        pulp.LpSolutionOptimal,
    ):
        unassigned.extend((s.student_id, NOT_ASSIGNED_REASON) for s in modelled)
        return SolverResult(
            assignments=[],
            unassigned=unassigned,
            status="time_limit",
            objective=None,
            solve_time_sec=time.perf_counter() - started,
            diagnostics=compute_fills(topics, coaches, departments, []),
            epsilon_phase2=False,
            leximin_applied=False,
            leximin_passes=0,
        )

    epsilon = cfg.solver.epsilon_suboptimal
    epsilon_phase2 = False
    phase1_objective: float | None = None
    slack_registry = [
        *(var for _, vars_ in slack_families for var in vars_),
        *z.values(),
    ]
    if status == "optimal":
        phase1_objective = _expr_value(cost_expr)
    epsilon_ran = False
    if status == "optimal" and modelled and epsilon is not None and epsilon > 0:
        epsilon_ran = True
        if phase1_objective is not None:
            cost_bound = epsilon_cost_bound(phase1_objective, epsilon)
            epsilon_phase2 = _solve_epsilon_phase2(
                model=model,
                x=x,
                slacks=slack_registry,
                cost_expr=cost_expr,
                cost_bound=cost_bound,
                groups=_balance_groups(
                    cfg.solver.balance_target,
                    x,
                    topics,
                    coaches,
                    departments,
                    n_students=len(modelled),
                    z=z,
                ),
                deadline=deadline,
                tiebreak_objective=built.tiebreak_objective,
            )

    leximin_applied = False
    leximin_passes = 0
    if (
        status == "optimal"
        and modelled
        and cfg.solver.leximin_phase2
        and not epsilon_ran
        and phase1_objective is not None
    ):
        leximin_applied, leximin_passes = _solve_leximin_phase2(
            model=model,
            x=x,
            slacks=slack_registry,
            cost_expr=cost_expr,
            cost_bound=phase1_objective,
            student_costs=costs,
            deadline=deadline,
            tiebreak_objective=built.tiebreak_objective,
        )

    assignments, lost = _extract_assignments(
        modelled, costs, x, z, topic_overflow, coach_overflow, topics_by_id, cfg
    )
    unassigned.extend(lost)

    if epsilon_phase2 or leximin_applied:
        raw_objective = _expr_value(cost_expr)
    elif phase1_objective is not None:
        raw_objective = phase1_objective
    else:
        raw_objective = _expr_value(cost_expr)
    objective = float(raw_objective) if raw_objective is not None else None

    return SolverResult(
        assignments=assignments,
        unassigned=unassigned,
        status=status,
        objective=objective,
        solve_time_sec=time.perf_counter() - started,
        diagnostics=compute_fills(topics, coaches, departments, assignments),
        epsilon_phase2=epsilon_phase2,
        leximin_applied=leximin_applied,
        leximin_passes=leximin_passes,
    )
