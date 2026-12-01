from __future__ import annotations

import dataclasses
from typing import Any

from thesis_allocation.app.session import (
    PageState,
)
from thesis_allocation.engine.grid_search import (
    GridCombo,
    GridRunResult,
    GridScale,
    GridSearchReport,
)


def _grid_combo_obj(combo: GridCombo) -> dict[str, Any]:
    return {"rank_costs": list(combo.rank_costs), "unranked_cost": combo.unranked_cost}


def _grid_result_obj(result: GridRunResult) -> dict[str, Any]:
    obj = dataclasses.asdict(result)
    obj["combo"] = _grid_combo_obj(result.combo)
    return obj


_GRID_SCORING = 3


def _grid_report_obj(report: GridSearchReport) -> dict[str, Any]:
    scale = report.scale
    return {
        "scoring": None if report.legacy else _GRID_SCORING,
        "results": [_grid_result_obj(result) for result in report.results],
        "pareto": list(report.pareto),
        "pareto_outcomes": [list(group) for group in report.pareto_outcomes],
        "best_satisfaction": report.best_satisfaction,
        "best_fairness": report.best_fairness,
        "balanced": report.balanced,
        "stopped": report.stopped,
        "scale": (
            None
            if scale is None
            else {
                "rank_costs": list(scale.rank_costs),
                "unranked_cost": scale.unranked_cost,
                "n_students": scale.n_students,
            }
        ),
    }


def _pages_obj(pages: PageState) -> dict[str, Any]:
    return {
        "grid_cache": {rid: _grid_report_obj(r) for rid, r in pages.grid_cache.items()},
        "grid_report_id": pages.grid_report_id,
        "grid_bench": list(pages.grid_bench) if pages.grid_bench is not None else None,
        "report_salt": pages.report_salt,
    }


def _grid_combo_from_obj(obj: Any) -> GridCombo:
    if not isinstance(obj, dict):
        raise TypeError("not an object")
    return GridCombo(
        tuple(int(cost) for cost in obj.get("rank_costs", ())),
        int(obj["unranked_cost"]),
    )


def _grid_result_from_obj(obj: Any) -> GridRunResult:
    if not isinstance(obj, dict):
        raise TypeError("not an object")
    return GridRunResult(
        combo=_grid_combo_from_obj(obj.get("combo")),
        status=str(obj.get("status", "unknown")),
        objective=float(obj["objective"]) if obj.get("objective") is not None else None,
        n_assigned=int(obj.get("n_assigned", 0)),
        satisfaction_score=float(obj.get("satisfaction_score", 0.0)),
        fairness_score=float(obj.get("fairness_score", 0.0)),
        rank_counts={str(bucket): int(n) for bucket, n in (obj.get("rank_counts") or {}).items()},
        solve_time_sec=float(obj.get("solve_time_sec", 0.0)),
        error=str(obj["error"]) if obj.get("error") is not None else None,
        topic_balance_score=(
            float(obj["topic_balance_score"])
            if obj.get("topic_balance_score") is not None
            else None
        ),
        n_students=int(obj["n_students"]) if obj.get("n_students") is not None else None,
    )


def _optional_index(obj: dict[str, Any], key: str) -> int | None:
    return int(obj[key]) if obj.get(key) is not None else None


def _grid_scale_from_obj(obj: Any) -> GridScale | None:
    if obj is None:
        return None
    if not isinstance(obj, dict):
        raise TypeError("'scale' is not an object")
    return GridScale(
        tuple(int(cost) for cost in obj.get("rank_costs", ())),
        int(obj["unranked_cost"]),
        int(obj["n_students"]),
    )


def _grid_report_from_obj(obj: Any) -> GridSearchReport:
    if not isinstance(obj, dict):
        raise TypeError("not an object")
    legacy = obj.get("scoring") != _GRID_SCORING
    return GridSearchReport(
        results=[_grid_result_from_obj(item) for item in obj.get("results", [])],
        pareto=[int(i) for i in obj.get("pareto", [])],
        best_satisfaction=_optional_index(obj, "best_satisfaction"),
        best_fairness=_optional_index(obj, "best_fairness"),
        balanced=None if legacy else _optional_index(obj, "balanced"),
        stopped=bool(obj.get("stopped", False)),
        pareto_outcomes=[[int(i) for i in group] for group in (obj.get("pareto_outcomes") or [])],
        scale=_grid_scale_from_obj(obj.get("scale")),
        legacy=legacy,
    )


def _pages_from_obj(raw: Any, errors: list[str]) -> PageState:
    if raw is None:
        return PageState()
    if not isinstance(raw, dict):
        errors.append("'pages' must be an object.")
        return PageState()

    cache: dict[str, GridSearchReport] = {}
    raw_cache = raw.get("grid_cache")
    if raw_cache is None:
        raw_cache = {}
    if isinstance(raw_cache, dict):
        for rid, item in raw_cache.items():
            try:
                cache[str(rid)] = _grid_report_from_obj(item)
            except (TypeError, KeyError, ValueError, AttributeError) as exc:
                errors.append(f"grid_cache[{rid!r}] is malformed: {exc}")
    else:
        errors.append("'grid_cache' must be an object.")

    bench: tuple[float, int] | None = None
    raw_bench = raw.get("grid_bench")
    if raw_bench is not None:
        if (
            isinstance(raw_bench, list)
            and len(raw_bench) == 2
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in raw_bench)
        ):
            bench = (float(raw_bench[0]), int(raw_bench[1]))
        else:
            errors.append("'grid_bench' must be [seconds, time limit] or null.")

    report_id = raw.get("grid_report_id")
    if report_id is not None and not isinstance(report_id, str):
        errors.append("'grid_report_id' must be a string or null.")
        report_id = None

    salt = raw.get("report_salt")
    if salt is not None and not isinstance(salt, str):
        errors.append("'report_salt' must be a string or null.")
        salt = None

    return PageState(
        grid_cache=cache,
        grid_report_id=report_id,
        grid_bench=bench,
        report_salt=salt,
    )
