from __future__ import annotations

from dataclasses import dataclass, field

from thesis_allocation.engine.entities import Assignment
from thesis_allocation.engine.fills import Fills
from thesis_allocation.vocabulary import RankCounts


@dataclass
class SolverResult:
    assignments: list[Assignment]
    unassigned: list[tuple[str, str]]
    status: str
    objective: float | None
    solve_time_sec: float
    diagnostics: Fills
    epsilon_phase2: bool = False
    leximin_applied: bool = False
    leximin_passes: int = 0


def empty_cohort_note(status: str, n_assigned: int, objective: float | None) -> str | None:
    if status != "optimal" or n_assigned:
        return None
    note = "no student was eligible for a topic"
    if objective:
        note += "; the objective is the penalty for the minimums and targets that stay unmet"
    return note


@dataclass
class AllocationMetrics:
    n_students: int
    n_assigned: int
    n_unassigned: int
    rank_distribution: RankCounts
    mean_rank: float | None
    top1_pct: float | None
    top3_pct: float | None
    cost_mean: float
    cost_std: float
    gini_effective_cost: float
    gini_note: str
    per_department: dict[str, dict]
    per_topic: dict[str, dict]
    per_coach: dict[str, dict]
    students_off_preferences: list[str] = field(default_factory=list)
    n_tied_assignments: int = 0
    tied_counts: RankCounts = field(default_factory=dict)
    coach_attribution_warnings: list[str] = field(default_factory=list)
