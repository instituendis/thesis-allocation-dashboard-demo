from __future__ import annotations

import statistics

from thesis_allocation.engine.entities import Assignment, Student
from thesis_allocation.engine.prefs import rank_of, ranked_topics
from thesis_allocation.vocabulary import RANKED


def _balance(loads: list[int]) -> float:
    if not loads:
        return 1.0
    mean = statistics.fmean(loads)
    if mean == 0 or len(set(loads)) < 2:
        return 1.0
    return max(0.0, 1.0 - statistics.stdev(loads) / mean)


def _effective_rank(rank: int | None) -> int:
    return rank if rank in RANKED else len(RANKED) + 1


def justified_envy(
    students: list[Student], assignments: list[Assignment], *, mode: str = "competition"
) -> tuple[int, int]:
    by_student = {a.student_id: a for a in assignments}
    holders: dict[str, list[tuple[str, int, bool]]] = {}
    for a in assignments:
        holders.setdefault(a.topic_id, []).append(
            (a.student_id, _effective_rank(a.preference_rank), a.forced)
        )
    enviers = 0
    pairs = 0
    for student in students:
        own = by_student.get(student.student_id)
        own_rank = _effective_rank(own.preference_rank) if own is not None else 6
        banned = set(student.banned_topics)
        envies = 0
        for position, topic_id in ranked_topics(student, mode=mode):
            if position >= own_rank or topic_id in banned:
                continue
            for sid, their_rank, forced in holders.get(topic_id, []):
                if sid == student.student_id or forced:
                    continue
                if their_rank > position:
                    envies += 1
        if envies:
            enviers += 1
            pairs += envies
    return enviers, pairs


def equal_claims(
    students: list[Student], assignments: list[Assignment], *, mode: str = "competition"
) -> tuple[int, int]:
    by_student = {s.student_id: s for s in students}
    holders: dict[str, list[tuple[str, bool]]] = {}
    got: dict[str, set[str]] = {}
    for a in assignments:
        holders.setdefault(a.topic_id, []).append((a.student_id, a.forced))
        got.setdefault(a.student_id, set()).add(a.topic_id)
    claimants = 0
    pairs = 0
    for student in students:
        mine = got.get(student.student_id, set())
        banned = set(student.banned_topics)
        claims = 0
        for position, topic_id in ranked_topics(student, mode=mode):
            if topic_id in banned:
                continue
            for sid, forced in holders.get(topic_id, []):
                if sid == student.student_id or forced:
                    continue
                holder = by_student.get(sid)
                their_rank = rank_of(holder, topic_id, mode=mode) if holder is not None else None
                if their_rank == position and topic_id not in mine:
                    claims += 1
        if claims:
            claimants += 1
            pairs += claims
    return claimants, pairs
