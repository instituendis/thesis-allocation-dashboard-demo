from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from dataclasses import asdict, replace
from typing import TYPE_CHECKING, Any

from thesis_allocation.cli_commands.common import (
    EXIT_FAILED,
    EXIT_OK,
    CliError,
    _fmt,
    _id_list,
    _rank_line,
    _say,
)
from thesis_allocation.cli_commands.inputs import (
    _fail_on_errors,
    _Inputs,
    _load_inputs,
    _parse,
    _print_warnings,
)
from thesis_allocation.engine.entities import Assignment
from thesis_allocation.engine.verdict import Finding, allocation_findings

if TYPE_CHECKING:
    from thesis_allocation.engine.results import AllocationMetrics


_VIOLATION_KINDS = frozenset(
    {
        "topic_overfilled",
        "coach_overfilled",
        "department_below_min",
        "department_above_max",
        "forced_mismatch",
        "banned_assigned",
        "missing_rows",
        "unknown_students",
        "unknown_topics",
    }
)
_NOTE_KINDS = frozenset(
    {
        "department_soft_overflow",
        "department_unenforced_overflow",
        "topic_shortfall",
        "topic_target",
        "coach_shortfall",
        "coach_target",
        "worse_ranks",
        "off_preferences",
    }
)


def _violation_text(finding: Finding) -> str:
    kind, subject = finding.kind, finding.subject
    if kind == "topic_overfilled":
        return f"topic {subject}: {finding.assigned} assigned, capacity {finding.limit}"
    if kind == "coach_overfilled":
        return f"coach {subject}: {finding.assigned} assigned, capacity {finding.limit}"
    if kind == "department_below_min":
        return f"department {subject}: {finding.assigned} assigned, desired min {finding.limit}"
    if kind == "department_above_max":
        return f"department {subject}: {finding.assigned} assigned, desired max {finding.limit}"
    if kind == "forced_mismatch":
        return (
            f"student {subject}: forced topic {finding.expected},"
            f" workbook assigns {finding.topic or 'nothing'}"
        )
    if kind == "banned_assigned":
        return f"student {subject}: workbook assigns banned topic {finding.topic}"
    if kind == "missing_rows":
        return (
            f"{finding.amount} survey student(s) without an allocation row: {_id_list(finding.ids)}"
        )
    if kind == "unknown_students":
        return f"allocation row(s) for unknown student id(s): {_id_list(finding.ids)}"
    if kind == "unknown_topics":
        return f"allocation row(s) for unknown topic id(s): {_id_list(finding.ids)}"
    raise ValueError(f"not a violation kind: {kind}")


def _note_text(finding: Finding) -> str:
    kind, subject = finding.kind, finding.subject
    if kind in ("topic_shortfall", "coach_shortfall"):
        entity = "topic" if kind == "topic_shortfall" else "coach"
        return (
            f"{entity} {subject}: {finding.assigned} assigned, min {finding.limit}"
            f" unmet (short {finding.amount})"
        )
    if kind in ("topic_target", "coach_target"):
        entity = "topic" if kind == "topic_target" else "coach"
        return (
            f"{entity} {subject}: {finding.assigned} assigned, target {finding.limit}"
            f" off by {finding.amount:+d}"
        )
    if kind == "department_soft_overflow":
        penalty = finding.penalty or 0
        return (
            f"department {subject}: {finding.assigned} assigned, desired max {finding.limit}"
            f" (soft): {finding.amount} over, penalty {penalty} per seat"
            f" ({penalty * finding.amount} in total)"
        )
    if kind == "department_unenforced_overflow":
        return (
            f"department {subject}: {finding.assigned} assigned, desired max {finding.limit}"
            f" (not enforced): {finding.amount} over"
        )
    if kind == "worse_ranks":
        return (
            f"{finding.amount} student(s) at rank {finding.limit} or worse: {_id_list(finding.ids)}"
        )
    if kind == "off_preferences":
        return (
            f"{finding.amount} student(s) off preferences (unranked fallback):"
            f" {_id_list(finding.ids)}"
        )
    raise ValueError(f"not a note kind: {kind}")


def _verdicts(
    inputs: _Inputs, assignments: list[Assignment], metrics: AllocationMetrics
) -> tuple[list[str], list[str]]:
    violations: list[str] = []
    notes: list[str] = []
    findings = allocation_findings(
        inputs.students, inputs.topics, assignments, metrics, capacity=inputs.cfg.capacity
    )
    for finding in findings:
        if finding.kind in _VIOLATION_KINDS:
            violations.append(_violation_text(finding))
        elif finding.kind in _NOTE_KINDS:
            notes.append(_note_text(finding))
    return violations, notes


def _print_metrics_summary(metrics: AllocationMetrics) -> None:
    _say("metrics:")
    _say(
        f"  assigned:   {metrics.n_assigned} of {metrics.n_students} students"
        f"  ({metrics.n_unassigned} unassigned)"
    )
    _say(
        f"  mean rank:  {_fmt(metrics.mean_rank)}   top1: {_fmt(metrics.top1_pct, 1)}%"
        f"   top3: {_fmt(metrics.top3_pct, 1)}%"
    )
    _say(
        f"  cost:       mean {_fmt(metrics.cost_mean)}  std {_fmt(metrics.cost_std)}"
        f"  gini {_fmt(metrics.gini_effective_cost)}"
    )
    if metrics.gini_note:
        _say(f"  ({metrics.gini_note})")
    _say(f"  ranks:      {_rank_line(metrics.rank_distribution)}")
    _say(
        f"  tied:       {metrics.n_tied_assignments} placement(s) on an indifference tier"
        f" ({_rank_line(metrics.tied_counts)})"
    )


def _evaluate_json_payload(
    violations: Sequence[str], notes: Sequence[str], metrics: AllocationMetrics
) -> dict[str, Any]:
    return {
        "violations": list(violations),
        "notes": list(notes),
        "metrics": asdict(metrics),
        "tied": {
            "n_tied_assignments": metrics.n_tied_assignments,
            "tied_counts": dict(metrics.tied_counts),
        },
    }


def cmd_evaluate(args: argparse.Namespace) -> int:
    from thesis_allocation.engine.metrics import compute_metrics
    from thesis_allocation.io.allocation_ods import read_allocation_ods

    inputs = _load_inputs(args, with_overrides=True)
    _fail_on_errors(inputs.errors)
    _print_warnings(inputs.warnings)

    roundtrip = _parse("allocation", read_allocation_ods, args.allocation, students=inputs.students)
    if roundtrip.errors:
        raise CliError("allocation errors:\n" + "\n".join(f"  - {e}" for e in roundtrip.errors))
    _print_warnings(roundtrip.warnings)
    assignments = list(roundtrip.assignments)

    embedded = roundtrip.topics_data
    if embedded is not None and embedded.topics:
        by_id = {t.topic_id: t for t in embedded.topics}
        for i, topic in enumerate(inputs.topics):
            snapshot = by_id.get(topic.topic_id)
            if snapshot is None:
                continue
            updates: dict[str, Any] = {}
            if not topic.min_capacity and snapshot.min_capacity:
                updates["min_capacity"] = snapshot.min_capacity
            if topic.target is None and snapshot.target is not None:
                updates["target"] = snapshot.target
            if updates:
                inputs.topics[i] = replace(topic, **updates)

    metrics = compute_metrics(
        inputs.students,
        inputs.topics,
        inputs.coaches,
        inputs.departments,
        assignments,
        costs=inputs.cfg.costs,
    )

    violations, notes = _verdicts(inputs, assignments, metrics)

    if args.json:
        payload = json.dumps(
            _evaluate_json_payload(violations, notes, metrics),
            indent=2,
            ensure_ascii=False,
            default=str,
        )
        _say(payload)
        return EXIT_FAILED if violations else EXIT_OK

    _say(f"evaluate: {args.allocation}")
    if inputs.overrides_rows:
        _say(f"overrides: {inputs.overrides_rows} row(s) applied")

    _say()
    if violations:
        _say("verdicts:")
        for violation in violations:
            _say(f"  VIOLATION: {violation}")
    else:
        _say("verdicts: no capacity or coverage violations")
    for note in notes:
        _say(f"  note: {note}")

    _say()
    _print_metrics_summary(metrics)
    return EXIT_FAILED if violations else EXIT_OK
