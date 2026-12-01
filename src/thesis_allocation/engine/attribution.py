from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from thesis_allocation.engine.entities import Assignment, Topic, is_unconstrained

INFERRED_COACH = "inferred_coach"
NOT_SUPERVISING = "not_supervising"


@dataclass(frozen=True)
class AttributionWarning:
    kind: str
    student_id: str
    topic_id: str
    recorded_coach_id: str | None
    resolved_coach_id: str | None

    @property
    def message(self) -> str:
        counted = (
            f"counted for coach {self.resolved_coach_id}"
            if self.resolved_coach_id is not None
            else "counted for no coach"
        )
        if self.kind == NOT_SUPERVISING:
            return (
                f"Student {self.student_id} on topic {self.topic_id} records coach "
                f"{self.recorded_coach_id}, who does not supervise it; {counted}."
            )
        return (
            f"Student {self.student_id} on co-supervised topic {self.topic_id} has no "
            f"recorded coach; {counted} (first supervising coach with room)."
        )


def coach_with_room(
    members: Sequence[str],
    loads: Mapping[str, int],
    coach_capacities: Mapping[str, int],
) -> str | None:
    return next(
        (
            cid
            for cid in members
            if coach_capacities.get(cid) is None
            or is_unconstrained(coach_capacities[cid])
            or loads.get(cid, 0) <= coach_capacities[cid]
        ),
        members[0] if members else None,
    )


@dataclass(frozen=True)
class Supervision:
    resolved: Mapping[tuple[str, str], str | None]
    warnings: tuple[AttributionWarning, ...] = ()

    def coach_of(self, assignment: Assignment, topic: Topic) -> str | None:
        if assignment.coach_id and assignment.coach_id in topic.coach_ids:
            return assignment.coach_id
        key = (assignment.student_id, assignment.topic_id)
        if key in self.resolved:
            return self.resolved[key]
        return topic.coach_ids[0] if topic.coach_ids else None

    def coaches_of(self, assignment: Assignment, topic: Topic) -> tuple[str, ...]:
        coach = self.coach_of(assignment, topic)
        return () if coach is None else (coach,)


_NO_CONTEXT = Supervision({})


def resolve_supervision(
    assignments: Iterable[Assignment],
    topics: Iterable[Topic] | Mapping[str, Topic],
    coach_capacities: Mapping[str, int] | None = None,
) -> Supervision:
    capacities = coach_capacities or {}
    topic_list = topics.values() if isinstance(topics, Mapping) else topics
    topics_by_id = {t.topic_id: t for t in topic_list}
    resolved: dict[tuple[str, str], str | None] = {}
    loads: dict[str, int] = {}
    pending: list[tuple[Assignment, Topic]] = []
    warnings: list[AttributionWarning] = []
    for assignment in assignments:
        topic = topics_by_id.get(assignment.topic_id)
        if topic is None:
            continue
        recorded = assignment.coach_id or None
        key = (assignment.student_id, assignment.topic_id)
        if recorded is not None and recorded in topic.coach_ids:
            coach: str | None = recorded
        elif len(topic.coach_ids) > 1:
            pending.append((assignment, topic))
            continue
        else:
            coach = topic.coach_ids[0] if topic.coach_ids else None
            if recorded is not None:
                warnings.append(
                    AttributionWarning(
                        NOT_SUPERVISING, assignment.student_id, topic.topic_id, recorded, coach
                    )
                )
        resolved[key] = coach
        if coach is not None:
            loads[coach] = loads.get(coach, 0) + 1
    pending.sort(key=lambda pair: pair[0].student_id)
    for assignment, topic in pending:
        after = {cid: loads.get(cid, 0) + 1 for cid in topic.coach_ids}
        coach = coach_with_room(topic.coach_ids, after, capacities)
        assert coach is not None
        resolved[(assignment.student_id, assignment.topic_id)] = coach
        loads[coach] = loads.get(coach, 0) + 1
        recorded = assignment.coach_id or None
        warnings.append(
            AttributionWarning(
                NOT_SUPERVISING if recorded is not None else INFERRED_COACH,
                assignment.student_id,
                topic.topic_id,
                recorded,
                coach,
            )
        )
    warnings.sort(key=lambda w: (w.student_id, w.topic_id))
    return Supervision(resolved, tuple(warnings))


def supervising_coaches(
    assignment: Assignment, topic: Topic, supervision: Supervision | None = None
) -> tuple[str, ...]:
    return (supervision or _NO_CONTEXT).coaches_of(assignment, topic)


def primary_coach(
    assignment: Assignment, topic: Topic | None, supervision: Supervision | None = None
) -> str | None:
    if topic is None:
        return assignment.coach_id or None
    return (supervision or _NO_CONTEXT).coach_of(assignment, topic)


def coach_loads(
    assignments: Iterable[Assignment],
    topics: Sequence[Topic],
    coach_capacities: Mapping[str, int] | None = None,
) -> dict[str, int]:
    rows = list(assignments)
    supervision = resolve_supervision(rows, topics, coach_capacities)
    topics_by_id = {t.topic_id: t for t in topics}
    loads: dict[str, int] = {}
    for assignment in rows:
        topic = topics_by_id.get(assignment.topic_id)
        if topic is None:
            continue
        for coach_id in supervising_coaches(assignment, topic, supervision):
            loads[coach_id] = loads.get(coach_id, 0) + 1
    return loads
