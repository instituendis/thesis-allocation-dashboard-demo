from __future__ import annotations

import csv
import dataclasses
import io

from thesis_allocation.engine.grid_search import GridCombo, GridRunResult, summarise
from thesis_allocation.io.grid_results import (
    FAIRNESS_CAVEAT_CLI,
    FAIRNESS_CAVEAT_PAGE,
    FAIRNESS_LABEL,
    GRID_CSV_FIELDS,
    RECOMMENDATIONS,
    costs_text,
    pareto_outcome_rows,
    result_row,
    results_csv_bytes,
)


def _result(sat: float, fair: float, *, error: str | None = None, first: int = 4) -> GridRunResult:
    return GridRunResult(
        combo=GridCombo(rank_costs=(0, 50, 60, 150, 200), unranked_cost=200),
        status="error" if error else "optimal",
        objective=None if error else 12.5,
        n_assigned=0 if error else 6,
        satisfaction_score=sat,
        fairness_score=fair,
        rank_counts={"1": first, "2": 1, "3": 1, "4": 0, "5": 0, "unranked": 0},
        solve_time_sec=0.0123,
        error=error,
        n_students=8,
    )


def test_costs_text_is_the_compact_cost_vector() -> None:
    assert costs_text(_result(0.9, 0.5).combo) == "0/50/60/150/200 · unranked 200"


def test_result_row_has_the_table_columns_in_order() -> None:
    row = result_row(_result(0.9123, 0.5, error=None))
    assert list(row) == list(GRID_CSV_FIELDS)
    assert row["avg satisfaction"] == 0.912
    assert row["first choices"] == 4
    assert row["first-choice share"] == 0.5
    assert row["top-3 share"] == 0.75
    assert row["topic balance"] is None
    assert row["error"] == ""


def test_csv_header_and_formula_neutral_error_cells() -> None:
    failed = _result(0.0, 0.0, error='=HYPERLINK("x")')
    body = results_csv_bytes([result_row(failed)], columns=GRID_CSV_FIELDS).decode("utf-8")
    rows = list(csv.reader(io.StringIO(body)))
    assert rows[0] == list(GRID_CSV_FIELDS)
    assert rows[1][-1] == '\'=HYPERLINK("x")'


def test_csv_without_columns_takes_the_first_row_and_empty_table_is_empty_bytes() -> None:
    row = result_row(_result(0.5, 0.5))
    assert results_csv_bytes([row]).decode("utf-8").splitlines()[0] == ",".join(GRID_CSV_FIELDS)
    assert results_csv_bytes([]) == b""
    header_only = results_csv_bytes([], columns=GRID_CSV_FIELDS).decode("utf-8")
    assert header_only == ",".join(GRID_CSV_FIELDS) + "\r\n"


def test_recommendation_labels_are_the_shared_pairing() -> None:
    assert [attr for attr, _ in RECOMMENDATIONS] == [
        "best_satisfaction",
        "best_fairness",
        "balanced",
    ]


def test_result_row_takes_the_share_denominator_from_the_report_when_missing() -> None:
    restored = dataclasses.replace(_result(0.5, 0.5), n_students=None)
    assert result_row(restored)["first-choice share"] is None
    assert result_row(restored, 16)["first-choice share"] == 0.25


def test_pareto_outcome_rows_list_settings_sharing_an_outcome_together() -> None:
    results = [
        _result(0.9, 0.6, first=5),
        _result(0.6, 0.9, first=3),
        _result(0.9, 0.6, first=5),
        _result(0.5, 0.5, first=2),
    ]
    rows = pareto_outcome_rows(summarise(results))
    assert [row["settings"] for row in rows] == [2, 1]
    assert rows[0]["costs"] == "; ".join([costs_text(results[0].combo)] * 2)
    assert (rows[0]["first choices"], rows[0]["fairness"]) == (5, 0.6)
    assert rows[0]["satisfaction"] == 0.9


def test_definitions_drop_the_noise_caveat_and_name_the_new_scores() -> None:
    for text in (FAIRNESS_CAVEAT_PAGE, FAIRNESS_CAVEAT_CLI):
        assert "noise" not in text
        assert "Gini of student costs" not in text
        assert "Atkinson" in text
        assert "first choices" in text
    assert "counting the worse-off most (Atkinson, ε = 5)" in FAIRNESS_LABEL
