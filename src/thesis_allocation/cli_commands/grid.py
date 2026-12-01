from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING, Any

from thesis_allocation.cli_commands.common import (
    EXIT_FAILED,
    EXIT_OK,
    CliError,
    _err,
    _say,
    _table,
)
from thesis_allocation.cli_commands.inputs import (
    _fail_on_errors,
    _load_inputs,
    _print_warnings,
)
from thesis_allocation.io.grid_results import (
    FAIRNESS_CAVEAT_CLI,
    RECOMMENDATIONS,
    costs_text,
    pareto_outcome_rows,
    result_row,
    results_csv_bytes,
)
from thesis_allocation.io.grid_results import (
    GRID_CSV_FIELDS as _GRID_CSV_FIELDS,
)

if TYPE_CHECKING:
    from thesis_allocation.engine.grid_search import GridRunResult, GridSearchReport


_LADDER_PRESETS: dict[str, int] = {"coarse": 1, "fine": 2}

_GRID_FRONT_ROWS = 15


def _write_grid_results_csv(path: str, results: Sequence[GridRunResult]) -> None:
    payload = results_csv_bytes([result_row(r) for r in results], columns=_GRID_CSV_FIELDS)
    try:
        with open(path, "wb") as fh:
            fh.write(payload)
    except OSError as exc:
        raise CliError(f"cannot write grid results {path!r}: {exc}") from None


def _grid_json_payload(ladder: str, report: GridSearchReport) -> dict[str, Any]:
    def payload_of(index: int | None) -> dict[str, Any] | None:
        if index is None:
            return None
        result = report.results[index]
        return {
            "rank_costs": list(result.combo.rank_costs),
            "unranked_cost": result.combo.unranked_cost,
            "status": result.status,
            "objective": result.objective,
            "n_assigned": result.n_assigned,
            "satisfaction_score": result.satisfaction_score,
            "fairness_score": result.fairness_score,
            "topic_balance_score": result.topic_balance_score,
            "rank_counts": result.rank_counts,
            "solve_time_sec": result.solve_time_sec,
            "error": result.error,
        }

    return {
        "ladder": ladder,
        "combos": len(report.results),
        "stopped": report.stopped,
        "pareto": list(report.pareto),
        "pareto_outcomes": [list(group) for group in report.frontier_outcomes()],
        "scale": None if report.scale is None else asdict(report.scale),
        "recommendations": {attr: payload_of(getattr(report, attr)) for attr, _ in RECOMMENDATIONS},
        "results": [payload_of(i) for i in range(len(report.results))],
    }


def _print_grid_summary(args: argparse.Namespace, report: GridSearchReport) -> None:
    solved = [result for result in report.results if result.error is None]
    failed = len(report.results) - len(solved)
    seconds = sum(result.solve_time_sec for result in report.results)
    _say("grid search summary")
    _say(f"  ladder:     {args.ladder}")
    _say(f"  combos:     {len(report.results)} swept  ({len(solved)} solved, {failed} failed)")
    _say(f"  solve time: {seconds:.1f}s total")
    _say(f"  output:     {args.out}")
    if not solved:
        return
    _say()
    _say("recommendations")
    rows = []
    for attr, label in RECOMMENDATIONS:
        index = getattr(report, attr)
        if index is None:
            continue
        result = report.results[index]
        rows.append(
            [
                label,
                costs_text(result.combo),
                str(result.first_choices),
                f"{result.fairness_score:.0%}",
                f"{result.satisfaction_score:.0%}",
            ]
        )
    _say(
        _table(
            ["recommendation", "costs", "first choices", "fairness", "satisfaction"],
            rows,
            right={2, 3, 4},
        )
    )
    _say()
    outcomes = pareto_outcome_rows(report)
    _say(
        f"Pareto front: {len(outcomes)} outcome(s) from {len(report.pareto)} setting(s), "
        f"most first choices first. {FAIRNESS_CAVEAT_CLI}"
    )
    front_rows = [
        [
            str(row["#"]),
            str(row["settings"]),
            str(row["first choices"]),
            f"{row['fairness']:.1%}",
            f"{row['satisfaction']:.1%}",
            "—" if row["topic balance"] is None else f"{row['topic balance']:.1%}",
            costs_text(report.results[group[0]].combo)
            + (f" (+{len(group) - 1} more)" if len(group) > 1 else ""),
        ]
        for row, group in zip(outcomes, report.frontier_outcomes(), strict=True)
    ][:_GRID_FRONT_ROWS]
    _say(
        _table(
            [
                "#",
                "settings",
                "first choices",
                "fairness",
                "satisfaction",
                "topic balance",
                "costs",
            ],
            front_rows,
            right={0, 1, 2, 3, 4, 5},
        )
    )
    if len(outcomes) > _GRID_FRONT_ROWS:
        _say(f"  ... {len(outcomes) - _GRID_FRONT_ROWS} more outcome(s) in the --json output")


def cmd_grid_search(args: argparse.Namespace) -> int:
    out = Path(args.out)
    if out.suffix.lower() != ".csv":
        raise CliError(
            f"cannot write grid results {args.out!r}: unsupported extension"
            f" {out.suffix!r} (use .csv)"
        )
    if args.cores is not None and args.cores < 1:
        raise CliError(f"--cores must be at least 1, got {args.cores}")

    from thesis_allocation.engine.grid_search import (
        GRANULARITY_PRESETS,
        count_combos,
        run_grid_search,
    )
    from thesis_allocation.engine.validate import validate_inputs

    inputs = _load_inputs(args, with_overrides=True)
    _fail_on_errors(inputs.errors)
    _print_warnings(inputs.warnings)

    validation = validate_inputs(
        inputs.students, inputs.topics, inputs.coaches, inputs.departments, inputs.cfg
    )
    if validation.errors:
        raise CliError("input errors:\n" + "\n".join(f"  - {e}" for e in validation.errors))
    _print_warnings(validation.warnings)

    ladder = GRANULARITY_PRESETS[_LADDER_PRESETS[args.ladder]]
    kwargs: dict[str, Any] = {} if args.cores is None else {"max_workers": args.cores}
    _err(
        f"note: sweeping {count_combos(ladder)} combo(s) over the {args.ladder} ladder"
        + (f" on {args.cores} core(s)" if args.cores is not None else "")
    )

    grid = run_grid_search(
        inputs.students,
        inputs.topics,
        inputs.coaches,
        inputs.departments,
        inputs.cfg,
        levels=ladder,
        **kwargs,
    )

    _write_grid_results_csv(args.out, grid.results)
    if args.json:
        payload = json.dumps(_grid_json_payload(args.ladder, grid), indent=2, ensure_ascii=False)
        try:
            Path(args.json).write_text(f"{payload}\n", encoding="utf-8")
        except OSError as exc:
            raise CliError(f"cannot write grid JSON {args.json!r}: {exc}") from None

    n_failed = sum(1 for result in grid.results if result.error is not None)
    if n_failed:
        _err(f"note: {n_failed} combo(s) failed to solve (error column in {args.out})")
    _print_grid_summary(args, grid)
    if not grid.results:
        _err("error: no admissible combo was swept")
        return EXIT_FAILED
    if n_failed == len(grid.results):
        _err(f"error: every combo failed to solve (details in {args.out})")
        return EXIT_FAILED
    return EXIT_OK
