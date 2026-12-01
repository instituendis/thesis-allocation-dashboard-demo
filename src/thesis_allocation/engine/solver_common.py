from __future__ import annotations

import pulp

INFEASIBLE_REASON = "infeasible model"
NO_ADMISSIBLE_REASON = "no admissible topics"
NOT_ASSIGNED_REASON = "not assigned (time limit)"


def _var_value(var: pulp.LpVariable) -> float:
    value = var.value()
    return 0.0 if value is None else value


def _expr_value(expr: pulp.LpAffineExpression) -> float | None:
    value = pulp.value(expr)
    if value is None and not any(expr.values()):
        return float(expr.constant)
    return value
