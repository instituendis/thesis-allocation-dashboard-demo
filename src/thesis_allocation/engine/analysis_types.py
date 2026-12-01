from __future__ import annotations

from dataclasses import dataclass, field

from thesis_allocation.vocabulary import RankCounts


@dataclass(frozen=True)
class SatisfactionStats:
    n_assigned: int
    n_unassigned: int
    forced: int
    rank_counts: RankCounts
    top1_pct: float
    top2_pct: float
    top3_pct: float
    ranked_pct: float
    unranked_pct: float
    mean_rank: float | None
    median_rank: float | None
    n_tied_assignments: int = 0
    tied_counts: RankCounts = field(default_factory=dict)


@dataclass(frozen=True)
class CostStats:
    mean: float
    median: float
    std: float
    cv: float
    minimum: int
    maximum: int
    gini: float


@dataclass(frozen=True)
class FairnessStats:
    gini_cost: float
    gini_topic_load: float
    gini_coach_load: float
    gini_dept_load: float
    balance_topic: float
    balance_coach: float
    balance_dept: float
    preference_fairness: float
    overall_score: float
    worst_rank: int | None = None
    n_bottom: int = 0
    envy_students: int = 0
    envy_pairs: int = 0
    equal_claim_students: int = 0
    equal_claim_pairs: int = 0


@dataclass(frozen=True)
class Bottleneck:
    kind: str
    entity_id: str
    assigned: int
    capacity: int
    unmet_first_choice: int


@dataclass(frozen=True)
class UtilizationEntry:
    assigned: int
    capacity: int | None
    utilization_pct: float | None
    overflow: int
    shortfall: int
    min_capacity: int = 0
    target: int | None = None


@dataclass(frozen=True)
class AnalysisMetrics:
    satisfaction: SatisfactionStats
    cost: CostStats
    fairness: FairnessStats
    per_topic: dict[str, UtilizationEntry]
    per_coach: dict[str, UtilizationEntry]
    per_department: dict[str, UtilizationEntry]
    per_department_ranks: dict[str, RankCounts]
    topic_demand: dict[str, dict[str, int]]
    per_coach_ranks: dict[str, RankCounts] = field(default_factory=dict)
    coach_demand: dict[str, dict[str, int | None]] = field(default_factory=dict)
    department_demand: dict[str, dict[str, int | None]] = field(default_factory=dict)
    bottlenecks: tuple[Bottleneck, ...] = ()
