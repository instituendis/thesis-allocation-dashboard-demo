from __future__ import annotations

from dataclasses import dataclass

from thesis_allocation.engine.allocation_view import derive_allocation_view
from thesis_allocation.engine.config import AllocationConfig
from thesis_allocation.engine.entities import (
    Assignment,
    Coach,
    Department,
    Student,
    Topic,
    is_unconstrained,
)
from thesis_allocation.engine.labels import topic_code
from thesis_allocation.engine.prefs import ranked_topics

REASONS: tuple[str, ...] = (
    "unknown",
    "banned",
    "forced_elsewhere",
    "rank_limit",
    "cost_override",
    "topic_full",
    "coach_full",
    "dept_full",
    "trade_off",
)

_ORDINALS = {1: "1st", 2: "2nd", 3: "3rd", 4: "4th", 5: "5th"}


def ordinal(rank: int) -> str:
    return _ORDINALS.get(rank, f"{rank}th")


@dataclass(frozen=True)
class BlockedPreference:
    topic_id: str
    rank: int
    reason: str
    detail: str


@dataclass(frozen=True)
class StudentExplanation:
    student_id: str
    topic_id: str | None
    rank: int | None
    forced: bool
    blocked: tuple[BlockedPreference, ...]
    summary: str


def _topic_label(topic: Topic | None, fallback: str) -> str:
    if topic is None:
        return fallback
    return topic_code(topic)


def _rank_admissible(student: Student, rank: int, cfg: AllocationConfig) -> bool:
    if student.max_rank is not None and rank > student.max_rank:
        return False
    return cfg.rank_limits.admits(rank)


def _second_phase_name(epsilon_phase2: bool, leximin_applied: bool) -> str | None:
    if epsilon_phase2 and leximin_applied:
        return "the second phases (epsilon balance and leximin fairness)"
    if leximin_applied:
        return "the leximin fairness phase"
    if epsilon_phase2:
        return "the epsilon balance phase"
    return None


def explain_allocation(
    students: list[Student],
    topics: list[Topic],
    coaches: list[Coach],
    departments: list[Department],
    assignments: list[Assignment],
    cfg: AllocationConfig | None = None,
    *,
    epsilon_phase2: bool = False,
    leximin_applied: bool = False,
) -> dict[str, StudentExplanation]:
    cfg = cfg if cfg is not None else AllocationConfig.default()
    mode = cfg.costs.tier_rank_mode
    topics_by_id = {t.topic_id: t for t in topics}
    coaches_by_id = {c.coach_id: c for c in coaches}
    departments_by_id = {d.department_id: d for d in departments}
    by_student = {a.student_id: a for a in assignments}
    fills = derive_allocation_view(topics, coaches, assignments, departments=departments).fills

    dept_max_enforced = cfg.capacity.enforce_dept_max
    dept_max_soft = cfg.capacity.dept_max_mode == "soft"
    phase_name = _second_phase_name(epsilon_phase2, leximin_applied)

    def _block(
        student: Student, topic_id: str, rank: int, own_cost: int | None
    ) -> BlockedPreference:
        topic = topics_by_id.get(topic_id)
        label = _topic_label(topic, topic_id)
        head = f"{ordinal(rank)} choice {label}"
        if topic is None:
            return BlockedPreference(topic_id, rank, "unknown", f"{head} is not an offered topic")
        if topic_id in student.banned_topics:
            return BlockedPreference(topic_id, rank, "banned", f"{head} is banned for this student")
        if student.forced_topic is not None and student.forced_topic != topic_id:
            forced_label = _topic_label(
                topics_by_id.get(student.forced_topic), student.forced_topic
            )
            return BlockedPreference(
                topic_id,
                rank,
                "forced_elsewhere",
                f"{head} skipped: forced assignment to {forced_label}",
            )
        if not _rank_admissible(student, rank, cfg):
            return BlockedPreference(
                topic_id, rank, "rank_limit", f"{head} is outside the configured rank limits"
            )
        override = student.cost_overrides.get(topic_id)
        if override is not None and own_cost is not None and override >= own_cost:
            return BlockedPreference(
                topic_id,
                rank,
                "cost_override",
                f"{head} carries a cost override ({override}) at or above the "
                f"assigned topic's cost ({own_cost})",
            )
        taken = fills.topics[topic_id].assigned
        if not is_unconstrained(topic.capacity) and taken >= topic.capacity:
            return BlockedPreference(
                topic_id, rank, "topic_full", f"{head} was full ({taken}/{topic.capacity} seats)"
            )
        binding = [
            (coaches_by_id[cid], fills.coaches[cid].assigned)
            for cid in topic.coach_ids
            if cid in coaches_by_id and not is_unconstrained(coaches_by_id[cid].capacity)
        ]
        if binding and all(load >= coach.capacity for coach, load in binding):
            coach, load = binding[0]
            return BlockedPreference(
                topic_id,
                rank,
                "coach_full",
                f"{head} had seats, but coach {coach.name} was at capacity "
                f"({load}/{coach.capacity})",
            )
        dept = departments_by_id.get(topic.department_id)
        if dept_max_enforced and dept is not None and dept.desired_max is not None:
            load = fills.departments[dept.department_id].assigned
            if load >= dept.desired_max:
                if dept_max_soft:
                    penalty = cfg.capacity.dept_overflow_penalty
                    detail = (
                        f"{head} had seats, but department {dept.department_id} was at its "
                        f"maximum ({load}/{dept.desired_max}) and a seat above it costs {penalty}"
                    )
                else:
                    detail = (
                        f"{head} had seats, but department {dept.department_id} was at its "
                        f"maximum ({load}/{dept.desired_max})"
                    )
                return BlockedPreference(topic_id, rank, "dept_full", detail)
        if phase_name is not None:
            detail = f"{head} had free seats; {phase_name} placed the student elsewhere"
        else:
            detail = (
                f"{head} had free seats; the overall optimum placed the student elsewhere "
                "(department minimum, equal costs, or a seat another student needed more)"
            )
        return BlockedPreference(topic_id, rank, "trade_off", detail)

    explanations: dict[str, StudentExplanation] = {}
    for student in students:
        assignment = by_student.get(student.student_id)
        if assignment is None:
            blocked = tuple(
                _block(student, tid, rank, None) for rank, tid in ranked_topics(student, mode=mode)
            )
            summary = "Not assigned."
            if blocked:
                summary += " " + "; ".join(b.detail for b in blocked) + "."
            explanations[student.student_id] = StudentExplanation(
                student.student_id, None, None, False, blocked, summary
            )
            continue

        topic = topics_by_id.get(assignment.topic_id)
        label = _topic_label(topic, assignment.topic_id)
        rank = assignment.preference_rank
        if rank is not None and (rank < 1 or rank > len(student.preferences)):
            rank = None
        blocked = tuple(
            _block(student, tid, position, assignment.effective_cost)
            for position, tid in ranked_topics(student, mode=mode)
            if (rank is None or position < rank) and tid != assignment.topic_id
        )

        if assignment.forced:
            summary = f"Forced assignment to {label} (administrative override)."
        elif rank is None:
            summary = f"Assigned off-list to {label} (not among the ranked topics)."
        elif rank == 1:
            summary = f"Got the 1st choice, {label}."
        else:
            summary = f"Got the {ordinal(rank)} choice, {label}."
        if blocked and not assignment.forced:
            summary += " " + "; ".join(b.detail for b in blocked) + "."
        explanations[student.student_id] = StudentExplanation(
            student.student_id, assignment.topic_id, rank, assignment.forced, blocked, summary
        )
    return explanations


def explanation_rows(
    explanations: dict[str, StudentExplanation],
    students: list[Student],
    topics: list[Topic],
) -> list[dict[str, object]]:
    topics_by_id = {t.topic_id: t for t in topics}
    rows: list[dict[str, object]] = []
    for student in students:
        exp = explanations.get(student.student_id)
        if exp is None:
            continue
        topic = topics_by_id.get(exp.topic_id) if exp.topic_id else None
        rows.append(
            {
                "student_id": student.student_id,
                "student": student.display_name,
                "topic": _topic_label(topic, exp.topic_id or ""),
                "title": topic.title if topic is not None else "",
                "rank": exp.rank if exp.rank is not None else "",
                "forced": exp.forced,
                "blocked": len(exp.blocked),
                "explanation": exp.summary,
            }
        )
    return rows
