from __future__ import annotations

from dataclasses import dataclass

from thesis_allocation.engine.config import CostConfig
from thesis_allocation.engine.entities import Coach, Department, Student, Topic, is_unconstrained
from thesis_allocation.engine.prefs import ranked_topics


@dataclass(frozen=True)
class DemandStats:
    topic_demand: dict[str, dict[str, int]]
    coach_demand: dict[str, dict[str, int | None]]
    department_demand: dict[str, dict[str, int | None]]


def compute_demand(
    students: list[Student],
    topics: list[Topic],
    coaches: list[Coach],
    departments: list[Department],
    *,
    costs: CostConfig | None = None,
) -> DemandStats:
    topic_demand, coach_demand, department_demand = _demand_bundle(
        students,
        topics,
        coaches,
        departments,
        assigned_per_topic={},
        assigned_per_coach={},
        first_choice_assigned={},
        served_first_choice=set(),
        mode=(costs if costs is not None else CostConfig()).tier_rank_mode,
    )
    return DemandStats(
        topic_demand=topic_demand,
        coach_demand=coach_demand,
        department_demand=department_demand,
    )


def _demand_bundle(
    students: list[Student],
    topics: list[Topic],
    coaches: list[Coach],
    departments: list[Department],
    *,
    assigned_per_topic: dict[str, int],
    assigned_per_coach: dict[str, int],
    first_choice_assigned: dict[str, int],
    served_first_choice: set[str],
    mode: str = "competition",
) -> tuple[
    dict[str, dict[str, int]],
    dict[str, dict[str, int | None]],
    dict[str, dict[str, int | None]],
]:
    topic_demand = _count_topic_demand(
        students, topics, assigned_per_topic, first_choice_assigned, served_first_choice, mode=mode
    )
    coach_grouping = _coach_grouping(topics, coaches)
    department_grouping = _department_grouping(topics, departments)
    coach_demand = _aggregate_demand(topic_demand, *coach_grouping)
    for cid, bucket in coach_demand.items():
        bucket["assigned"] = assigned_per_coach.get(cid, 0)
    department_demand = _aggregate_demand(topic_demand, *department_grouping)
    coach_unmet = _group_unmet(students, coach_grouping[0], served_first_choice, mode=mode)
    department_unmet = _group_unmet(
        students, department_grouping[0], served_first_choice, mode=mode
    )
    for cid, unmet in coach_unmet.items():
        coach_demand[cid]["unmet_first_choice"] = unmet
    for did, unmet in department_unmet.items():
        department_demand[did]["unmet_first_choice"] = unmet
    return topic_demand, coach_demand, department_demand


def _count_topic_demand(
    students: list[Student],
    topics: list[Topic],
    assigned_per_topic: dict[str, int],
    first_choice_assigned: dict[str, int],
    served_first_choice: set[str],
    *,
    mode: str = "competition",
) -> dict[str, dict[str, int]]:
    topic_demand: dict[str, dict[str, int]] = {
        t.topic_id: {
            "first_choice": 0,
            "top3_requests": 0,
            "requests": 0,
            "assigned": assigned_per_topic.get(t.topic_id, 0),
            "capacity": None if is_unconstrained(t.capacity) else t.capacity,
            "first_choice_assigned": first_choice_assigned.get(t.topic_id, 0),
            "unmet_first_choice": 0,
        }
        for t in sorted(topics, key=lambda t: t.topic_id)
    }
    for student in students:
        requested: set[str] = set()
        for position, topic_id in ranked_topics(student, mode=mode):
            bucket = topic_demand.get(topic_id)
            if bucket is None or topic_id in requested:
                continue
            requested.add(topic_id)
            bucket["requests"] += 1
            if position <= 3:
                bucket["top3_requests"] += 1
            if position == 1:
                bucket["first_choice"] += 1
                if student.student_id not in served_first_choice:
                    bucket["unmet_first_choice"] += 1
    for bucket in topic_demand.values():
        bucket["unmet_first_choice"] = max(0, bucket["unmet_first_choice"])
    return topic_demand


def _coach_grouping(
    topics: list[Topic], coaches: list[Coach]
) -> tuple[dict[str, list[str]], dict[str, int | None]]:
    return (
        {c.coach_id: [t.topic_id for t in topics if c.coach_id in t.coach_ids] for c in coaches},
        {c.coach_id: (None if is_unconstrained(c.capacity) else c.capacity) for c in coaches},
    )


def _department_grouping(
    topics: list[Topic], departments: list[Department]
) -> tuple[dict[str, list[str]], dict[str, int | None]]:
    return (
        {
            d.department_id: [t.topic_id for t in topics if t.department_id == d.department_id]
            for d in departments
        },
        {
            d.department_id: (
                None
                if any(
                    is_unconstrained(t.capacity)
                    for t in topics
                    if t.department_id == d.department_id
                )
                else sum(t.capacity for t in topics if t.department_id == d.department_id)
            )
            for d in departments
        },
    )


def _group_unmet(
    students: list[Student],
    members: dict[str, list[str]],
    served_first_choice: set[str],
    *,
    mode: str = "competition",
) -> dict[str, int]:
    member_sets = {gid: set(ids) for gid, ids in members.items()}
    out = dict.fromkeys(members, 0)
    for student in students:
        if student.student_id in served_first_choice:
            continue
        rank1 = {tid for rank, tid in ranked_topics(student, mode=mode) if rank == 1}
        for gid, ids in member_sets.items():
            if rank1 & ids:
                out[gid] += 1
    return out


def _aggregate_demand(
    topic_demand: dict[str, dict[str, int]],
    members: dict[str, list[str]],
    capacities: dict[str, int | None],
) -> dict[str, dict[str, int | None]]:
    keys = (
        "first_choice",
        "top3_requests",
        "requests",
        "first_choice_assigned",
        "unmet_first_choice",
        "assigned",
    )
    out: dict[str, dict[str, int | None]] = {}
    for gid in sorted(members):
        bucket: dict[str, int | None] = dict.fromkeys(keys, 0)
        for tid in members[gid]:
            source = topic_demand.get(tid)
            if source is None:
                continue
            for key in keys:
                bucket[key] = int(bucket[key] or 0) + int(source.get(key, 0))
        bucket["n_topics"] = len(members[gid])
        bucket["capacity"] = capacities.get(gid)
        out[gid] = bucket
    return out
