from __future__ import annotations

from dataclasses import dataclass

import pulp

from thesis_allocation.engine.config import AllocationConfig, RankLimits
from thesis_allocation.engine.costs import tiebreak_offsets, tiebreak_scale
from thesis_allocation.engine.entities import (
    Assignment,
    Coach,
    Department,
    Student,
    Topic,
)
from thesis_allocation.engine.prefs import rank_of
from thesis_allocation.engine.solver_common import NOT_ASSIGNED_REASON, _var_value


def _rank_of(student: Student, topic_id: str, mode: str = "competition") -> int | None:
    return rank_of(student, topic_id, mode=mode)


def _rank_admissible(
    student: Student,
    topic_id: str,
    allow_unranked: bool,
    limits: RankLimits,
    mode: str = "competition",
) -> bool:
    rank = _rank_of(student, topic_id, mode)
    if rank is None:
        return allow_unranked and limits.min_rank is None
    if student.max_rank is not None and rank > student.max_rank:
        return False
    return limits.admits(rank)


def _coach_load_vars(
    x_by_topic: dict[str, list[pulp.LpVariable]],
    z: dict[tuple[str, str, str], pulp.LpVariable],
    topics: list[Topic],
    coaches: list[Coach],
) -> dict[str, list[pulp.LpVariable]]:
    solo: dict[str, list[str]] = {c.coach_id: [] for c in coaches}
    for topic in topics:
        if len(topic.coach_ids) == 1:
            solo.setdefault(topic.coach_ids[0], []).append(topic.topic_id)
    load_vars = {
        cid: [var for tid in tids for var in x_by_topic.get(tid, [])] for cid, tids in solo.items()
    }
    for (_sid, _tid, cid), var in z.items():
        load_vars.setdefault(cid, []).append(var)
    return load_vars


@dataclass(frozen=True)
class _BuiltModel:
    problem: pulp.LpProblem
    x: dict[tuple[str, str], pulp.LpVariable]
    z: dict[tuple[str, str, str], pulp.LpVariable]
    topic_overflow: dict[str, pulp.LpVariable]
    coach_overflow: dict[str, pulp.LpVariable]
    slack_families: list[tuple[float, list[pulp.LpVariable]]]
    cost_expr: pulp.LpAffineExpression
    tiebreak_objective: pulp.LpAffineExpression | None


def _build_model(
    modelled: list[Student],
    costs: dict[str, dict[str, int]],
    topics: list[Topic],
    coaches: list[Coach],
    departments: list[Department],
    cfg: AllocationConfig,
) -> _BuiltModel:
    topics_by_id = {t.topic_id: t for t in topics}
    topic_index = {t.topic_id: j for j, t in enumerate(topics)}
    coach_index = {c.coach_id: k for k, c in enumerate(coaches)}
    student_index = {s.student_id: i for i, s in enumerate(modelled)}
    cap = cfg.capacity
    model = pulp.LpProblem("thesis_allocation", pulp.LpMinimize)

    x: dict[tuple[str, str], pulp.LpVariable] = {}
    for i, student in enumerate(modelled):
        for topic_id in costs[student.student_id]:
            x[(student.student_id, topic_id)] = pulp.LpVariable(
                f"x__{i}__{topic_index[topic_id]}", cat="Binary"
            )

    topic_overflow: dict[str, pulp.LpVariable] = {}
    coach_overflow: dict[str, pulp.LpVariable] = {}
    if cap.allow_topic_overflow:
        topic_overflow = {
            t.topic_id: pulp.LpVariable(f"ov_topic__{i}", lowBound=0, cat="Integer")
            for i, t in enumerate(topics)
        }
    if cap.allow_coach_overflow:
        coach_overflow = {
            c.coach_id: pulp.LpVariable(f"ov_coach__{i}", lowBound=0, cat="Integer")
            for i, c in enumerate(coaches)
        }
    shortfall: dict[str, pulp.LpVariable] = {}
    if cap.dept_min_mode == "soft":
        shortfall = {
            d.department_id: pulp.LpVariable(f"shortfall__{i}", lowBound=0, cat="Integer")
            for i, d in enumerate(departments)
            if d.desired_min > 0
        }
    dept_overflow: dict[str, pulp.LpVariable] = {}
    if cap.enforce_dept_max and cap.dept_max_mode == "soft":
        dept_overflow = {
            d.department_id: pulp.LpVariable(f"ov_dept__{i}", lowBound=0, cat="Integer")
            for i, d in enumerate(departments)
            if d.desired_max is not None
        }
    topic_shortfall: dict[str, pulp.LpVariable] = {}
    if cap.topic_min_mode == "soft":
        topic_shortfall = {
            t.topic_id: pulp.LpVariable(f"shortfall_topic__{i}", lowBound=0, cat="Integer")
            for i, t in enumerate(topics)
            if t.min_capacity > 0
        }
    coach_shortfall: dict[str, pulp.LpVariable] = {}
    if cap.coach_min_mode == "soft":
        coach_shortfall = {
            c.coach_id: pulp.LpVariable(f"shortfall_coach__{i}", lowBound=0, cat="Integer")
            for i, c in enumerate(coaches)
            if c.min_capacity > 0
        }

    def _target_slacks(prefix: str, index: int) -> tuple[pulp.LpVariable, pulp.LpVariable]:
        over = pulp.LpVariable(f"target_over__{prefix}__{index}", lowBound=0, cat="Integer")
        under = pulp.LpVariable(f"target_under__{prefix}__{index}", lowBound=0, cat="Integer")
        return over, under

    topic_target_slacks: dict[str, tuple[pulp.LpVariable, pulp.LpVariable]] = {
        t.topic_id: _target_slacks("topic", j) for j, t in enumerate(topics) if t.target is not None
    }
    coach_target_slacks: dict[str, tuple[pulp.LpVariable, pulp.LpVariable]] = {
        c.coach_id: _target_slacks("coach", k)
        for k, c in enumerate(coaches)
        if c.target is not None
    }
    dept_target_slacks: dict[str, tuple[pulp.LpVariable, pulp.LpVariable]] = {
        d.department_id: _target_slacks("dept", i)
        for i, d in enumerate(departments)
        if d.target is not None
    }

    slack_families: list[tuple[float, list[pulp.LpVariable]]] = [
        (cap.topic_overflow_penalty, list(topic_overflow.values())),
        (cap.coach_overflow_penalty, list(coach_overflow.values())),
        (cap.dept_shortfall_penalty, list(shortfall.values())),
        (cap.dept_overflow_penalty, list(dept_overflow.values())),
        (cap.topic_shortfall_penalty, list(topic_shortfall.values())),
        (cap.coach_shortfall_penalty, list(coach_shortfall.values())),
        (
            cap.target_deviation_penalty,
            [
                var
                for pairs in (topic_target_slacks, coach_target_slacks, dept_target_slacks)
                for over, under in pairs.values()
                for var in (over, under)
            ],
        ),
    ]

    offsets: dict[str, dict[str, float]] = {}
    if cfg.costs.strict_preference_tiebreak:
        scale = tiebreak_scale(max(1, len(modelled)))
        offsets = {
            s.student_id: tiebreak_offsets(
                s, costs[s.student_id], scale=scale, mode=cfg.costs.tier_rank_mode
            )
            for s in modelled
        }

    objective_terms: list = [costs[sid][tid] * var for (sid, tid), var in x.items()]
    objective_terms += [penalty * var for penalty, vars_ in slack_families for var in vars_]
    cost_expr = pulp.lpSum(objective_terms)
    tiebreak_objective: pulp.LpAffineExpression | None = None
    if cfg.costs.strict_preference_tiebreak:
        tiebreak_objective = cost_expr + pulp.lpSum(
            offsets[sid][tid] * var for (sid, tid), var in x.items() if tid in offsets[sid]
        )
        model += tiebreak_objective
    else:
        model += cost_expr

    x_by_topic: dict[str, list[pulp.LpVariable]] = {}
    for (_, tid), var in x.items():
        x_by_topic.setdefault(tid, []).append(var)

    z: dict[tuple[str, str, str], pulp.LpVariable] = {}
    for (sid, tid), _var in x.items():
        coach_ids = topics_by_id[tid].coach_ids
        if len(coach_ids) > 1:
            for c in coach_ids:
                z[(sid, tid, c)] = pulp.LpVariable(
                    f"z__{student_index[sid]}__{topic_index[tid]}__{coach_index[c]}",
                    cat="Binary",
                )

    for i, student in enumerate(modelled):
        sid = student.student_id
        model += (
            pulp.lpSum(x[(sid, t)] for t in costs[sid]) == 1,
            f"one_topic__{i}",
        )

    for i, student in enumerate(modelled):
        forced = student.forced_topic
        if forced is not None:
            model += (
                x[(student.student_id, forced)] == 1,
                f"forced__{i}",
            )

    for (sid, tid), var in x.items():
        coach_ids = topics_by_id[tid].coach_ids
        if len(coach_ids) > 1:
            pair = f"{student_index[sid]}__{topic_index[tid]}"
            z_vars = [z[(sid, tid, c)] for c in coach_ids]
            for c, z_var in zip(coach_ids, z_vars, strict=True):
                model += (z_var <= var, f"z_le_x__{pair}__{coach_index[c]}")
            model += (pulp.lpSum(z_vars) == var, f"z_sum__{pair}")

    topics_by_dept: dict[str, list[str]] = {d.department_id: [] for d in departments}
    for i, topic in enumerate(topics):
        lhs = pulp.lpSum(x_by_topic.get(topic.topic_id, []))
        if topic.topic_id in topic_overflow:
            lhs = lhs - topic_overflow[topic.topic_id]
        model += (lhs <= topic.capacity, f"topic_cap__{i}")
        topics_by_dept.setdefault(topic.department_id, []).append(topic.topic_id)

        if topic.min_capacity > 0:
            min_lhs = pulp.lpSum(x_by_topic.get(topic.topic_id, []))
            if topic.topic_id in topic_shortfall:
                min_lhs = min_lhs + topic_shortfall[topic.topic_id]
            model += (min_lhs >= topic.min_capacity, f"topic_min__{i}")

        if topic.topic_id in topic_target_slacks:
            over, under = topic_target_slacks[topic.topic_id]
            load = pulp.lpSum(x_by_topic.get(topic.topic_id, []))
            model += (load - over + under == topic.target, f"topic_target__{i}")

    coach_load_vars = _coach_load_vars(x_by_topic, z, topics, coaches)

    for i, coach in enumerate(coaches):
        cid = coach.coach_id
        load = pulp.lpSum(coach_load_vars.get(cid, []))
        if cid in coach_overflow:
            load = load - coach_overflow[cid]
        model += (load <= coach.capacity, f"coach_cap__{i}")

        if coach.min_capacity > 0:
            min_lhs = pulp.lpSum(coach_load_vars.get(cid, []))
            if cid in coach_shortfall:
                min_lhs = min_lhs + coach_shortfall[cid]
            model += (min_lhs >= coach.min_capacity, f"coach_min__{i}")

        if cid in coach_target_slacks:
            over, under = coach_target_slacks[cid]
            model += (
                pulp.lpSum(coach_load_vars.get(cid, [])) - over + under == coach.target,
                f"coach_target__{i}",
            )

    for i, dept in enumerate(departments):
        if dept.desired_min <= 0:
            continue
        did = dept.department_id
        lhs = pulp.lpSum(
            var for tid in topics_by_dept.get(did, []) for var in x_by_topic.get(tid, [])
        )
        if did in shortfall:
            lhs = lhs + shortfall[did]
        model += (lhs >= dept.desired_min, f"dept_min__{i}")

    if cap.enforce_dept_max:
        for i, dept in enumerate(departments):
            if dept.desired_max is None:
                continue
            did = dept.department_id
            lhs = pulp.lpSum(
                var for tid in topics_by_dept.get(did, []) for var in x_by_topic.get(tid, [])
            )
            if did in dept_overflow:
                lhs = lhs - dept_overflow[did]
            model += (lhs <= dept.desired_max, f"dept_max__{i}")

    for i, dept in enumerate(departments):
        if dept.department_id not in dept_target_slacks:
            continue
        did = dept.department_id
        over, under = dept_target_slacks[did]
        load = pulp.lpSum(
            var for tid in topics_by_dept.get(did, []) for var in x_by_topic.get(tid, [])
        )
        model += (load - over + under == dept.target, f"dept_target__{i}")

    return _BuiltModel(
        problem=model,
        x=x,
        z=z,
        topic_overflow=topic_overflow,
        coach_overflow=coach_overflow,
        slack_families=slack_families,
        cost_expr=cost_expr,
        tiebreak_objective=tiebreak_objective,
    )


def _extract_assignments(
    modelled: list[Student],
    costs: dict[str, dict[str, int]],
    x: dict[tuple[str, str], pulp.LpVariable],
    z: dict[tuple[str, str, str], pulp.LpVariable],
    topic_overflow: dict[str, pulp.LpVariable],
    coach_overflow: dict[str, pulp.LpVariable],
    topics_by_id: dict[str, Topic],
    cfg: AllocationConfig,
) -> tuple[list[Assignment], list[tuple[str, str]]]:
    lost: list[tuple[str, str]] = []
    topic_overflow_used = {tid: _var_value(var) > 0.5 for tid, var in topic_overflow.items()}
    coach_overflow_used = {cid: _var_value(var) > 0.5 for cid, var in coach_overflow.items()}

    assignments: list[Assignment] = []
    assigned_students: set[str] = set()
    for student in modelled:
        sid = student.student_id
        chosen = [tid for tid in costs[sid] if round(_var_value(x[(sid, tid)])) == 1]
        if not chosen:
            lost.append((sid, NOT_ASSIGNED_REASON))
            continue
        topic_id = chosen[0]
        topic = topics_by_id[topic_id]
        rank = _rank_of(student, topic_id, cfg.costs.tier_rank_mode)
        if len(topic.coach_ids) == 1:
            coach_id: str | None = topic.coach_ids[0]
        else:
            coach_id = next(
                (c for c in topic.coach_ids if round(_var_value(z[(sid, topic_id, c)])) == 1),
                None,
            )
        assignments.append(
            Assignment(
                student_id=sid,
                topic_id=topic_id,
                preference_rank=rank,
                effective_cost=costs[sid][topic_id],
                forced=student.forced_topic is not None,
                via_topic_overflow=topic_overflow_used.get(topic_id, False),
                via_coach_overflow=coach_overflow_used.get(coach_id, False),
                coach_id=coach_id,
            )
        )
        assigned_students.add(sid)

    return assignments, lost
