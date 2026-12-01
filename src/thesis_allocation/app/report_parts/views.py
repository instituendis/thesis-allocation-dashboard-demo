from __future__ import annotations

from thesis_allocation.engine.entities import Assignment, Coach, Department, Student, Topic
from thesis_allocation.engine.fills import Fill
from thesis_allocation.engine.labels import capacity_display, topic_label
from thesis_allocation.engine.prefs import RANK_BUCKETS, rank_bucket, tier_size
from thesis_allocation.engine.results import AllocationMetrics
from thesis_allocation.vocabulary import RANK_BUCKET_LABELS, natural_sort_key


def _num(value: float | None, digits: int = 1, dash: str = "—") -> str:
    if value is None:
        return dash
    return f"{value:.{digits}f}"


def _pct(value: float | None, dash: str = "—") -> str:
    return dash if value is None else f"{value * 100:.0f}%"


def _dept_index(
    departments: list[Department],
    topics: list[Topic],
    assignments: list[Assignment],
    metrics: AllocationMetrics | None,
) -> list[dict[str, object]]:
    if metrics is not None:
        source = metrics.per_department
    else:
        topic_dept = {t.topic_id: t.department_id for t in topics}
        counts: dict[str, int] = {}
        for a in assignments:
            did = topic_dept.get(a.topic_id)
            if did is not None:
                counts[did] = counts.get(did, 0) + 1
        source = {
            d.department_id: {
                "assigned": counts.get(d.department_id, 0),
                "desired_min": d.desired_min,
                "desired_max": d.desired_max,
                "target": d.target,
            }
            for d in departments
        }
    rows: list[dict[str, object]] = []
    for d in sorted(departments, key=lambda d: natural_sort_key(d.department_id)):
        entry = source.get(d.department_id, {})
        assigned = int(entry.get("assigned", 0) or 0)
        desired_min = int(entry.get("desired_min", d.desired_min) or 0)
        desired_max_raw = entry.get("desired_max", d.desired_max)
        desired_max = int(desired_max_raw) if desired_max_raw is not None else None
        target_raw = entry.get("target", d.target)
        target = int(target_raw) if target_raw is not None else None
        ok_min = bool(entry.get("ok_min", assigned >= desired_min))
        ok_max = bool(entry.get("ok_max", desired_max is None or assigned <= desired_max))
        rows.append(
            {
                "id": d.department_id,
                "assigned": assigned,
                "min": desired_min,
                "max": desired_max,
                "target": target,
                "ok_min": ok_min,
                "ok_max": ok_max,
            }
        )
    return rows


def _topic_index(
    topics: list[Topic],
    coaches: list[Coach],
    assignments: list[Assignment],
    metrics: AllocationMetrics | None,
) -> list[dict[str, object]]:
    coach_name = {c.coach_id: c.name for c in coaches}
    if metrics is not None:
        source = metrics.per_topic
    else:
        counts: dict[str, int] = {}
        for a in assignments:
            counts[a.topic_id] = counts.get(a.topic_id, 0) + 1
        source = {
            t.topic_id: {
                "assigned": counts.get(t.topic_id, 0),
                "capacity": t.capacity,
                "min_capacity": t.min_capacity,
                "target": t.target,
                "overfilled": Fill(counts.get(t.topic_id, 0), t.capacity).overfilled,
            }
            for t in topics
        }
    rows: list[dict[str, object]] = []
    for t in sorted(topics, key=lambda t: natural_sort_key(t.topic_id)):
        entry = source.get(t.topic_id, {})
        assigned = int(entry.get("assigned", 0) or 0)
        capacity = int(entry.get("capacity", t.capacity) or 0)
        min_capacity = int(entry.get("min_capacity", t.min_capacity) or 0)
        target_raw = entry.get("target", t.target)
        target = int(target_raw) if target_raw is not None else None
        rows.append(
            {
                "label": topic_label(t),
                "dept": t.department_id,
                "coach": ", ".join(coach_name.get(cid, cid) for cid in t.coach_ids),
                "assigned": assigned,
                "capacity": capacity_display(capacity),
                "min": min_capacity,
                "target": "—" if target is None else target,
                "overfilled": bool(entry.get("overfilled")),
            }
        )
    return rows


def _rank_rows(
    students: list[Student], assignments: list[Assignment], metrics: AllocationMetrics | None
) -> list[tuple[str, int, int]]:
    if metrics is not None:
        counts = dict(metrics.rank_distribution)
        tied = dict(metrics.tied_counts)
    else:
        counts = dict.fromkeys(RANK_BUCKETS, 0)
        tied = dict.fromkeys(RANK_BUCKETS, 0)
        by_id = {s.student_id: s for s in students}
        for a in assignments:
            bucket = rank_bucket(a.preference_rank)
            counts[bucket] += 1
            student = by_id.get(a.student_id)
            if student is not None and tier_size(student, a.topic_id) > 1:
                tied[bucket] += 1
    return [
        (
            RANK_BUCKET_LABELS[key],
            counts.get(key, 0),
            tied.get(key, 0),
        )
        for key in RANK_BUCKETS
    ]


def _kpis(
    students: list[Student], assignments: list[Assignment], metrics: AllocationMetrics | None
) -> tuple[list[tuple[str, str, str]], str]:
    n_students = metrics.n_students if metrics is not None else len(students)
    n_assigned = metrics.n_assigned if metrics is not None else len(assignments)
    n_unassigned = metrics.n_unassigned if metrics is not None else max(n_students - n_assigned, 0)
    if metrics is not None:
        mean_rank = metrics.mean_rank
        top1 = metrics.top1_pct
        top3 = metrics.top3_pct
        cost_mean = metrics.cost_mean
        gini = metrics.gini_effective_cost
        gini_note = metrics.gini_note
    else:
        ranks = [a.preference_rank for a in assignments if a.preference_rank is not None]
        mean_rank = (sum(ranks) / len(ranks)) if ranks else None
        n = len(assignments)
        top1 = (sum(1 for a in assignments if a.preference_rank == 1) / n) if n else None
        top3 = (sum(1 for a in assignments if a.preference_rank in (1, 2, 3)) / n) if n else None
        costs = [a.effective_cost for a in assignments]
        cost_mean = (sum(costs) / len(costs)) if costs else 0.0
        gini = None
        gini_note = ""
    kpis = [
        ("Students", str(n_students), ""),
        (
            "Assigned",
            str(n_assigned),
            "good" if n_unassigned == 0 and n_students else ("bad" if n_assigned == 0 else ""),
        ),
        ("Unassigned", str(n_unassigned), "bad" if n_unassigned else ""),
        ("Mean rank", _num(mean_rank, 2), ""),
        ("Top-1 choice", _pct(top1), "good" if (top1 or 0) >= 0.5 else ""),
        ("Top-3 choices", _pct(top3), ""),
        ("Mean cost", _num(cost_mean, 1), ""),
        ("Gini (cost)", _num(gini, 3), ""),
    ]
    return kpis, gini_note
