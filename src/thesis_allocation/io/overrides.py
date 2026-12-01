from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path

from thesis_allocation.engine.entities import Student
from thesis_allocation.io.grid import map_header, read_grid, read_grid_bytes
from thesis_allocation.io.ids import IdMatcher
from thesis_allocation.io.report import ParseReport

__all__ = [
    "OverridesData",
    "OVERRIDES_HEADER_ALIASES",
    "parse_overrides",
    "parse_overrides_bytes",
    "apply_overrides",
    "normalize_student_ids",
]

_ACTIONS = ("forced", "banned", "cost", "tier", "max_rank")

MAX_RANK_LIMIT = 5


@dataclass
class OverridesData(ParseReport):
    rows: list[tuple[str, str, str, str | None]] = field(default_factory=list)


OVERRIDES_HEADER_ALIASES: dict[str, str] = {
    "student_id": "student_id",
    "student": "student_id",
    "action": "action",
    "topic_id": "topic_id",
    "topic": "topic_id",
    "value": "value",
}

_REQUIRED_COLUMNS = ("student_id", "action", "topic_id")


def parse_overrides(path: str | Path) -> OverridesData:
    file_path = Path(path)
    return _parse_grid(file_path.name, read_grid(file_path))


def parse_overrides_bytes(name: str, data: bytes) -> OverridesData:
    return _parse_grid(name, read_grid_bytes(name, data, "overrides.ods"))


def _parse_grid(name: str, rows: list[list[str]]) -> OverridesData:
    data = OverridesData()

    columns: dict[str, int] = {}
    header: list[str] | None = None
    for row_no, row in enumerate(rows, start=1):
        if all(not cell.strip() for cell in row):
            continue
        if header is None:
            header = row
            columns = map_header(row, OVERRIDES_HEADER_ALIASES)
            continue
        _parse_row(name, row_no, row, columns, data)

    if header is not None:
        missing = [col for col in _REQUIRED_COLUMNS if col not in columns]
        if missing:
            data.errors.append(f"{name}: missing required column(s): {', '.join(missing)}")
    return data


def _parse_row(
    name: str,
    row_no: int,
    row: list[str],
    columns: dict[str, int],
    data: OverridesData,
) -> None:
    def error(msg: str) -> None:
        data.errors.append(f"{name}: row {row_no}: {msg}")

    def cell(key: str) -> str:
        idx = columns.get(key)
        if idx is None or idx >= len(row):
            return ""
        return row[idx].strip()

    student_raw = cell("student_id")
    action = cell("action").lower()
    topic_raw = cell("topic_id")
    value_raw = cell("value") or None

    if action not in _ACTIONS:
        error(
            f"unknown action '{cell('action')}' "
            f"(expected forced/banned/cost/tier/max_rank); row skipped"
        )
        return
    if action == "max_rank":
        try:
            k = int((value_raw or "").strip())
        except ValueError:
            error(
                f"max_rank for student '{student_raw}' requires an integer value in "
                f"1..{MAX_RANK_LIMIT}, got '{value_raw}'; row skipped"
            )
            return
        if not 1 <= k <= MAX_RANK_LIMIT:
            error(
                f"max_rank for student '{student_raw}' must be in 1..{MAX_RANK_LIMIT}, "
                f"got '{value_raw}'; row skipped"
            )
            return
    elif action in ("cost", "tier"):
        try:
            int((value_raw or "").strip())
        except ValueError:
            error(
                f"{action} for student '{student_raw}', topic '{topic_raw}' requires an "
                f"integer value, got '{value_raw}'; row skipped"
            )
            return
    data.rows.append((student_raw, action, topic_raw, value_raw))


def apply_overrides(
    students: list[Student],
    ov: OverridesData,
    matcher: IdMatcher,
    topic_matcher: IdMatcher,
    survey_code_map: dict[str, str] | None = None,
) -> tuple[list[Student], ParseReport]:
    report = ParseReport()
    resolve_topic = _make_topic_ref_resolver(survey_code_map, topic_matcher)
    index_by_id = {student.student_id: i for i, student in enumerate(students)}
    new_students = list(students)
    forced_seen: set[str] = set()
    max_rank_seen: dict[str, int] = {}

    for student_raw, action, topic_raw, value_raw in ov.rows:
        student_id = matcher.resolve(student_raw)
        if action == "max_rank":
            idx = index_by_id.get(student_id) if student_id is not None else None
            if idx is None:
                report.errors.append(
                    f"override for student '{student_raw}', topic '{topic_raw}': unknown student id"
                )
                continue
            try:
                k = int(str(value_raw).strip())
            except (TypeError, ValueError):
                report.errors.append(
                    f"max_rank override for student '{student_raw}' requires an integer "
                    f"value in 1..{MAX_RANK_LIMIT}, got '{value_raw}'"
                )
                continue
            if not 1 <= k <= MAX_RANK_LIMIT:
                report.errors.append(
                    f"max_rank override for student '{student_raw}' must be in "
                    f"1..{MAX_RANK_LIMIT}, got '{value_raw}'"
                )
                continue
            if student_id in max_rank_seen:
                report.errors.append(
                    f"duplicate max_rank override for student '{student_raw}' ({student_id}); "
                    f"keeping {max_rank_seen[student_id]}"
                )
                continue
            max_rank_seen[student_id] = k
            new_students[idx] = replace(new_students[idx], max_rank=k)
            continue
        topic_id = resolve_topic(topic_raw)
        if student_id is None or topic_id is None:
            problem = "unknown student id" if student_id is None else "unknown topic id"
            report.errors.append(
                f"override for student '{student_raw}', topic '{topic_raw}': {problem}"
            )
            continue
        idx = index_by_id.get(student_id)
        if idx is None:
            report.errors.append(
                f"override for student '{student_raw}', topic '{topic_raw}': "
                f"resolved id '{student_id}' not among students"
            )
            continue
        student = new_students[idx]

        if action == "forced":
            if student_id in forced_seen:
                report.errors.append(
                    f"duplicate forced override for student '{student_raw}' "
                    f"({student_id}); keeping '{student.forced_topic}'"
                )
                continue
            forced_seen.add(student_id)
            new_students[idx] = replace(student, forced_topic=topic_id)
        elif action == "banned":
            if topic_id not in student.banned_topics:
                new_students[idx] = replace(
                    student, banned_topics=(*student.banned_topics, topic_id)
                )
        elif action == "tier":
            if topic_id not in student.preferences:
                report.errors.append(
                    f"tier override for student '{student_raw}': topic '{topic_raw}' "
                    "is not among the student's ranked topics (ties need ranked topics)"
                )
                continue
            try:
                value = int(str(value_raw).strip())
            except (TypeError, ValueError):
                report.errors.append(
                    f"tier override for student '{student_raw}', topic '{topic_raw}' "
                    f"requires an integer value, got '{value_raw}'"
                )
                continue
            tiers = list(student.pref_tiers or range(1, len(student.preferences) + 1))
            tiers[student.preferences.index(topic_id)] = value
            new_students[idx] = replace(student, pref_tiers=tuple(tiers))
        elif action == "cost":
            try:
                value = int(str(value_raw).strip())
            except (TypeError, ValueError):
                report.errors.append(
                    f"cost override for student '{student_raw}', topic '{topic_raw}' "
                    f"requires an integer value, got '{value_raw}'"
                )
                continue
            cost_overrides = dict(student.cost_overrides)
            cost_overrides[topic_id] = value
            new_students[idx] = replace(student, cost_overrides=cost_overrides)

    return new_students, report


def _make_topic_ref_resolver(
    survey_code_map: dict[str, str] | None,
    topic_matcher: IdMatcher,
):
    code_ci = (
        {key.casefold(): value for key, value in survey_code_map.items()} if survey_code_map else {}
    )

    def resolve(raw: str) -> str | None:
        text = raw.strip()
        if not text:
            return None
        if code_ci:
            mapped = survey_code_map.get(text) or code_ci.get(text.casefold())  # type: ignore[union-attr]
            if mapped is not None:
                return mapped
        resolved = topic_matcher.resolve(text)
        if resolved is None:
            return None
        if code_ci:
            return survey_code_map.get(resolved) or code_ci.get(resolved.casefold(), resolved)  # type: ignore[union-attr]
        return resolved

    return resolve


def normalize_student_ids(
    students: list[Student],
    survey_code_map: dict[str, str],
    topic_matcher: IdMatcher,
) -> tuple[list[Student], ParseReport]:
    report = ParseReport()
    to_topic_id = _make_topic_ref_resolver(survey_code_map, topic_matcher)

    new_students = list(students)
    for idx, student in enumerate(students):
        changed = False
        unknown: list[str] = []

        def map_or_keep(raw: str, unknown: list[str] = unknown) -> str:
            nonlocal changed
            topic_id = to_topic_id(raw)
            if topic_id is None:
                unknown.append(raw)
                return raw
            changed = changed or topic_id != raw
            return topic_id

        prefs = tuple(map_or_keep(raw) for raw in student.preferences)
        forced = None if student.forced_topic is None else map_or_keep(student.forced_topic)
        banned = tuple(map_or_keep(raw) for raw in student.banned_topics)
        costs = {map_or_keep(raw): value for raw, value in student.cost_overrides.items()}

        if unknown:
            report.warnings.append(
                f"student '{student.student_id}': unknown topic code(s) left as-is: "
                + ", ".join(f"'{raw}'" for raw in unknown)
            )
        if changed:
            new_students[idx] = replace(
                student,
                preferences=prefs,
                forced_topic=forced,
                banned_topics=banned,
                cost_overrides=costs,
            )
    return new_students, report
