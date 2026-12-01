from __future__ import annotations

from collections.abc import Iterable

from thesis_allocation.engine.config import CostConfig
from thesis_allocation.engine.entities import Student, Topic
from thesis_allocation.engine.prefs import rank_cost, rank_of, ranked_topics


def compute_costs(student: Student, topics: dict[str, Topic], cfg: CostConfig) -> dict[str, int]:
    banned = set(student.banned_topics)
    costs: dict[str, int] = {}

    for rank, topic_id in ranked_topics(student, mode=cfg.tier_rank_mode):
        if topic_id in banned or topic_id not in topics:
            continue
        cost = rank_cost(student, rank, cfg.rank_costs, cfg.tie_cost, mode=cfg.tier_rank_mode)
        costs[topic_id] = cfg.unranked_cost if cost is None else cost

    if cfg.allow_unranked:
        for topic_id in topics:
            if topic_id in costs or topic_id in banned:
                continue
            costs[topic_id] = cfg.unranked_cost

    for topic_id, cost in student.cost_overrides.items():
        if topic_id in topics and topic_id not in banned:
            costs[topic_id] = cost

    return costs


def tiebreak_scale(n_students: int) -> float:
    return 1 / (4 * n_students)


def tiebreak_offsets(
    student: Student, topic_ids: Iterable[str], *, scale: float, mode: str = "competition"
) -> dict[str, float]:
    offsets: dict[str, float] = {}
    for topic_id in topic_ids:
        rank = rank_of(student, topic_id, mode=mode)
        if rank is not None:
            offsets[topic_id] = -scale / rank
    return offsets
