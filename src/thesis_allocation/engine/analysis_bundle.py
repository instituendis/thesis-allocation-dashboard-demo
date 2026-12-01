from __future__ import annotations

from dataclasses import dataclass

from thesis_allocation.engine.allocation_view import AllocationView, derive_allocation_view
from thesis_allocation.engine.analysis import AnalysisMetrics, compute_analysis
from thesis_allocation.engine.bounds import RankCeiling, satisfaction_ceilings
from thesis_allocation.engine.config import AllocationConfig
from thesis_allocation.engine.entities import Assignment, Coach, Department, Student, Topic
from thesis_allocation.engine.explain import StudentExplanation, explain_allocation
from thesis_allocation.engine.metrics import compute_metrics
from thesis_allocation.engine.results import AllocationMetrics


@dataclass(frozen=True)
class AllocationAnalysis:
    analysis: AnalysisMetrics
    metrics: AllocationMetrics
    ceilings: list[RankCeiling]
    explanations: dict[str, StudentExplanation]
    view: AllocationView


def analyse_allocation(
    students: list[Student],
    topics: list[Topic],
    coaches: list[Coach],
    departments: list[Department],
    assignments: list[Assignment],
    cfg: AllocationConfig,
    *,
    epsilon_phase2: bool = False,
    leximin_applied: bool = False,
) -> AllocationAnalysis:
    costs = cfg.costs
    return AllocationAnalysis(
        analysis=compute_analysis(students, topics, coaches, departments, assignments, costs=costs),
        metrics=compute_metrics(students, topics, coaches, departments, assignments, costs=costs),
        ceilings=satisfaction_ceilings(
            students, topics, coaches, assignments, mode=costs.tier_rank_mode
        ),
        explanations=explain_allocation(
            students,
            topics,
            coaches,
            departments,
            assignments,
            cfg,
            epsilon_phase2=epsilon_phase2,
            leximin_applied=leximin_applied,
        ),
        view=derive_allocation_view(
            topics, coaches, assignments, departments=departments, students=students, costs=costs
        ),
    )
