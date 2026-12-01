from __future__ import annotations

from thesis_allocation.engine.config import AllocationConfig
from thesis_allocation.engine.entities import (
    Coach,
    Department,
    Student,
    Topic,
    is_unconstrained,
)
from thesis_allocation.engine.prefs import ranked_topics
from thesis_allocation.parse_report import ParseReport

EXPECTED_PREFS = 5


def validate_inputs(
    students: list[Student],
    topics: list[Topic],
    coaches: list[Coach],
    departments: list[Department],
    cfg: AllocationConfig,
) -> ParseReport:
    report = ParseReport()

    topics_by_id: dict[str, Topic] = {}
    for topic in topics:
        if topic.topic_id in topics_by_id:
            report.errors.append(f"Duplicate topic_id '{topic.topic_id}'")
            continue
        topics_by_id[topic.topic_id] = topic

    coach_ids: set[str] = set()
    for coach in coaches:
        if coach.capacity <= 0 and not is_unconstrained(coach.capacity):
            report.errors.append(
                f"Coach '{coach.coach_id}': capacity must be positive (got {coach.capacity})"
            )
        if coach.coach_id in coach_ids:
            report.errors.append(f"Duplicate coach_id '{coach.coach_id}'")
            continue
        coach_ids.add(coach.coach_id)

    dept_ids: set[str] = set()
    for dept in departments:
        if dept.department_id in dept_ids:
            report.errors.append(f"Duplicate department_id '{dept.department_id}'")
            continue
        dept_ids.add(dept.department_id)
        if dept.desired_max is not None and dept.desired_max < dept.desired_min:
            report.errors.append(
                f"Department '{dept.department_id}': desired_max ({dept.desired_max}) is "
                f"below desired_min ({dept.desired_min})"
            )

    student_ids: set[str] = set()
    for student in students:
        if student.student_id in student_ids:
            report.errors.append(f"Duplicate student_id '{student.student_id}'")
            continue
        student_ids.add(student.student_id)

        for kind, tids in (
            ("preferences", student.preferences),
            ("forced topic", [student.forced_topic] if student.forced_topic else []),
            ("banned topics", student.banned_topics),
            ("cost overrides", student.cost_overrides.keys()),
        ):
            for tid in tids:
                if tid not in topics_by_id:
                    report.errors.append(
                        f"Student {student.student_id}: unknown topic '{tid}' in {kind}"
                    )

        if len(student.preferences) < EXPECTED_PREFS:
            report.warnings.append(
                f"Student {student.student_id}: only {len(student.preferences)} "
                f"preference(s) given (expected {EXPECTED_PREFS})"
            )

        if student.pref_tiers and len(student.pref_tiers) != len(student.preferences):
            report.warnings.append(
                f"Student {student.student_id}: pref_tiers has {len(student.pref_tiers)} "
                f"entr{'y' if len(student.pref_tiers) == 1 else 'ies'} but "
                f"{len(student.preferences)} preferences are given; tiers ignored, "
                f"strict order assumed"
            )

        if all(
            tid in set(student.banned_topics) or tid not in topics_by_id
            for tid in student.preferences
        ):
            report.warnings.append(
                f"Student {student.student_id}: no admissible topics "
                f"(every preference is banned or unknown)"
            )

        if student.max_rank is not None:
            if student.max_rank > len(student.preferences):
                report.warnings.append(
                    f"Student {student.student_id}: max_rank ({student.max_rank}) is above "
                    f"the number of preferences ({len(student.preferences)}); the personal "
                    f"cap never binds"
                )
            elif not any(
                rank <= student.max_rank
                and tid in topics_by_id
                and tid not in set(student.banned_topics)
                and cfg.rank_limits.admits(rank)
                for rank, tid in ranked_topics(student, mode=cfg.costs.tier_rank_mode)
            ):
                report.errors.append(
                    f"Student {student.student_id}: max_rank ({student.max_rank}) leaves no "
                    f"admissible ranked topic; the student would go unassigned (or land "
                    f"off-list when the unranked fallback is allowed)"
                )

    for topic in topics:
        if topic.capacity <= 0 and not is_unconstrained(topic.capacity):
            report.errors.append(
                f"Topic '{topic.topic_id}': capacity must be positive (got {topic.capacity})"
            )
        max_cap: int | None = None if is_unconstrained(topic.capacity) else topic.capacity
        if max_cap is not None and topic.min_capacity > max_cap:
            report.errors.append(
                f"Topic '{topic.topic_id}': min_capacity ({topic.min_capacity}) is "
                f"above capacity ({max_cap})"
            )
        if topic.target is not None and (
            topic.target < topic.min_capacity or (max_cap is not None and topic.target > max_cap)
        ):
            report.warnings.append(
                f"Topic '{topic.topic_id}': target ({topic.target}) lies outside "
                f"[{topic.min_capacity}, {max_cap if max_cap is not None else '∞'}]"
            )

    total_capacity = sum(t.capacity for t in topics)
    if len(students) > total_capacity:
        report.warnings.append(
            f"{len(students)} students exceed the total topic capacity "
            f"({total_capacity} places); some students will stay unassigned"
        )

    total_topic_min = sum(t.min_capacity for t in topics)
    if total_topic_min > len(students):
        report.warnings.append(
            f"Summed topic minima ({total_topic_min}) exceed the number of students "
            f"({len(students)}); soft minima will fall short or incur penalties"
        )

    total_coach_min = sum(c.min_capacity for c in coaches)
    if total_coach_min > len(students):
        report.warnings.append(
            f"Summed coach minima ({total_coach_min}) exceed the number of students "
            f"({len(students)}); soft minima will fall short or incur penalties"
        )

    for coach in coaches:
        if coach.min_capacity > coach.capacity:
            report.errors.append(
                f"Coach '{coach.coach_id}': min_capacity ({coach.min_capacity}) is "
                f"above capacity ({coach.capacity})"
            )
        if coach.target is not None and (
            coach.target < coach.min_capacity or coach.target > coach.capacity
        ):
            report.warnings.append(
                f"Coach '{coach.coach_id}': target ({coach.target}) lies outside "
                f"[{coach.min_capacity}, {coach.capacity}]"
            )

    for dept in departments:
        if dept.target is not None and (
            dept.target < dept.desired_min
            or (dept.desired_max is not None and dept.target > dept.desired_max)
        ):
            report.warnings.append(
                f"Department '{dept.department_id}': target ({dept.target}) lies outside "
                f"[{dept.desired_min}, {dept.desired_max if dept.desired_max is not None else '∞'}]"
            )

    for dept in departments:
        dept_capacity = sum(t.capacity for t in topics if t.department_id == dept.department_id)
        if dept.desired_min > dept_capacity:
            report.errors.append(
                f"Department '{dept.department_id}': desired_min ({dept.desired_min}) "
                f"exceeds the total capacity of its topics ({dept_capacity})"
            )

    for config_error in cfg.validate():
        report.errors.append(f"Config: {config_error}")

    return report
