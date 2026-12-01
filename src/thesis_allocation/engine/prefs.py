from __future__ import annotations

from thesis_allocation.engine.config import TIE_COST_POLICIES, TIER_RANK_MODES
from thesis_allocation.engine.entities import Student
from thesis_allocation.vocabulary import RANK_BUCKETS, rank_bucket

__all__ = [
    "RANK_BUCKETS",
    "TIER_RANK_MODES",
    "TIE_COST_POLICIES",
    "preference_ranks",
    "rank_bucket",
    "rank_cost",
    "rank_of",
    "ranked_topics",
    "tie_slots",
    "tier_size",
]


def preference_ranks(student: Student, *, mode: str = "competition") -> tuple[int, ...]:
    if mode not in TIER_RANK_MODES:
        raise ValueError(f"mode must be one of {', '.join(TIER_RANK_MODES)}")
    n = len(student.preferences)
    tiers = student.pref_tiers
    if len(tiers) != n:
        return tuple(range(1, n + 1))
    if mode == "dense":
        dense = {tier: rank for rank, tier in enumerate(sorted(set(tiers)), start=1)}
        return tuple(dense[tier] for tier in tiers)
    return tuple(1 + sum(1 for other in tiers if other < tier) for tier in tiers)


def rank_of(student: Student, topic_id: str, *, mode: str = "competition") -> int | None:
    try:
        position = student.preferences.index(topic_id)
    except ValueError:
        return None
    return preference_ranks(student, mode=mode)[position]


def ranked_topics(student: Student, *, mode: str = "competition") -> list[tuple[int, str]]:
    return list(zip(preference_ranks(student, mode=mode), student.preferences, strict=True))


def tie_slots(student: Student, rank: int, *, mode: str = "competition") -> int:
    return sum(1 for r in preference_ranks(student, mode=mode) if r == rank)


def tier_size(student: Student, topic_id: str) -> int:
    try:
        position = student.preferences.index(topic_id)
    except ValueError:
        return 1
    tiers = student.pref_tiers
    if len(tiers) != len(student.preferences):
        return 1
    tier = tiers[position]
    return sum(1 for other in tiers if other == tier)


def rank_cost(
    student: Student,
    rank: int,
    rank_costs: tuple[int, ...],
    policy: str,
    *,
    mode: str = "competition",
) -> int | None:
    slots = [
        rank_costs[i - 1]
        for i in range(rank, rank + tie_slots(student, rank, mode=mode))
        if i <= len(rank_costs)
    ]
    if not slots:
        return None
    if policy == "worst":
        return max(slots)
    if policy == "average":
        return round(sum(slots) / len(slots))
    return slots[0]
