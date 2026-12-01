from __future__ import annotations

import statistics

from thesis_allocation.engine.allocation_view import derive_allocation_view
from thesis_allocation.engine.analysis_demand import (
    DemandStats,
    _aggregate_demand,
    _coach_grouping,
    _count_topic_demand,
    _demand_bundle,
    _department_grouping,
    _group_unmet,
    compute_demand,
)
from thesis_allocation.engine.analysis_fairness import (
    _balance,
    _effective_rank,
    equal_claims,
    justified_envy,
)
from thesis_allocation.engine.analysis_types import (
    AnalysisMetrics,
    Bottleneck,
    CostStats,
    FairnessStats,
    SatisfactionStats,
    UtilizationEntry,
)
from thesis_allocation.engine.config import CostConfig
from thesis_allocation.engine.entities import (
    Assignment,
    Coach,
    Department,
    Student,
    Topic,
    is_unconstrained,
)
from thesis_allocation.engine.fills import Fill
from thesis_allocation.engine.metrics import gini
from thesis_allocation.engine.prefs import RANK_BUCKETS, rank_bucket, tier_size
from thesis_allocation.vocabulary import RANKED, UNRANKED_BUCKET, RankCounts

__all__ = [
    "AnalysisMetrics",
    "Bottleneck",
    "CostStats",
    "DemandStats",
    "FairnessStats",
    "SatisfactionStats",
    "UtilizationEntry",
    "_aggregate_demand",
    "_balance",
    "_coach_grouping",
    "_count_topic_demand",
    "_demand_bundle",
    "_department_grouping",
    "_effective_rank",
    "_group_unmet",
    "_utilization_entry",
    "compute_analysis",
    "compute_demand",
    "equal_claims",
    "justified_envy",
]


def _utilization_entry(fill: Fill) -> UtilizationEntry:
    capacity = fill.capacity
    known = fill.bounded and capacity is not None
    return UtilizationEntry(
        assigned=fill.assigned,
        capacity=capacity if known else None,
        utilization_pct=100.0 * fill.assigned / capacity if known and capacity > 0 else None,
        overflow=fill.overflow,
        shortfall=fill.shortfall,
        min_capacity=fill.min_capacity,
        target=fill.target,
    )


def compute_analysis(
    students: list[Student],
    topics: list[Topic],
    coaches: list[Coach],
    departments: list[Department],
    assignments: list[Assignment],
    *,
    costs: CostConfig | None = None,
) -> AnalysisMetrics:
    mode = (costs if costs is not None else CostConfig()).tier_rank_mode
    topics_by_id = {t.topic_id: t for t in topics}
    assigned_ids = {a.student_id for a in assignments}
    n_assigned = len(assignments)

    def _pct(count: int) -> float:
        return 100.0 * count / n_assigned if n_assigned else 0.0

    rank_counts: RankCounts = dict.fromkeys(RANK_BUCKETS, 0)
    tied_counts: RankCounts = dict.fromkeys(RANK_BUCKETS, 0)
    n_tied = 0
    ranked: list[int] = []
    n_forced = 0
    students_by_id = {s.student_id: s for s in students}
    for assignment in assignments:
        rank_counts[rank_bucket(assignment.preference_rank)] += 1
        student = students_by_id.get(assignment.student_id)
        if student is not None and tier_size(student, assignment.topic_id) > 1:
            n_tied += 1
            tied_counts[rank_bucket(assignment.preference_rank)] += 1
        if assignment.preference_rank in RANKED:
            ranked.append(assignment.preference_rank)
        if assignment.forced:
            n_forced += 1

    top1 = rank_counts["1"]
    top3 = top1 + rank_counts["2"] + rank_counts["3"]
    satisfaction = SatisfactionStats(
        n_assigned=n_assigned,
        n_unassigned=sum(1 for s in students if s.student_id not in assigned_ids),
        forced=n_forced,
        rank_counts=rank_counts,
        top1_pct=_pct(top1),
        top2_pct=_pct(top1 + rank_counts["2"]),
        top3_pct=_pct(top3),
        ranked_pct=_pct(n_assigned - rank_counts[UNRANKED_BUCKET]),
        unranked_pct=_pct(rank_counts[UNRANKED_BUCKET]),
        mean_rank=statistics.fmean(ranked) if ranked else None,
        median_rank=statistics.median(ranked) if ranked else None,
        n_tied_assignments=n_tied,
        tied_counts=tied_counts,
    )

    cost_values = [a.effective_cost for a in assignments]
    cost_mean = statistics.fmean(cost_values) if cost_values else 0.0
    cost_std = statistics.stdev(cost_values) if len(cost_values) > 1 else 0.0
    cost_gini = gini(cost_values)
    cost = CostStats(
        mean=cost_mean,
        median=statistics.median(cost_values) if cost_values else 0.0,
        std=cost_std,
        cv=cost_std / cost_mean if cost_mean > 0 else 0.0,
        minimum=min(cost_values) if cost_values else 0,
        maximum=max(cost_values) if cost_values else 0,
        gini=cost_gini,
    )

    view = derive_allocation_view(
        topics, coaches, assignments, departments=departments, students=students, costs=costs
    )
    fills = view.fills
    assigned_per_topic = {tid: f.assigned for tid, f in fills.topics.items()}
    assigned_per_coach = {cid: f.assigned for cid, f in fills.coaches.items()}
    assigned_per_dept = {did: f.assigned for did, f in fills.departments.items()}

    topic_loads = [assigned_per_topic[t.topic_id] for t in topics]
    coach_loads = [assigned_per_coach[c.coach_id] for c in coaches]
    dept_loads = [assigned_per_dept[d.department_id] for d in departments]
    balance_topic = _balance(topic_loads)
    balance_coach = _balance(coach_loads)
    balance_dept = _balance(dept_loads)

    preference_fairness = top3 / n_assigned if n_assigned else 0.0
    envy_students, envy_pairs = justified_envy(students, assignments, mode=mode)
    equal_students, equal_pairs = equal_claims(students, assignments, mode=mode)
    fairness = FairnessStats(
        gini_cost=cost_gini,
        gini_topic_load=gini(topic_loads),
        gini_coach_load=gini(coach_loads),
        gini_dept_load=gini(dept_loads),
        balance_topic=balance_topic,
        balance_coach=balance_coach,
        balance_dept=balance_dept,
        preference_fairness=preference_fairness,
        overall_score=(
            0.15 * (1.0 - cost_gini)
            + 0.30 * preference_fairness
            + 0.20 * balance_topic
            + 0.15 * balance_coach
            + 0.20 * balance_dept
        ),
        worst_rank=max(ranked) if ranked else None,
        n_bottom=rank_counts["4"] + rank_counts["5"] + rank_counts[UNRANKED_BUCKET],
        envy_students=envy_students,
        envy_pairs=envy_pairs,
        equal_claim_students=equal_students,
        equal_claim_pairs=equal_pairs,
    )

    per_topic = {tid: _utilization_entry(fills.topics[tid]) for tid in sorted(fills.topics)}
    per_coach = {cid: _utilization_entry(fills.coaches[cid]) for cid in sorted(fills.coaches)}
    per_department = {
        did: _utilization_entry(fills.departments[did]) for did in sorted(fills.departments)
    }

    dept_ranks: dict[str, RankCounts] = {
        d.department_id: dict.fromkeys(RANK_BUCKETS, 0) for d in departments
    }
    coach_ranks: dict[str, RankCounts] = {
        c.coach_id: dict.fromkeys(RANK_BUCKETS, 0) for c in coaches
    }
    first_choice_assigned: dict[str, int] = {t.topic_id: 0 for t in topics}
    for assignment in assignments:
        topic = topics_by_id.get(assignment.topic_id)
        if topic is None:
            continue
        key = rank_bucket(assignment.preference_rank)
        if topic.department_id in dept_ranks:
            dept_ranks[topic.department_id][key] += 1
        for coach_id in view.coaches_of(assignment):
            if coach_id in coach_ranks:
                coach_ranks[coach_id][key] += 1
        if assignment.preference_rank == 1:
            first_choice_assigned[topic.topic_id] += 1
    per_department_ranks = {did: dept_ranks[did] for did in sorted(dept_ranks)}
    per_coach_ranks = {cid: coach_ranks[cid] for cid in sorted(coach_ranks)}

    served_first_choice = {a.student_id for a in assignments if a.preference_rank == 1}
    topic_demand, coach_demand, department_demand = _demand_bundle(
        students,
        topics,
        coaches,
        departments,
        assigned_per_topic=assigned_per_topic,
        assigned_per_coach=assigned_per_coach,
        first_choice_assigned=first_choice_assigned,
        served_first_choice=served_first_choice,
        mode=mode,
    )

    bottlenecks: list[Bottleneck] = []
    for tid, bucket in topic_demand.items():
        capacity = bucket["capacity"]
        if capacity is None or is_unconstrained(capacity):
            continue
        if bucket["assigned"] >= capacity and bucket["unmet_first_choice"] > 0:
            bottlenecks.append(
                Bottleneck(
                    "topic",
                    tid,
                    bucket["assigned"],
                    capacity,
                    bucket["unmet_first_choice"],
                )
            )
    for cid, bucket in coach_demand.items():
        capacity = bucket["capacity"]
        if capacity is None:
            continue
        unmet = int(bucket["unmet_first_choice"] or 0)
        if int(bucket["assigned"] or 0) >= capacity and unmet > 0:
            bottlenecks.append(
                Bottleneck(
                    "coach",
                    cid,
                    int(bucket["assigned"] or 0),
                    capacity,
                    unmet,
                )
            )
    bottlenecks.sort(key=lambda b: (-b.unmet_first_choice, b.kind, b.entity_id))

    return AnalysisMetrics(
        satisfaction=satisfaction,
        cost=cost,
        fairness=fairness,
        per_topic=per_topic,
        per_coach=per_coach,
        per_department=per_department,
        per_department_ranks=per_department_ranks,
        topic_demand=topic_demand,
        per_coach_ranks=per_coach_ranks,
        coach_demand=coach_demand,
        department_demand=department_demand,
        bottlenecks=tuple(bottlenecks),
    )
