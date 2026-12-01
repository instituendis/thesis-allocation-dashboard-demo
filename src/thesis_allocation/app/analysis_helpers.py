from __future__ import annotations

import statistics
from typing import TYPE_CHECKING

import streamlit as st

from thesis_allocation.engine.entities import Assignment, Student, Topic
from thesis_allocation.engine.labels import RANK_LABELS, rank_label
from thesis_allocation.vocabulary import RANK_BUCKETS, natural_sort_key

if TYPE_CHECKING:
    from thesis_allocation.engine.analysis import AnalysisMetrics, FairnessStats
    from thesis_allocation.engine.bounds import RankCeiling
    from thesis_allocation.engine.explain import StudentExplanation

DEFAULT_WORST_OFF_RANK = 3


def _mean_rank(values: list[int]) -> str:
    return f"{statistics.fmean(values):.2f}" if values else "—"


def _mean_rank_from_buckets(buckets: dict[str, int]) -> str:
    ranked_keys = RANK_BUCKETS[:-1]
    total = sum(buckets.get(key, 0) for key in ranked_keys)
    if not total:
        return _mean_rank([])
    weighted = sum(int(key) * buckets.get(key, 0) for key in ranked_keys)
    return f"{weighted / total:.2f}"


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value:.1f}"


def _topic_cell(topic_id: str, topics_by_id: dict[str, Topic]) -> str:
    topic = topics_by_id.get(topic_id)
    return topic.survey_code if topic is not None else topic_id


def _ranked_by_entity(
    assignments: list[Assignment], topics_by_id: dict[str, Topic], attribute: str
) -> dict[str, list[int]]:
    grouped: dict[str, list[int]] = {}
    for a in assignments:
        topic = topics_by_id.get(a.topic_id)
        if topic is None or a.preference_rank is None:
            continue
        grouped.setdefault(getattr(topic, attribute), []).append(a.preference_rank)
    return grouped


def _headlines(
    m: AnalysisMetrics,
    ceilings: list[RankCeiling],
    n_students: int,
    topics_by_id: dict[str, Topic],
    coach_names: dict[str, str],
) -> list[tuple[str, str]]:
    lines: list[tuple[str, str]] = []
    sat = m.satisfaction
    if sat.n_unassigned:
        lines.append(("error", f"**{sat.n_unassigned} student(s) are unassigned.**"))
    top1 = next((c for c in ceilings if c.max_rank == 1), None)
    if top1 is not None:
        if top1.gap == 0:
            lines.append(
                (
                    "success",
                    f"Every first choice the capacities allow was granted "
                    f"({top1.achieved} of at most {top1.achievable}).",
                )
            )
        else:
            lines.append(
                (
                    "info",
                    f"{top1.achieved} students got their first choice; the capacities "
                    f"would allow at most {top1.achievable}. The gap of {top1.gap} is "
                    "the price of the other constraints and cost weights.",
                )
            )
    if m.fairness.n_bottom:
        lines.append(
            (
                "warning",
                f"**{m.fairness.n_bottom} student(s)** landed on their 4th choice or "
                "worse (including off-list placements) — see the Students tab.",
            )
        )
    if m.fairness.envy_students:
        lines.append(
            (
                "warning",
                f"**{m.fairness.envy_students} student(s)** have a stronger claim on a "
                f"topic someone else holds ({m.fairness.envy_pairs} envy pairs) — "
                "see the Fairness tab.",
            )
        )
    topic_bottlenecks = [b for b in m.bottlenecks if b.kind == "topic"]
    coach_bottlenecks = [b for b in m.bottlenecks if b.kind == "coach"]
    if topic_bottlenecks:

        def _code(tid: str) -> str:
            topic = topics_by_id.get(tid)
            return topic.survey_code if topic is not None else tid

        listed = ", ".join(
            f"{_code(b.entity_id)} (+{b.unmet_first_choice})" for b in topic_bottlenecks[:5]
        )
        more = f" and {len(topic_bottlenecks) - 5} more" if len(topic_bottlenecks) > 5 else ""
        lines.append(
            (
                "info",
                f"Full topics with unmet first-choice demand: {listed}{more}. "
                "Extra seats there would serve the most students (Capacity tab).",
            )
        )
    if coach_bottlenecks:
        listed = ", ".join(
            f"{coach_names.get(b.entity_id, b.entity_id)} (+{b.unmet_first_choice})"
            for b in coach_bottlenecks[:5]
        )
        lines.append(("info", f"Coaches at capacity with unmet first-choice demand: {listed}."))
    over_coaches = [cid for cid, e in m.per_coach.items() if e.overflow > 0]
    if over_coaches:
        lines.append(
            (
                "warning",
                "Coach overflow in use: "
                + ", ".join(coach_names.get(c, c) for c in over_coaches)
                + ".",
            )
        )
    short_depts = [did for did, e in m.per_department.items() if e.shortfall > 0]
    if short_depts:
        lines.append(
            ("warning", "Departments below their desired minimum: " + ", ".join(short_depts) + ".")
        )
    if not lines:
        lines.append(("success", "No issues found: everyone assigned, no overflow, no shortfall."))
    return lines


def _render_callouts(lines: list[tuple[str, str]]) -> None:
    renderers = {"success": st.success, "info": st.info, "warning": st.warning, "error": st.error}
    for kind, text in lines:
        renderers.get(kind, st.info)(text)


def _worst_off_rows(
    explanations: dict[str, StudentExplanation],
    students: list[Student],
    topics_by_id: dict[str, Topic],
    coach_names: dict[str, str],
    min_rank: int,
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for student in students:
        exp = explanations.get(student.student_id)
        if exp is None:
            continue
        if exp.rank is not None and exp.rank < min_rank:
            continue
        topic = topics_by_id.get(exp.topic_id) if exp.topic_id else None
        rows.append(
            {
                "Student": student.display_name,
                "Topic": topic.survey_code if topic is not None else (exp.topic_id or "—"),
                "Coach": ", ".join(coach_names.get(c, c) for c in topic.coach_ids)
                if topic
                else "—",
                "Rank": "Unassigned" if exp.topic_id is None else rank_label(exp.rank),
                "Why": exp.summary,
            }
        )
    order = {"Unassigned": -1, RANK_LABELS[None]: 0}
    rows.sort(
        key=lambda r: (
            order.get(
                str(r["Rank"]), -int(str(r["Rank"])[0]) if str(r["Rank"])[0].isdigit() else 0
            ),
            natural_sort_key(str(r["Student"])),
        )
    )
    return rows


def _fairness_rows(fairness: FairnessStats) -> list[dict[str, str]]:
    return [
        {"Metric": "Gini cost", "Value": f"{fairness.gini_cost:.3f}"},
        {"Metric": "Gini topic load", "Value": f"{fairness.gini_topic_load:.3f}"},
        {"Metric": "Gini coach load", "Value": f"{fairness.gini_coach_load:.3f}"},
        {"Metric": "Gini dept load", "Value": f"{fairness.gini_dept_load:.3f}"},
        {"Metric": "Balance topic", "Value": f"{fairness.balance_topic * 100:.1f}"},
        {"Metric": "Balance coach", "Value": f"{fairness.balance_coach * 100:.1f}"},
        {"Metric": "Balance dept", "Value": f"{fairness.balance_dept * 100:.1f}"},
        {"Metric": "Preference fairness", "Value": f"{fairness.preference_fairness * 100:.1f}"},
        {"Metric": "Overall score", "Value": f"{fairness.overall_score * 100:.1f}"},
        {
            "Metric": "Worst rank granted",
            "Value": "—" if fairness.worst_rank is None else rank_label(fairness.worst_rank),
        },
        {"Metric": "Students at 4th/5th/off-list", "Value": str(fairness.n_bottom)},
        {"Metric": "Students with justified envy", "Value": str(fairness.envy_students)},
        {"Metric": "Envy pairs", "Value": str(fairness.envy_pairs)},
        {"Metric": "Students with an equal claim", "Value": str(fairness.equal_claim_students)},
        {"Metric": "Equal-claim pairs", "Value": str(fairness.equal_claim_pairs)},
    ]
