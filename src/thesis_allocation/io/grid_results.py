from __future__ import annotations

import csv
import io
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from thesis_allocation.engine.grid_search import GridCombo, GridRunResult, GridSearchReport

RECOMMENDATIONS: tuple[tuple[str, str], ...] = (
    ("best_satisfaction", "Most first choices"),
    ("best_fairness", "Fairest"),
    ("balanced", "Balanced (best worse-of-two on the front)"),
)

GRID_CSV_FIELDS: tuple[str, ...] = (
    "rank1",
    "rank2",
    "rank3",
    "rank4",
    "rank5",
    "unranked",
    "status",
    "assigned",
    "first choices",
    "first-choice share",
    "fairness",
    "avg satisfaction",
    "top-3 share",
    "topic balance",
    "objective",
    "seconds",
    "error",
)

FIRST_CHOICES_LABEL = "First choices: students placed on their 1st choice"
FAIRNESS_LABEL = (
    "Fairness: the satisfaction every student would need to get for an "
    "allocation this good, counting the worse-off most (Atkinson, ε = 5)"
)
RANK_SCALE_TEXT = (
    "A student's satisfaction is 1.0 for their 1st choice, 0.8 for the 2nd, "
    "0.6, 0.4 and 0.2 for the 3rd to 5th (a later choice also 0.2), 0.1 off "
    "their list and 0.05 when left unplaced"
)

FAIRNESS_CAVEAT_PAGE = (
    "Every combo is scored on the same fixed rank scale, whatever costs it "
    "was solved with, and every student counts. " + RANK_SCALE_TEXT + ". "
    "The Pareto front plots first choices against fairness. "
    + FAIRNESS_LABEL
    + ". Average satisfaction, top-3 share and topic balance (1 − Gini of "
    "each bounded topic's share of seats filled) are table columns only. The "
    "front keeps the outcomes no other outcome matches on both axes and beats "
    "on one; settings with the same outcome are listed together."
)

FAIRNESS_CAVEAT_CLI = (
    "Front axes: first choices and fairness = Atkinson EDE (ε = 5) of student "
    "satisfaction u (1st 1.0, 2nd 0.8 … 5th 0.2, off-list 0.1, unplaced 0.05; "
    "all students counted). The satisfaction column is mean(u)."
)

LEGACY_NOTE = (
    "This sweep was saved by an older version and scored with the old "
    "definitions (mean rank weight of the placed students; evenness of raw "
    "topic loads). Its first-choice counts still hold; its satisfaction and "
    "fairness are not comparable with a new sweep: run it again to score it "
    "on the current definitions."
)


def costs_text(combo: GridCombo) -> str:
    costs = "/".join(str(cost) for cost in combo.rank_costs)
    return f"{costs} · unranked {combo.unranked_cost}"


def _rounded(value: float | None) -> float | None:
    return round(value, 3) if value is not None else None


def result_row(result: GridRunResult, n_students: int | None = None) -> dict[str, object]:
    row: dict[str, object] = {
        f"rank{i}": cost for i, cost in enumerate(result.combo.rank_costs, start=1)
    }
    row["unranked"] = result.combo.unranked_cost
    row["status"] = result.status
    row["assigned"] = result.n_assigned
    row["first choices"] = result.first_choices
    row["first-choice share"] = _rounded(result.first_choice_share(n_students))
    row["fairness"] = round(result.fairness_score, 3)
    row["avg satisfaction"] = round(result.satisfaction_score, 3)
    row["top-3 share"] = _rounded(result.top3_share(n_students))
    balance = result.topic_balance_score
    row["topic balance"] = round(balance, 3) if balance is not None else None
    row["objective"] = result.objective
    row["seconds"] = round(result.solve_time_sec, 2)
    row["error"] = result.error or ""
    return row


def pareto_outcome_rows(report: GridSearchReport) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    n_students = report.n_students
    for position, group in enumerate(report.frontier_outcomes(), start=1):
        first = report.results[group[0]]
        balance = first.topic_balance_score
        rows.append(
            {
                "#": position,
                "settings": len(group),
                "first choices": first.first_choices,
                "first-choice share": _rounded(first.first_choice_share(n_students)),
                "fairness": round(first.fairness_score, 3),
                "satisfaction": round(first.satisfaction_score, 3),
                "top-3 share": _rounded(first.top3_share(n_students)),
                "topic balance": _rounded(balance),
                "costs": "; ".join(costs_text(report.results[i].combo) for i in group),
            }
        )
    return rows


def results_csv_bytes(
    rows: Sequence[Mapping[str, object]], columns: Sequence[str] | None = None
) -> bytes:
    if columns is not None:
        header: list[str] = list(columns)
    elif rows:
        header = list(rows[0].keys())
    else:
        return b""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    from thesis_allocation.io.ods import neutralise_formula

    for row in rows:
        writer.writerow(
            [
                neutralise_formula(cell) if isinstance(cell, str) else cell
                for cell in (row[column] for column in header)
            ]
        )
    return buffer.getvalue().encode("utf-8")
