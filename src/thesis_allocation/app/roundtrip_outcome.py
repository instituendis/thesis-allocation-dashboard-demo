from __future__ import annotations

import dataclasses
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from thesis_allocation.app.attribution_notes import attribution_note
from thesis_allocation.app.runs_diff import RunAssignmentDiff, assignments_diff, rank_change_cell
from thesis_allocation.app.workbook_capacities import (
    MergedCoaches,
    has_cosupervisor_column,
    merge_note,
    merge_workbook_coaches,
)
from thesis_allocation.engine.attribution import (
    INFERRED_COACH,
    NOT_SUPERVISING,
    AttributionWarning,
    resolve_supervision,
)
from thesis_allocation.engine.config import CostConfig
from thesis_allocation.engine.costs import compute_costs
from thesis_allocation.engine.entities import Assignment, Student, Topic
from thesis_allocation.engine.metrics import compute_metrics
from thesis_allocation.engine.prefs import rank_of
from thesis_allocation.engine.results import AllocationMetrics
from thesis_allocation.engine.verdict import Finding, allocation_findings
from thesis_allocation.io import ParseReport
from thesis_allocation.io.allocation_ods import RoundTripData
from thesis_allocation.io.overrides import OverridesData
from thesis_allocation.io.pipeline import EntitySource, apply_student_overrides
from thesis_allocation.io.topics import TopicsData


@dataclass(frozen=True)
class AdjustmentEdit:
    student_id: str
    kind: str
    value: str


@dataclass(frozen=True)
class RoundTripOutcome:
    moves: RunAssignmentDiff
    move_rows: tuple[dict[str, str], ...]
    edit_counts: dict[str, int]
    edit_rows: tuple[AdjustmentEdit, ...]
    trial_errors: tuple[str, ...]
    has_changes: bool
    sheet_changes: int
    adjusted_students: int
    workbook_coaches: MergedCoaches
    capacities_note: str | None
    wrong_coach_notes: tuple[str, ...]
    inferred_coach_notes: tuple[str, ...]
    ods_warnings: tuple[str, ...]
    recovered: tuple[Assignment, ...]
    edited_metrics: AllocationMetrics | None
    blockers: tuple[str, ...]
    warnings: tuple[str, ...]


def adjustment_edits(
    students: list[Student], adjustments: OverridesData, source: EntitySource
) -> tuple[dict[str, int], list[AdjustmentEdit], ParseReport]:
    codes = {t.topic_id: (t.survey_code or t.topic_id) for t in source.topics}
    edits = {"tier": 0, "forced": 0, "banned": 0}
    rows: list[AdjustmentEdit] = []
    try:
        applied, report = apply_student_overrides(students, adjustments, source)
    except Exception as exc:
        return edits, rows, ParseReport(errors=[f"could not trial-apply the adjustments: {exc}"])
    for old, new in zip(students, applied, strict=True):
        if old == new:
            continue
        if old.pref_tiers != new.pref_tiers:
            edits["tier"] += 1
            old_tiers = old.pref_tiers or tuple(range(1, len(old.preferences) + 1))
            new_tiers = new.pref_tiers or tuple(range(1, len(new.preferences) + 1))
            for pid, was, now in zip(old.preferences, old_tiers, new_tiers, strict=True):
                if was != now:
                    value = f"{codes.get(pid, pid)} → tier {now}"
                    rows.append(AdjustmentEdit(old.student_id, "tier", value))
        if old.forced_topic != new.forced_topic:
            edits["forced"] += 1
            rows.append(
                AdjustmentEdit(
                    old.student_id,
                    "forced",
                    codes.get(new.forced_topic, new.forced_topic) if new.forced_topic else "—",
                )
            )
        if old.banned_topics != new.banned_topics:
            edits["banned"] += 1
            for tid in new.banned_topics:
                if tid not in old.banned_topics:
                    value = f"+ {codes.get(tid, tid)}"
                    rows.append(AdjustmentEdit(old.student_id, "banned", value))
    return edits, rows, report


def _topic_code(topics: Mapping[str, Topic], topic_id: str) -> str:
    topic = topics.get(topic_id)
    return topic.survey_code if topic else topic_id


def _student_name(students: Mapping[str, Student], sid: str) -> str:
    student = students.get(sid)
    return student.display_name if student else sid


def _cost_of(student: Student, topics: dict[str, Topic], costs: CostConfig, topic_id: str) -> int:
    per_topic = compute_costs(student, topics, costs)
    return per_topic.get(topic_id, costs.unranked_cost)


def workbook_assignments(
    raw: Sequence[Assignment],
    topics: dict[str, Topic],
    students: Mapping[str, Student],
    costs: CostConfig,
) -> list[Assignment]:
    out = list(raw)
    for i, a in enumerate(out):
        topic = topics.get(a.topic_id)
        if a.coach_id and topic is not None and a.coach_id not in topic.coach_ids:
            a = dataclasses.replace(a, coach_id=None)
            out[i] = a
        student = students.get(a.student_id)
        if student is None:
            continue
        out[i] = Assignment(
            student_id=a.student_id,
            topic_id=a.topic_id,
            preference_rank=rank_of(student, a.topic_id, mode=costs.tier_rank_mode),
            effective_cost=_cost_of(student, topics, costs, a.topic_id),
            forced=a.forced,
            via_topic_overflow=a.via_topic_overflow,
            via_coach_overflow=a.via_coach_overflow,
            coach_id=a.coach_id,
        )
    return out


def _move_rows(
    diff: RunAssignmentDiff,
    current: Sequence[Assignment],
    workbook: Sequence[Assignment],
    students: Mapping[str, Student],
    topics: Mapping[str, Topic],
) -> tuple[dict[str, str], ...]:
    current_by = {a.student_id: a.topic_id for a in current}
    workbook_by = {a.student_id: a.topic_id for a in workbook}
    rows = [
        {
            "Student": _student_name(students, move.student_id),
            "Move": (
                f"{_topic_code(topics, move.from_topic_id)} → "
                f"{_topic_code(topics, move.to_topic_id)}"
            ),
            "Rank change": rank_change_cell(move.from_rank, move.to_rank),
        }
        for move in diff.moves
    ]
    for sid in diff.dropped:
        held = current_by.get(sid)
        rows.append(
            {
                "Student": _student_name(students, sid),
                "Move": f"{_topic_code(topics, held) if held else '—'} → not in workbook",
                "Rank change": "—",
            }
        )
    for sid in diff.newly_assigned:
        gained = workbook_by.get(sid)
        rows.append(
            {
                "Student": _student_name(students, sid),
                "Move": (f"new in workbook → {_topic_code(topics, gained) if gained else '—'}"),
                "Rank change": "—",
            }
        )
    return tuple(rows)


def _attribution_notes(
    warnings: Sequence[AttributionWarning],
    students: Mapping[str, Student],
    topics: Mapping[str, Topic],
    coach_names: Mapping[str, str],
) -> tuple[str, ...]:
    student_names = {sid: student.display_name for sid, student in students.items()}
    topic_labels = {tid: topic.survey_code for tid, topic in topics.items()}
    return tuple(
        attribution_note(
            w,
            coach_names=coach_names,
            student_names=student_names,
            topic_labels=topic_labels,
            tone="workbook",
        )
        for w in warnings
    )


def evaluate_roundtrip(
    *,
    students: list[Student],
    td: TopicsData,
    coach_names: Mapping[str, str],
    shown: Sequence[Assignment],
    active_costs: CostConfig,
    costs: CostConfig,
    round_trip: RoundTripData,
    topics_header: Sequence[str],
) -> RoundTripOutcome:
    topics = {t.topic_id: t for t in td.topics}
    student_map = {s.student_id: s for s in students}
    names = dict(coach_names)

    workbook_td = round_trip.topics_data
    workbook_coaches = merge_workbook_coaches(
        td.coaches,
        workbook_td.coaches if workbook_td is not None else None,
        workbook_td.topics if workbook_td is not None else (),
        cosupervisor_column=has_cosupervisor_column(topics_header),
    )
    for coach in workbook_coaches.coaches:
        if coach.name:
            names.setdefault(coach.coach_id, coach.name)

    workbook_supervision = resolve_supervision(
        round_trip.assignments, topics, workbook_coaches.capacities()
    )
    wrong_coach_notes = _attribution_notes(
        [w for w in workbook_supervision.warnings if w.kind == NOT_SUPERVISING],
        student_map,
        topics,
        names,
    )
    inferred_coach_notes = _attribution_notes(
        [w for w in workbook_supervision.warnings if w.kind == INFERRED_COACH],
        student_map,
        topics,
        names,
    )

    moves = assignments_diff(
        students,
        topics,
        list(shown),
        list(round_trip.assignments),
        mode_a=active_costs.tier_rank_mode,
        mode_b=costs.tier_rank_mode,
    )
    edit_counts, edit_rows, trial_report = adjustment_edits(students, round_trip.adjustments, td)
    has_changes = not moves.is_empty or any(edit_counts.values())
    adjusted_students = len({row[0] for row in round_trip.adjustments.rows})

    recovered = workbook_assignments(round_trip.assignments, topics, student_map, costs)
    edited_metrics: AllocationMetrics | None = None
    warnings: list[str] = []
    if recovered:
        edited_metrics = compute_metrics(
            students,
            td.topics,
            workbook_coaches.coaches,
            td.departments,
            recovered,
            costs=costs,
        )
        findings = allocation_findings(students, td.topics, recovered, edited_metrics)
        warnings = _verdict_warnings(
            edited_metrics.n_unassigned, findings, topics, names, wrong_coach_notes
        )

    return RoundTripOutcome(
        moves=moves,
        move_rows=_move_rows(moves, shown, round_trip.assignments, student_map, topics),
        edit_counts=edit_counts,
        edit_rows=tuple(edit_rows),
        trial_errors=tuple(trial_report.errors),
        has_changes=has_changes,
        sheet_changes=len(moves.moves) + len(moves.newly_assigned) + len(moves.dropped),
        adjusted_students=adjusted_students,
        workbook_coaches=workbook_coaches,
        capacities_note=merge_note(workbook_coaches, names),
        wrong_coach_notes=wrong_coach_notes,
        inferred_coach_notes=inferred_coach_notes,
        ods_warnings=(*round_trip.warnings, *wrong_coach_notes),
        recovered=tuple(recovered),
        edited_metrics=edited_metrics,
        blockers=tuple(round_trip.errors),
        warnings=tuple(warnings),
    )


def _verdict_warnings(
    unassigned: int,
    findings: Sequence[Finding],
    topics: Mapping[str, Topic],
    coach_names: Mapping[str, str],
    wrong_coach_notes: Sequence[str],
) -> list[str]:
    warnings: list[str] = []
    if unassigned:
        warnings.append(f"{unassigned} student(s) unassigned in the uploaded workbook.")
    for f in sorted((f for f in findings if f.kind == "topic_overfilled"), key=lambda f: f.subject):
        topic = topics.get(f.subject)
        label = topic.survey_code if topic else f.subject
        warnings.append(f"Topic **{label}** overfilled: {f.assigned} assigned, capacity {f.limit}.")
    for f in findings:
        if f.kind == "coach_overfilled":
            warnings.append(
                f"Coach **{coach_names.get(f.subject, f.subject)}** over capacity: "
                f"{f.assigned} assigned, capacity {f.limit}."
            )
    for f in findings:
        if f.kind == "department_below_min":
            warnings.append(
                f"Department **{f.subject}** below its desired minimum "
                f"({f.assigned} assigned, min {f.limit})."
            )
        elif f.kind in ("department_above_max", "department_unenforced_overflow"):
            warnings.append(
                f"Department **{f.subject}** above its desired maximum "
                f"({f.assigned} assigned, max {f.limit})."
            )
    warnings.extend(wrong_coach_notes)
    for f in findings:
        if f.kind == "unknown_students":
            warnings.extend(f"Unknown student id in workbook: {sid}." for sid in sorted(f.ids))
    return warnings
