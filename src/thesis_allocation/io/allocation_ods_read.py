from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from thesis_allocation.engine.entities import (
    UNCONSTRAINED_CAPACITY,
    Assignment,
    Coach,
    Department,
    Student,
    Topic,
)
from thesis_allocation.io import ParseReport
from thesis_allocation.io.allocation_schema import (
    COSUPERVISOR_COLUMN,
    DASHBOARD,
    DASHBOARD_SHEET,
    PREF_COLUMNS,
    STUDENTS,
    STUDENTS_SHEET,
    SUMMARY_LABELS,
    TIER_COLUMNS,
    TOPICS,
    TOPICS_SHEET,
)
from thesis_allocation.io.grid import parse_int
from thesis_allocation.io.ids import IdMatcher
from thesis_allocation.io.ods import list_sheets, read_sheet_or_none, restore_formula
from thesis_allocation.io.overrides import OverridesData
from thesis_allocation.io.survey_export import (
    ADJUSTMENT_COLUMN_ALIASES,
    decode_tiers,
    parse_banned_list,
    student_labels,
)
from thesis_allocation.io.topics import TopicsData

_TOPICS_BASE_WIDTH = TOPICS.legacy_width

_STUDENTS_BASE_WIDTH = STUDENTS.legacy_width


@dataclass
class RoundTripData(ParseReport):
    assignments: list[Assignment] = field(default_factory=list)
    topics_data: TopicsData | None = None
    adjustments: OverridesData = field(default_factory=OverridesData)


def read_allocation_ods(
    path: str | Path,
    students: Sequence[Student] | None = None,
) -> RoundTripData:
    report = RoundTripData()

    sheet_names = list_sheets(path)
    if sheet_names is None:
        report.errors.append(f"not a readable ODS file: {path}")
        return report
    if not sheet_names:
        report.errors.append(f"no sheets found in ODS file: {path}")
        return report

    grids: dict[str, list[list[str]]] = {}
    for expected in (DASHBOARD_SHEET, TOPICS_SHEET, STUDENTS_SHEET):
        if expected not in sheet_names:
            report.errors.append(f"sheet {expected!r} not found in {path}")
            continue
        rows = read_sheet_or_none(path, expected)
        if rows is None:
            report.errors.append(f"sheet {expected!r} not readable in {path}")
            continue
        grids[expected] = rows

    if DASHBOARD_SHEET in grids:
        _parse_dashboard_rows(grids[DASHBOARD_SHEET], report, _label_lookup(students))
    if TOPICS_SHEET in grids:
        report.topics_data = _parse_topics_rows(grids[TOPICS_SHEET], report)
    if STUDENTS_SHEET in grids:
        report.adjustments = _parse_student_adjustments(grids[STUDENTS_SHEET])
    return report


def _parse_cosupervisor_cell(
    raw: str, row_coach_ids: Sequence[str], topic_id: str, warnings: list[str]
) -> dict[str, tuple[int, int, int | None]]:
    out: dict[str, tuple[int, int, int | None]] = {}
    for entry in raw.split(";"):
        entry = entry.strip()
        if not entry:
            continue
        cid, _, triplet = entry.rpartition("=")
        cid = cid.strip()
        parts = triplet.split("/")
        if cid not in row_coach_ids or len(parts) != 3:
            warnings.append(
                f"topic {topic_id!r}: unreadable cosupervisor capacities entry {entry!r}; ignored"
            )
            continue
        cap = _parse_triplet(parts[0], UNCONSTRAINED_CAPACITY)
        low = _parse_triplet(parts[1], 0)
        target = _parse_triplet(parts[2], None)
        if (
            not isinstance(cap, int)
            or cap < 1
            or not isinstance(low, int)
            or low < 0
            or target == "bad"
        ):
            warnings.append(
                f"topic {topic_id!r}: invalid cosupervisor capacities for {cid!r}; ignored"
            )
            continue
        out.setdefault(cid, (cap, low, target))
    return out


def _as_bool(text: str) -> bool:
    return text.strip().upper() in {"TRUE", "T", "YES", "Y", "1", "X"}


def _padded(cells: Sequence[str], width: int) -> list[str]:
    return list(cells) + [""] * (width - len(cells))


@dataclass(frozen=True)
class _StudentCellLookup:
    labels: dict[str, str]
    matcher: IdMatcher

    def resolve(self, cell: str) -> str | None:
        hit = self.labels.get(cell)
        return hit if hit is not None else self.matcher.resolve(cell)


def _label_lookup(students: Sequence[Student] | None) -> _StudentCellLookup | None:
    if students is None:
        return None
    labels: dict[str, str] = {}
    for student_id, label in student_labels(students).items():
        labels.setdefault(label, student_id)
    return _StudentCellLookup(labels=labels, matcher=IdMatcher(s.student_id for s in students))


def _parse_dashboard_rows(
    rows: list[list[str]],
    report: RoundTripData,
    lookup: _StudentCellLookup | None,
) -> None:
    at = DASHBOARD.index
    width = len(DASHBOARD.header)
    for raw in rows[1:]:
        cells = _padded([restore_formula(c) for c in raw], width)
        student = cells[at("student")].strip()
        topic = cells[at("assigned_topic")].strip()
        if not student and not topic:
            continue
        if not topic:
            continue
        if lookup is not None:
            resolved = lookup.resolve(student)
            if resolved is None:
                report.warnings.append(
                    f"student {student!r}: neither a known student id nor an "
                    "export label; kept as written"
                )
                resolved = student
            student = resolved
        rank_text = cells[at("preference_rank")]
        rank = parse_int(rank_text)
        if rank_text.strip() and rank is None:
            report.warnings.append(
                f"student {student!r}: non-integer preference_rank {rank_text!r}; read as unranked"
            )
        cost_text = cells[at("effective_cost")]
        cost = parse_int(cost_text)
        if cost_text.strip() and cost is None:
            report.warnings.append(
                f"student {student!r}: non-integer effective_cost {cost_text!r}; read as 0"
            )

        report.assignments.append(
            Assignment(
                student_id=student,
                topic_id=topic,
                preference_rank=rank,
                effective_cost=cost if cost is not None else 0,
                forced=_as_bool(cells[at("forced")]),
                via_topic_overflow=_as_bool(cells[at("via_topic_overflow")]),
                via_coach_overflow=_as_bool(cells[at("via_coach_overflow")]),
                coach_id=cells[at("assigned_coach")].strip() or None,
            )
        )


def _parse_student_adjustments(rows: list[list[str]]) -> OverridesData:
    out = OverridesData()
    if not rows or len(rows[0]) < len(STUDENTS.header):
        return out
    width = len(STUDENTS.header)
    at = STUDENTS.index
    for raw in rows[1:]:
        cells = _padded([restore_formula(c) for c in raw], width)
        student_id = cells[at("student id")].strip()
        if not student_id:
            continue
        pref_ids = [cells[at(name)].strip() for name in PREF_COLUMNS]
        tier_cells = [cells[at(name)].strip() for name in TIER_COLUMNS]
        tiers = decode_tiers(tier_cells)
        for i, pid in enumerate(pref_ids):
            tier_raw = tier_cells[i]
            if not pid or not tier_raw:
                continue
            tier = parse_int(tier_raw)
            if tier is None:
                out.errors.append(
                    f"student {student_id!r}: tier{i + 1} {tier_raw!r} is not an integer"
                )
            elif tiers and tier != i + 1:
                out.rows.append((student_id, "tier", pid, str(tier)))
        forced = cells[at(ADJUSTMENT_COLUMN_ALIASES["forced_topic"])].strip()
        if forced:
            out.rows.append((student_id, "forced", forced, None))
        for banned in parse_banned_list(cells[at(ADJUSTMENT_COLUMN_ALIASES["banned_topics"])]):
            out.rows.append((student_id, "banned", banned, None))
    return out


def _parse_triplet(raw: str, undetermined: int | None) -> int | None | str:
    text = raw.strip()
    if text in ("", "-"):
        return undetermined
    value = parse_int(text)
    return "bad" if value is None else value


def _parse_topics_rows(rows: list[list[str]], report: RoundTripData) -> TopicsData | None:
    at = TOPICS.index
    width = len(TOPICS.header)
    base = _TOPICS_BASE_WIDTH
    header = _padded([restore_formula(c).strip() for c in rows[0]], width)
    if header[:base] != list(TOPICS.header[:base]) or header[base:] not in (
        list(TOPICS.header[base:]),
        [""] * (width - base),
    ):
        report.warnings.append(
            f"sheet {TOPICS_SHEET!r}: unrecognised header; master data not parsed"
        )
        return None

    errors: list[str] = []
    warnings: list[str] = []
    topics: list[Topic] = []
    coaches: dict[str, Coach] = {}
    sole_ids: set[str] = set()
    declared: dict[str, tuple[int, int, int | None]] = {}
    departments: dict[str, Department] = {}
    survey_code_map: dict[str, str] = {}

    for raw in rows[1:]:
        cells = _padded([restore_formula(c) for c in raw], width)
        topic_id = cells[at("topic_id")].strip()
        if topic_id in (SUMMARY_LABELS["total"], SUMMARY_LABELS["department"]):
            break
        if not any(c.strip() for c in cells):
            continue
        if not topic_id:
            errors.append(
                f"sheet {TOPICS_SHEET!r}: data row without {TOPICS.name('topic_id')} skipped"
            )
            continue

        capacity = _parse_triplet(cells[at("topic_max")], UNCONSTRAINED_CAPACITY)
        min_capacity = _parse_triplet(cells[at("topic_min")], 0)
        target = _parse_triplet(cells[at("topic_target")], None)
        desired_min = parse_int(cells[at("department_min")])
        desired_max = _parse_triplet(cells[at("department_max")], None)
        dept_target = _parse_triplet(cells[at("department_target")], None)

        invalid = []
        if capacity is None or capacity == "bad" or capacity < 1:
            invalid.append(TOPICS.name("topic_max"))
        if min_capacity is None or min_capacity == "bad" or min_capacity < 0:
            invalid.append(TOPICS.name("topic_min"))
        if target == "bad":
            invalid.append(TOPICS.name("topic_target"))
        if desired_min is None:
            invalid.append(TOPICS.name("department_min"))
        if desired_max == "bad":
            invalid.append(TOPICS.name("department_max"))
        if dept_target == "bad":
            invalid.append(TOPICS.name("department_target"))
        if invalid:
            errors.append(f"topic {topic_id!r}: invalid column(s) {', '.join(invalid)}; skipped")
            continue

        coach_ids = tuple(cid.strip() for cid in cells[at("coach_ids")].split(",") if cid.strip())
        coach_names = [name.strip() for name in cells[at("coaches")].split(",")]
        survey_code = cells[at("survey_code")].strip()
        department_id = cells[at("department_id")].strip()
        topics.append(
            Topic(
                topic_id=topic_id,
                survey_code=survey_code,
                title=cells[at("title")].strip(),
                coach_ids=coach_ids,
                department_id=department_id,
                profile=cells[at("profile")],
                capacity=capacity,
                min_capacity=min_capacity,
                target=target,
            )
        )
        if survey_code:
            survey_code_map[survey_code] = topic_id

        if len(coach_ids) == 1:
            coach_cap_text = cells[at("coach_max")].strip()
            coach_capacity: int | None
            if coach_cap_text == "-":
                coach_capacity = UNCONSTRAINED_CAPACITY
            else:
                coach_capacity = parse_int(coach_cap_text)
            coach_min = _parse_triplet(cells[at("coach_min")], 0)
            coach_target = _parse_triplet(cells[at("coach_target")], None)
            cid = coach_ids[0]
            sole_ids.add(cid)
            coaches[cid] = Coach(
                coach_id=cid,
                name=coach_names[0] if coach_names else "",
                capacity=coach_capacity if coach_capacity is not None else 0,
                min_capacity=coach_min if isinstance(coach_min, int) else 0,
                target=coach_target if isinstance(coach_target, int) else None,
            )
            if coach_capacity is None:
                warnings.append(
                    f"coach {cid!r}: missing/invalid {TOPICS.name('coach_max')}; read as 0"
                )
        else:
            for cid, triplet in _parse_cosupervisor_cell(
                cells[at(COSUPERVISOR_COLUMN)], coach_ids, topic_id, warnings
            ).items():
                declared.setdefault(cid, triplet)
            for position, cid in enumerate(coach_ids):
                if cid and cid not in coaches:
                    coaches[cid] = Coach(
                        coach_id=cid,
                        name=coach_names[position] if position < len(coach_names) else "",
                        capacity=UNCONSTRAINED_CAPACITY,
                    )
        if department_id and department_id not in departments:
            departments[department_id] = Department(
                department_id=department_id,
                desired_min=desired_min,
                desired_max=desired_max if isinstance(desired_max, int) else None,
                target=dept_target if isinstance(dept_target, int) else None,
            )

    for cid, (cap, low, target) in declared.items():
        if cid not in sole_ids and cid in coaches:
            coaches[cid] = replace(coaches[cid], capacity=cap, min_capacity=low, target=target)

    report.errors.extend(errors)
    report.warnings.extend(warnings)
    return _topics_envelope(
        topics,
        list(coaches.values()),
        list(departments.values()),
        survey_code_map,
        errors,
        warnings,
    )


def _topics_envelope(
    topics: list[Topic],
    coaches: list[Coach],
    departments: list[Department],
    survey_code_map: dict[str, str],
    errors: list[str],
    warnings: list[str],
) -> TopicsData:
    envelope = TopicsData(
        topics=topics,
        coaches=coaches,
        departments=departments,
        survey_code_map=survey_code_map,
    )
    envelope.errors = list(errors)
    envelope.warnings = list(warnings)
    return envelope
