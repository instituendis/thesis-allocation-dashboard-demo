from __future__ import annotations

from dataclasses import dataclass

import networkx as nx

from thesis_allocation.engine.entities import (
    Assignment,
    Coach,
    Student,
    Topic,
    is_unconstrained,
)
from thesis_allocation.engine.prefs import rank_of, ranked_topics

DEFAULT_THRESHOLDS: tuple[int, ...] = (1, 2, 3)


@dataclass(frozen=True)
class RankCeiling:
    max_rank: int
    achievable: int
    achieved: int

    @property
    def gap(self) -> int:
        return max(0, self.achievable - self.achieved)


def max_students_within_rank(
    students: list[Student],
    topics: list[Topic],
    coaches: list[Coach],
    max_rank: int,
    *,
    mode: str = "competition",
) -> int:
    topics_by_id = {t.topic_id: t for t in topics}
    coach_capacity = {
        c.coach_id: (None if is_unconstrained(c.capacity) else c.capacity) for c in coaches
    }
    topic_capacity = {t.topic_id: t.capacity for t in topics}

    fixed_count = 0
    modelled: list[tuple[Student, list[str]]] = []
    for student in students:
        banned = set(student.banned_topics)
        forced = student.forced_topic
        if forced is not None and forced in topics_by_id and forced not in banned:
            rank = rank_of(student, forced, mode=mode)
            if rank is not None and rank <= max_rank:
                fixed_count += 1
            topic_capacity[forced] -= 1
            for coach_id in topics_by_id[forced].coach_ids:
                if coach_capacity.get(coach_id) is not None:
                    coach_capacity[coach_id] -= 1
            continue
        options = [
            tid
            for rank, tid in ranked_topics(student, mode=mode)
            if rank <= max_rank
            if tid in topics_by_id and tid not in banned
        ]
        if options:
            modelled.append((student, options))

    if not modelled:
        return fixed_count

    graph = nx.DiGraph()
    for student, options in modelled:
        node = f"s:{student.student_id}"
        graph.add_edge("source", node, capacity=1)
        for tid in dict.fromkeys(options):
            graph.add_edge(node, f"t:{tid}", capacity=1)
    for tid, topic in topics_by_id.items():
        capacity = max(0, topic_capacity[tid])
        graph.add_edge(f"t:{tid}", f"tc:{tid}", capacity=capacity)
        for coach_id in topic.coach_ids:
            coach_node = f"c:{coach_id}"
            graph.add_edge(f"tc:{tid}", coach_node)
            limit = coach_capacity.get(coach_id)
            if limit is None:
                graph.add_edge(coach_node, "sink")
            else:
                graph.add_edge(coach_node, "sink", capacity=max(0, limit))
    if "sink" not in graph:
        return fixed_count
    flow = nx.maximum_flow_value(graph, "source", "sink")
    return fixed_count + int(round(flow))


def satisfaction_ceilings(
    students: list[Student],
    topics: list[Topic],
    coaches: list[Coach],
    assignments: list[Assignment],
    thresholds: tuple[int, ...] = DEFAULT_THRESHOLDS,
    *,
    mode: str = "competition",
) -> list[RankCeiling]:
    out: list[RankCeiling] = []
    for k in thresholds:
        achievable = max_students_within_rank(students, topics, coaches, k, mode=mode)
        achieved = sum(
            1 for a in assignments if a.preference_rank is not None and 1 <= a.preference_rank <= k
        )
        out.append(RankCeiling(max_rank=k, achievable=achievable, achieved=achieved))
    return out
