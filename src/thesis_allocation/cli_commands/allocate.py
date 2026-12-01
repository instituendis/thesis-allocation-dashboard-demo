from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING, Any

from thesis_allocation.cli_commands.common import (
    _LIST_LIMIT,
    _SOLVER_OK_STATUSES,
    EXIT_FAILED,
    EXIT_OK,
    CliError,
    _err,
    _fmt,
    _rank_line,
    _say,
    _table,
)
from thesis_allocation.cli_commands.inputs import (
    _fail_on_errors,
    _Inputs,
    _load_inputs,
    _print_warnings,
)
from thesis_allocation.engine.results import empty_cohort_note
from thesis_allocation.vocabulary import natural_sort_key

if TYPE_CHECKING:
    from thesis_allocation.engine.results import AllocationMetrics, SolverResult


def _infeasibility_reason(result: SolverResult) -> str:
    if result.unassigned:
        return "; ".join(f"{sid}: {reason}" for sid, reason in result.unassigned[:_LIST_LIMIT])
    return "no feasible assignment exists for the given inputs"


def _json_payload(result: SolverResult, metrics: AllocationMetrics) -> dict[str, Any]:
    return {
        "status": result.status,
        "objective": result.objective,
        "solve_time_sec": result.solve_time_sec,
        "epsilon_phase2": result.epsilon_phase2,
        "leximin_applied": result.leximin_applied,
        "note": empty_cohort_note(result.status, len(result.assignments), result.objective),
        "unassigned": [[sid, reason] for sid, reason in result.unassigned],
        "metrics": asdict(metrics),
    }


def _print_allocation_summary(
    args: argparse.Namespace, result: SolverResult, metrics: AllocationMetrics
) -> None:
    _say("allocation summary")
    _say(f"  status:     {result.status}")
    _say(f"  objective:  {_fmt(result.objective)}  (solved in {result.solve_time_sec:.1f}s)")
    note = empty_cohort_note(result.status, len(result.assignments), result.objective)
    if note:
        _say(f"  note:       {note}")
    if result.epsilon_phase2:
        _say("  phase 2:    balance phase kept (objective may exceed the optimum by epsilon)")
    elif result.leximin_applied:
        _say("  phase 2:    leximin kept (objective at the optimum)")
    _say(
        f"  assigned:   {metrics.n_assigned} of {metrics.n_students} students"
        f"  ({metrics.n_unassigned} unassigned)"
    )
    _say(f"  ranks:      {_rank_line(metrics.rank_distribution)}")
    _say(f"  output:     {args.out}")
    if result.unassigned:
        _say("  unassigned:")
        for sid, reason in result.unassigned[:_LIST_LIMIT]:
            _say(f"    - {sid}: {reason}")
        if len(result.unassigned) > _LIST_LIMIT:
            _say(f"    … (+{len(result.unassigned) - _LIST_LIMIT} more)")

    _say()
    _say("department fill")
    rows = []
    for did in sorted(metrics.per_department, key=natural_sort_key):
        info = metrics.per_department[did]
        assigned = int(info.get("assigned", 0))
        dmin = info.get("desired_min")
        dmax = info.get("desired_max")
        target = info.get("target")
        note_bits = []
        if dmin is not None and assigned < int(dmin):
            note_bits.append(f"short {int(dmin) - assigned}")
        if dmax is not None and assigned > int(dmax):
            note_bits.append(f"over {assigned - int(dmax)}")
        if target is not None and assigned != int(target):
            note_bits.append(f"target off {assigned - int(target):+d}")
        rows.append(
            [
                did,
                assigned,
                "-" if dmin is None else int(dmin),
                "-" if dmax is None else int(dmax),
                "-" if target is None else int(target),
                ", ".join(note_bits) if note_bits else "ok",
            ]
        )
    _say(
        _table(["department", "assigned", "min", "max", "target", "note"], rows, right={1, 2, 3, 4})
    )


def cmd_allocate(args: argparse.Namespace) -> int:
    from thesis_allocation.engine.metrics import compute_metrics
    from thesis_allocation.engine.solver import solve_allocation
    from thesis_allocation.engine.validate import validate_inputs
    from thesis_allocation.io.allocation_ods import write_allocation_ods

    inputs = _load_inputs(args, with_overrides=True)
    _fail_on_errors(inputs.errors)
    _print_warnings(inputs.warnings)

    report = validate_inputs(
        inputs.students, inputs.topics, inputs.coaches, inputs.departments, inputs.cfg
    )
    if report.errors:
        raise CliError("input errors:\n" + "\n".join(f"  - {e}" for e in report.errors))
    _print_warnings(report.warnings)

    result = solve_allocation(
        inputs.students, inputs.topics, inputs.coaches, inputs.departments, inputs.cfg
    )
    if result.status == "infeasible":
        _err(f"error: allocation is infeasible: {_infeasibility_reason(result)}")
        return EXIT_FAILED
    if result.status not in _SOLVER_OK_STATUSES:
        _err(f"error: solver failed with status {result.status!r}")
        return EXIT_FAILED
    if result.status == "time_limit" and not result.assignments:
        _err(
            f"error: solver time limit reached after {result.solve_time_sec:.1f}s;"
            " no assignment was found within the time limit (raise solver.time_limit_sec)"
        )
        return EXIT_FAILED
    if result.status == "time_limit":
        _err(
            f"warning: solver time limit reached after {result.solve_time_sec:.1f}s;"
            " using the best allocation found"
        )

    metrics = compute_metrics(
        inputs.students,
        inputs.topics,
        inputs.coaches,
        inputs.departments,
        result.assignments,
        costs=inputs.cfg.costs,
    )
    try:
        write_allocation_ods(
            args.out,
            inputs.students,
            inputs.topics,
            inputs.coaches,
            inputs.departments,
            result.assignments,
            metrics,
            inputs.cfg,
        )
    except OSError as exc:
        raise CliError(f"cannot write allocation {args.out!r}: {exc}") from None

    n_overfull = sum(1 for info in metrics.per_topic.values() if info.get("overfilled"))
    if n_overfull:
        _err(f"note: {n_overfull} topic(s) over capacity (allowed by the config's overflow rules)")

    if getattr(args, "explanations", None):
        _write_explanations(args.explanations, inputs, result)

    if args.json:
        _say(json.dumps(_json_payload(result, metrics), indent=2, ensure_ascii=False, default=str))
    else:
        _print_allocation_summary(args, result, metrics)
    return EXIT_OK


def _write_explanations(path: str, inputs: _Inputs, result: SolverResult) -> None:
    from thesis_allocation.engine.explain import explain_allocation, explanation_rows
    from thesis_allocation.io.allocation_exports import explanation_csv_bytes

    explanations = explain_allocation(
        inputs.students,
        inputs.topics,
        inputs.coaches,
        inputs.departments,
        result.assignments,
        inputs.cfg,
        epsilon_phase2=result.epsilon_phase2,
        leximin_applied=result.leximin_applied,
    )
    rows = explanation_rows(explanations, inputs.students, inputs.topics)
    try:
        Path(path).write_bytes(explanation_csv_bytes(rows, lineterminator="\r\n"))
    except OSError as exc:
        raise CliError(f"cannot write explanations {path!r}: {exc}") from None
    _err(f"note: wrote {len(rows)} student explanation(s) to {path}")
