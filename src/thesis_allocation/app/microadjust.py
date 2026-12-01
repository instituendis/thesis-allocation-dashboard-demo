from __future__ import annotations

import dataclasses
from collections.abc import Iterable

from thesis_allocation.engine.attribution import (
    coach_with_room,
    resolve_supervision,
    supervising_coaches,
)
from thesis_allocation.engine.config import CostConfig
from thesis_allocation.engine.costs import compute_costs
from thesis_allocation.engine.entities import Assignment, Student, Topic, is_unconstrained
from thesis_allocation.engine.prefs import rank_of


def _full_members(
    members: Iterable[str],
    loads: dict[str, int],
    coach_capacities: dict[str, int],
) -> list[str]:
    return [
        cid
        for cid in members
        if coach_capacities.get(cid) is not None
        and not is_unconstrained(coach_capacities[cid])
        and loads.get(cid, 0) > coach_capacities[cid]
    ]


@dataclasses.dataclass(frozen=True)
class MovePreview:
    student_id: str
    topic_id: str
    new_rank: int | None
    new_cost: int
    fill_before: int
    fill_after: int
    moving_away: bool
    coach_after: dict[str, int]
    full_members: list[str]
    chosen_coach: str | None
    auto_coach: str | None
    banned: bool
    topic_overflow: bool
    all_coaches_full: bool


def preview_move(
    assignments: Iterable[Assignment],
    student: Student,
    topic: Topic,
    topics: dict[str, Topic],
    coach_capacities: dict[str, int],
    costs: CostConfig,
    *,
    coach_id: str | None = None,
) -> MovePreview:
    rows = list(assignments)
    supervision = resolve_supervision(rows, topics, coach_capacities)
    topic_fills: dict[str, int] = {}
    coach_fills: dict[str, int] = {}
    current: Assignment | None = None
    for a in rows:
        topic_fills[a.topic_id] = topic_fills.get(a.topic_id, 0) + 1
        if a.student_id == student.student_id:
            current = a
        assigned_topic = topics.get(a.topic_id)
        if assigned_topic is not None:
            for cid in supervising_coaches(a, assigned_topic, supervision):
                coach_fills[cid] = coach_fills.get(cid, 0) + 1

    topic_id = topic.topic_id
    new_rank = rank_of(student, topic_id, mode=costs.tier_rank_mode)
    new_cost = compute_costs(student, topics, costs).get(topic_id, costs.unranked_cost)
    fill_before = topic_fills.get(topic_id, 0)
    moving_away = current is not None and current.topic_id == topic_id
    fill_after = fill_before if moving_away else fill_before + 1

    current_coaches: tuple[str, ...] = ()
    if current is not None and not moving_away:
        current_topic = topics.get(current.topic_id)
        if current_topic is not None:
            current_coaches = supervision.coaches_of(current, current_topic)

    members = topic.coach_ids
    coach_after = {
        cid: coach_fills.get(cid, 0) + (0 if moving_away or cid in current_coaches else 1)
        for cid in members
    }
    full_members = _full_members(members, coach_after, coach_capacities)
    auto_coach = coach_with_room(members, coach_after, coach_capacities)
    chosen_coach = coach_id if coach_id in members else auto_coach

    return MovePreview(
        student_id=student.student_id,
        topic_id=topic_id,
        new_rank=new_rank,
        new_cost=new_cost,
        fill_before=fill_before,
        fill_after=fill_after,
        moving_away=moving_away,
        coach_after=coach_after,
        full_members=full_members,
        chosen_coach=chosen_coach,
        auto_coach=auto_coach,
        banned=topic_id in student.banned_topics,
        topic_overflow=not is_unconstrained(topic.capacity) and fill_after > topic.capacity,
        all_coaches_full=bool(members) and len(full_members) == len(members),
    )


@dataclasses.dataclass(frozen=True)
class SwapPreview:
    student_a_id: str
    student_b_id: str
    topic_a_id: str
    topic_b_id: str
    a_rank: int | None
    a_cost: int
    b_rank: int | None
    b_cost: int
    a_rank_before: int | None
    a_cost_before: int
    b_rank_before: int | None
    b_cost_before: int
    fill_a_before: int
    fill_a_after: int
    fill_b_before: int
    fill_b_after: int
    coach_after: dict[str, int]
    full_members: list[str]
    chosen_coach_a: str | None
    chosen_coach_b: str | None
    auto_coach_a: str | None
    auto_coach_b: str | None
    a_banned: bool
    b_banned: bool
    a_topic_overflow: bool
    b_topic_overflow: bool
    a_all_coaches_full: bool
    b_all_coaches_full: bool


def preview_swap(
    assignments: Iterable[Assignment],
    student_a: Student,
    student_b: Student,
    topics: dict[str, Topic],
    coach_capacities: dict[str, int],
    costs: CostConfig,
    *,
    coach_id_a: str | None = None,
    coach_id_b: str | None = None,
) -> SwapPreview | None:
    rows = list(assignments)
    a_id, b_id = student_a.student_id, student_b.student_id
    if a_id == b_id:
        return None

    topic_fills: dict[str, int] = {}
    current_a: Assignment | None = None
    current_b: Assignment | None = None
    for a in rows:
        topic_fills[a.topic_id] = topic_fills.get(a.topic_id, 0) + 1
        if a.student_id == a_id:
            current_a = a
        elif a.student_id == b_id:
            current_b = a
    if current_a is None or current_b is None:
        return None

    topic_a_id = current_b.topic_id
    topic_b_id = current_a.topic_id
    a_rank_before = rank_of(student_a, topic_b_id, mode=costs.tier_rank_mode)
    a_cost_before = compute_costs(student_a, topics, costs).get(topic_b_id, costs.unranked_cost)
    b_rank_before = rank_of(student_b, topic_a_id, mode=costs.tier_rank_mode)
    b_cost_before = compute_costs(student_b, topics, costs).get(topic_a_id, costs.unranked_cost)
    a_rank = rank_of(student_a, topic_a_id, mode=costs.tier_rank_mode)
    b_rank = rank_of(student_b, topic_b_id, mode=costs.tier_rank_mode)
    a_cost = compute_costs(student_a, topics, costs).get(topic_a_id, costs.unranked_cost)
    b_cost = compute_costs(student_b, topics, costs).get(topic_b_id, costs.unranked_cost)

    topic_a = topics.get(topic_a_id)
    topic_b = topics.get(topic_b_id)
    members_a = topic_a.coach_ids if topic_a is not None else ()
    members_b = topic_b.coach_ids if topic_b is not None else ()
    members = tuple(dict.fromkeys([*members_a, *members_b]))

    def swapped_rows(coach_a: str | None, coach_b: str | None) -> tuple[Assignment, ...]:
        return (
            Assignment(
                student_id=a_id,
                topic_id=topic_a_id,
                preference_rank=a_rank,
                effective_cost=a_cost,
                forced=student_a.forced_topic == topic_a_id,
                coach_id=coach_a,
            ),
            Assignment(
                student_id=b_id,
                topic_id=topic_b_id,
                preference_rank=b_rank,
                effective_cost=b_cost,
                forced=student_b.forced_topic == topic_b_id,
                coach_id=coach_b,
            ),
        )

    others = [a for a in rows if a.student_id not in (a_id, b_id)]
    blank_a, blank_b = swapped_rows(None, None)
    auto = resolve_supervision([*others, blank_a, blank_b], topics, coach_capacities)
    auto_coach_a = auto.coach_of(blank_a, topic_a) if topic_a is not None else None
    auto_coach_b = auto.coach_of(blank_b, topic_b) if topic_b is not None else None
    chosen_coach_a = coach_id_a if coach_id_a in members_a else auto_coach_a
    chosen_coach_b = coach_id_b if coach_id_b in members_b else auto_coach_b

    swapped = swapped_rows(chosen_coach_a, chosen_coach_b)
    post = [*others, *swapped]
    post_supervision = resolve_supervision(post, topics, coach_capacities)

    post_fills: dict[str, int] = {}
    post_loads: dict[str, int] = {}
    for a in post:
        post_fills[a.topic_id] = post_fills.get(a.topic_id, 0) + 1
        assigned_topic = topics.get(a.topic_id)
        if assigned_topic is not None:
            for cid in supervising_coaches(a, assigned_topic, post_supervision):
                post_loads[cid] = post_loads.get(cid, 0) + 1

    def hypothetical(side_members: tuple[str, ...], chosen: str | None) -> dict[str, int]:
        return {cid: post_loads.get(cid, 0) + (0 if cid == chosen else 1) for cid in side_members}

    full_a = _full_members(members_a, hypothetical(members_a, chosen_coach_a), coach_capacities)
    full_b = _full_members(members_b, hypothetical(members_b, chosen_coach_b), coach_capacities)

    return SwapPreview(
        student_a_id=a_id,
        student_b_id=b_id,
        topic_a_id=topic_a_id,
        topic_b_id=topic_b_id,
        a_rank=a_rank,
        a_cost=a_cost,
        b_rank=b_rank,
        b_cost=b_cost,
        a_rank_before=a_rank_before,
        a_cost_before=a_cost_before,
        b_rank_before=b_rank_before,
        b_cost_before=b_cost_before,
        fill_a_before=topic_fills.get(topic_a_id, 0),
        fill_a_after=post_fills.get(topic_a_id, 0),
        fill_b_before=topic_fills.get(topic_b_id, 0),
        fill_b_after=post_fills.get(topic_b_id, 0),
        coach_after={cid: post_loads.get(cid, 0) for cid in members},
        full_members=_full_members(members, post_loads, coach_capacities),
        chosen_coach_a=chosen_coach_a,
        chosen_coach_b=chosen_coach_b,
        auto_coach_a=auto_coach_a,
        auto_coach_b=auto_coach_b,
        a_banned=topic_a_id in student_a.banned_topics,
        b_banned=topic_b_id in student_b.banned_topics,
        a_topic_overflow=(
            topic_a is not None
            and not is_unconstrained(topic_a.capacity)
            and post_fills.get(topic_a_id, 0) > topic_a.capacity
        ),
        b_topic_overflow=(
            topic_b is not None
            and not is_unconstrained(topic_b.capacity)
            and post_fills.get(topic_b_id, 0) > topic_b.capacity
        ),
        a_all_coaches_full=bool(members_a) and len(full_a) == len(members_a),
        b_all_coaches_full=bool(members_b) and len(full_b) == len(members_b),
    )
