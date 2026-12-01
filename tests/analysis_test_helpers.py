from __future__ import annotations

from thesis_allocation.engine.entities import Assignment


def assign(sid: str, tid: str, rank: int | None, cost: int, forced: bool = False) -> Assignment:
    return Assignment(
        student_id=sid, topic_id=tid, preference_rank=rank, effective_cost=cost, forced=forced
    )
