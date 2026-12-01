from __future__ import annotations

import time
from dataclasses import dataclass

import pulp

from thesis_allocation.engine.entities import Coach, Department, Topic, is_unconstrained
from thesis_allocation.engine.solver_common import _expr_value, _var_value
from thesis_allocation.engine.solver_model import _coach_load_vars

_PIN_TOL = 1e-6

_MIN_SOLVE_SEC = 0.5


def _seconds_left(deadline: float) -> float:
    return max(0.0, deadline - time.perf_counter())


def _solve_cbc(model: pulp.LpProblem, time_limit_sec: float) -> str:
    from thesis_allocation.engine import solver

    return solver._cbc_solve(model, time_limit_sec)


def _balance_groups(
    target: str,
    x: dict[tuple[str, str], pulp.LpVariable],
    topics: list[Topic],
    coaches: list[Coach],
    departments: list[Department],
    *,
    n_students: int,
    z: dict[tuple[str, str, str], pulp.LpVariable] | None = None,
) -> list[tuple[str, list[pulp.LpVariable], float]]:
    z = z or {}
    x_by_topic: dict[str, list[pulp.LpVariable]] = {}
    for (_, tid), var in x.items():
        x_by_topic.setdefault(tid, []).append(var)

    if target == "coaches":
        constrained = [c for c in coaches if not is_unconstrained(c.capacity)]
        total = sum(c.capacity for c in constrained)
        targeted = [c for c in coaches if c.target is not None]
        if total <= 0 and not targeted:
            return []
        targeted_ids = {c.coach_id for c in targeted}
        load_vars = _coach_load_vars(x_by_topic, z, topics, coaches)
        groups = []
        for coach in sorted(targeted, key=lambda c: c.coach_id):
            variables = load_vars.get(coach.coach_id, [])
            if variables:
                groups.append((coach.coach_id, variables, float(coach.target)))
        for coach in sorted(constrained, key=lambda c: c.coach_id):
            if coach.coach_id in targeted_ids or total <= 0:
                continue
            variables = load_vars.get(coach.coach_id, [])
            if variables:
                groups.append((coach.coach_id, variables, coach.capacity * n_students / total))
        return groups

    if target == "departments":
        capacity_of = {
            d.department_id: sum(t.capacity for t in topics if t.department_id == d.department_id)
            for d in departments
        }
        total = sum(capacity_of.values())
        if total <= 0:
            return []
        groups = []
        for dept in sorted(departments, key=lambda d: d.department_id):
            variables = [
                var
                for t in topics
                if t.department_id == dept.department_id
                for var in x_by_topic.get(t.topic_id, [])
            ]
            if variables:
                derived = capacity_of[dept.department_id] * n_students / total
                load_target = float(dept.target) if dept.target is not None else derived
                groups.append((dept.department_id, variables, load_target))
        return groups

    topic_ids = sorted(x_by_topic)
    mean = n_students / len(topic_ids) if topic_ids else 0.0
    target_of = {t.topic_id: t.target for t in topics}
    return [
        (tid, x_by_topic[tid], float(target_of[tid]) if target_of[tid] is not None else mean)
        for tid in topic_ids
    ]


@dataclass(frozen=True)
class _Phase1Snapshot:
    x: dict[tuple[str, str], float]
    slacks: list[float]

    @classmethod
    def capture(
        cls, x: dict[tuple[str, str], pulp.LpVariable], slacks: list[pulp.LpVariable]
    ) -> _Phase1Snapshot:
        return cls(
            x={key: _var_value(var) for key, var in x.items()},
            slacks=[_var_value(var) for var in slacks],
        )

    def restore(
        self, x: dict[tuple[str, str], pulp.LpVariable], slacks: list[pulp.LpVariable]
    ) -> None:
        for key, var in x.items():
            var.varValue = self.x[key]
        for var, value in zip(slacks, self.slacks, strict=True):
            var.varValue = value


def _apply_tiebreak(
    model: pulp.LpProblem,
    x: dict[tuple[str, str], pulp.LpVariable],
    slacks: list[pulp.LpVariable],
    phase_objective: pulp.LpAffineExpression,
    tiebreak_objective: pulp.LpAffineExpression | None,
    deadline: float,
    name: str,
) -> None:
    if tiebreak_objective is None:
        return
    reached = _expr_value(phase_objective)
    left = _seconds_left(deadline)
    if reached is None or left < _MIN_SOLVE_SEC:
        return
    phase = _Phase1Snapshot.capture(x, slacks)
    model += (phase_objective <= reached + _PIN_TOL, name)
    model.setObjective(tiebreak_objective)
    if _solve_cbc(model, left) != "optimal":
        phase.restore(x, slacks)


def _solve_epsilon_phase2(
    model: pulp.LpProblem,
    x: dict[tuple[str, str], pulp.LpVariable],
    slacks: list[pulp.LpVariable],
    cost_expr: pulp.LpAffineExpression,
    cost_bound: int,
    groups: list[tuple[str, list[pulp.LpVariable], float]],
    deadline: float,
    tiebreak_objective: pulp.LpAffineExpression | None = None,
) -> bool:
    if not groups or _seconds_left(deadline) < _MIN_SOLVE_SEC:
        return False
    phase1 = _Phase1Snapshot.capture(x, slacks)

    model += (cost_expr <= cost_bound, "epsilon_cost_bound")

    deviations: list[pulp.LpVariable] = []
    for j, (_gid, variables, target) in enumerate(groups):
        load = pulp.lpSum(variables)
        dev = pulp.LpVariable(f"eps_dev__{j}", lowBound=0, cat="Continuous")
        model += (dev >= load - target, f"eps_dev_high__{j}")
        model += (dev >= target - load, f"eps_dev_low__{j}")
        deviations.append(dev)
    balance = pulp.lpSum(deviations)
    model.setObjective(balance)

    phase2_status = _solve_cbc(model, _seconds_left(deadline))
    phase2_cost = _expr_value(cost_expr)
    if phase2_status == "optimal" and phase2_cost is not None and phase2_cost <= cost_bound + 1e-6:
        _apply_tiebreak(
            model, x, slacks, balance, tiebreak_objective, deadline, "epsilon_balance_pin"
        )
        return True

    phase1.restore(x, slacks)
    return False


def _solve_leximin_phase2(
    model: pulp.LpProblem,
    x: dict[tuple[str, str], pulp.LpVariable],
    slacks: list[pulp.LpVariable],
    cost_expr: pulp.LpAffineExpression,
    cost_bound: float,
    student_costs: dict[str, dict[str, int]],
    deadline: float,
    tiebreak_objective: pulp.LpAffineExpression | None = None,
) -> tuple[bool, int]:
    if not x:
        return True, 0
    phase1 = _Phase1Snapshot.capture(x, slacks)

    def phase1_cost(sid: str) -> int:
        return sum(
            cost for tid, cost in student_costs[sid].items() if round(phase1.x[(sid, tid)]) == 1
        )

    sids = sorted({sid for sid, _ in x})
    phase1_costs = {sid: phase1_cost(sid) for sid in sids}
    ceiling = max(phase1_costs.values())
    levels = sorted({student_costs[sid][tid] for sid, tid in x}, reverse=True)

    preference_total = pulp.lpSum(student_costs[sid][tid] * var for (sid, tid), var in x.items())
    model += (cost_expr <= cost_bound, "leximin_cost_bound")
    model += (
        preference_total <= sum(phase1_costs.values()) + _PIN_TOL,
        "leximin_preference_bound",
    )
    above_ceiling = [var for (sid, tid), var in x.items() if student_costs[sid][tid] > ceiling]
    if above_ceiling:
        model += (pulp.lpSum(above_ceiling) <= 0, "leximin_above_ceiling")

    passes = 0
    improved = False
    for k, level in enumerate(lvl for lvl in levels[:-1] if lvl <= ceiling):
        at_or_above = pulp.lpSum(
            var for (sid, tid), var in x.items() if student_costs[sid][tid] >= level
        )
        left = _seconds_left(deadline)
        if left < _MIN_SOLVE_SEC:
            phase1.restore(x, slacks)
            return False, 0
        model.setObjective(at_or_above)
        passes += 1
        if _solve_cbc(model, left) != "optimal":
            phase1.restore(x, slacks)
            return False, 0
        count = round(_expr_value(at_or_above) or 0.0)
        before = sum(1 for cost in phase1_costs.values() if cost >= level)
        if not improved and count < before:
            improved = True
        model += (at_or_above <= count, f"leximin_level__{k}")

    if not improved:
        phase1.restore(x, slacks)
        return True, passes
    _apply_tiebreak(
        model, x, slacks, cost_expr, tiebreak_objective, deadline, "leximin_tiebreak_pin"
    )
    return True, passes
