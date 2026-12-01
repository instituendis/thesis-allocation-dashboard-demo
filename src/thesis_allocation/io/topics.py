from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from thesis_allocation.engine.entities import (
    UNCONSTRAINED_CAPACITY,
    Coach,
    Department,
    Topic,
)
from thesis_allocation.io import capacity_columns, topic_columns
from thesis_allocation.io.fold import Folded, department_errors
from thesis_allocation.io.grid import (
    cell,
    map_header,
    normalise_header,
    parse_int,
    read_grid,
    read_grid_bytes,
)
from thesis_allocation.io.report import ParseReport

__all__ = [
    "HEADER_ALIASES",
    "TopicsData",
    "capacities_evidence",
    "looks_like_topics_master",
    "parse_topics",
    "parse_topics_bytes",
    "topics_master_evidence",
]


@dataclass
class TopicsData(ParseReport):
    topics: list[Topic] = field(default_factory=list)
    coaches: list[Coach] = field(default_factory=list)
    departments: list[Department] = field(default_factory=list)
    survey_code_map: dict[str, str] = field(default_factory=dict)


_TOPIC_ID = topic_columns.TOPIC_ID
_SURVEY_CODE = topic_columns.SURVEY_CODE
_TITLE = topic_columns.TITLE
_COACH_ID = topic_columns.COACH_ID
_COACH_NAME = topic_columns.COACH_NAME
_PROFILE = topic_columns.PROFILE
_DEPARTMENT_ID = topic_columns.DEPARTMENT_ID
_MAX_PER_TOPIC = topic_columns.TOPIC_MAX
_MAX_PER_COACH = topic_columns.COACH_MAX
_DESIRED_MIN = topic_columns.DEPARTMENT_MIN
_DESIRED_MAX = topic_columns.DEPARTMENT_MAX

_REQUIRED_COLUMNS = (_TOPIC_ID, _TITLE, _MAX_PER_TOPIC)

_UNDETERMINED: tuple[str, ...] = ("",)


HEADER_ALIASES: dict[str, str] = topic_columns.header_aliases()


def _labels(names: tuple[str, ...] | list[str]) -> str:
    return ", ".join(topic_columns.label(name) for name in names)


def _has_capacity_key(folded: set[str]) -> bool:
    aliases = capacity_columns.header_aliases()
    return any(aliases.get(spelling) == capacity_columns.TOPIC_KEY for spelling in folded)


def _has_topic_id(folded: set[str]) -> bool:
    return any(HEADER_ALIASES.get(spelling) == _TOPIC_ID for spelling in folded)


def capacities_evidence(header_row: list[str]) -> str | None:
    folded = {normalise_header(cell) for cell in header_row}
    key = capacity_columns.label(capacity_columns.TOPIC_KEY)
    if len(folded & capacity_columns.capacity_only_columns()) >= 2:
        return f"{key} / min-target-max capacity columns"
    if _has_capacity_key(folded) and not _has_topic_id(folded):
        return f"{key} and no {topic_columns.label(_TOPIC_ID)} column"
    return None


def topics_master_evidence(header_row: list[str]) -> str | None:
    folded = {normalise_header(cell) for cell in header_row}
    only = topic_columns.topics_only_columns()
    order = [_TOPIC_ID, *sorted(only - {_TOPIC_ID, _PROFILE}), _PROFILE]
    present = [name for name in order if name in folded & only]
    if len(present) >= 2:
        return f"{' / '.join(present[:2])} master columns"
    if (
        _has_topic_id(folded)
        and not _has_capacity_key(folded)
        and not folded & capacity_columns.capacity_only_columns()
    ):
        key = capacity_columns.label(capacity_columns.TOPIC_KEY)
        return f"{topic_columns.label(_TOPIC_ID)} and no {key} column"
    return None


def looks_like_topics_master(header_row: list[str]) -> bool:
    return topics_master_evidence(header_row) is not None


def parse_topics(path: str | Path) -> TopicsData:
    file_path = Path(path)
    return _parse_grid(file_path.name, read_grid(file_path))


def parse_topics_bytes(name: str, data: bytes) -> TopicsData:
    return _parse_grid(name, read_grid_bytes(name, data, "topics.ods"))


@dataclass
class _CoachAcc:
    name: str
    capacity: int
    row: int


@dataclass
class _DeptAcc:
    minimum: Folded = field(default_factory=lambda: Folded(value=None))
    maximum: Folded = field(default_factory=lambda: Folded(value=None))


def _parse_grid(name: str, rows: list[list[str]]) -> TopicsData:
    data = TopicsData()
    coach_acc: dict[str, _CoachAcc] = {}
    dept_acc: dict[str, _DeptAcc] = {}

    columns: dict[str, int] = {}
    header_seen = False
    for row_no, row in enumerate(rows, start=1):
        if all(not cell.strip() for cell in row):
            continue
        if not header_seen:
            evidence = capacities_evidence(row)
            if evidence is not None:
                data.errors.append(
                    f"{name}: this looks like a capacities file (its header carries "
                    f"{evidence}) — load it in "
                    "the 'Topic / coach / department capacities' slot (Upload page) or "
                    "via CLI --capacities, not as the topics master"
                )
                return data
            columns = map_header(row, HEADER_ALIASES)
            missing = [col for col in _REQUIRED_COLUMNS if col not in columns]
            if missing:
                data.errors.append(f"{name}: missing required column(s): {_labels(missing)}")
                return data
            header_seen = True
            continue
        _parse_row(name, row_no, row, columns, data, coach_acc, dept_acc)

    if not header_seen:
        data.errors.append(
            f"{name}: missing required column(s): {_labels(_REQUIRED_COLUMNS)}"
            " (no header row found)"
        )
        return data
    if not data.topics:
        data.errors.append(f"{name}: no valid topic rows found")
        return data

    data.coaches = [
        Coach(coach_id=cid, name=acc.name, capacity=acc.capacity) for cid, acc in coach_acc.items()
    ]
    for did, acc in dept_acc.items():
        department_errors(
            name,
            did,
            (("desired minimum", acc.minimum), ("desired maximum", acc.maximum)),
            data.errors,
        )
        data.departments.append(
            Department(
                department_id=did,
                desired_min=acc.minimum.value if acc.minimum.value is not None else 0,
                desired_max=acc.maximum.value,
            )
        )
    return data


def _parse_row(
    name: str,
    row_no: int,
    row: list[str],
    columns: dict[str, int],
    data: TopicsData,
    coach_acc: dict[str, _CoachAcc],
    dept_acc: dict[str, _DeptAcc],
) -> None:
    def error(msg: str) -> None:
        data.errors.append(f"{name}: row {row_no}: {msg}")

    def warn(msg: str) -> None:
        data.warnings.append(f"{name}: row {row_no}: {msg}")

    topic_id = cell(row, columns, _TOPIC_ID)
    if not topic_id:
        error("empty topic_id; row skipped")
        return
    if any(topic.topic_id == topic_id for topic in data.topics):
        error(f"duplicate topic_id '{topic_id}'; row skipped")
        return

    capacity = parse_int(cell(row, columns, _MAX_PER_TOPIC))
    if capacity is None:
        error(
            f"topic '{topic_id}': bad or empty maximum students per topic "
            f"'{cell(row, columns, _MAX_PER_TOPIC)}'; topic skipped"
        )
        return
    coach_capacity = parse_int(cell(row, columns, _MAX_PER_COACH))

    survey_code = cell(row, columns, _SURVEY_CODE) or topic_id.upper()
    previous_topic = data.survey_code_map.get(survey_code)
    if previous_topic is not None and previous_topic != topic_id:
        error(
            f"duplicate survey code '{survey_code}' "
            f"({previous_topic} vs {topic_id}); survey-code map keeps {previous_topic}"
        )

    coach_id = cell(row, columns, _COACH_ID)
    department_id = cell(row, columns, _DEPARTMENT_ID)
    if not coach_id:
        warn(f"topic '{topic_id}': empty coach_id; topic kept without coach")
    else:
        if coach_capacity is None:
            warn(
                f"coach '{coach_id}': bad or empty maximum students per coach; "
                f"coach left unconstrained"
            )
            coach_capacity = UNCONSTRAINED_CAPACITY
        _fold_coach(
            data.warnings,
            row_no,
            coach_acc,
            coach_id,
            cell(row, columns, _COACH_NAME),
            coach_capacity,
        )
    if not department_id:
        warn(f"topic '{topic_id}': empty department_id; topic kept without department")
    else:
        _fold_department(
            row_no,
            dept_acc,
            department_id,
            cell(row, columns, _DESIRED_MIN),
            cell(row, columns, _DESIRED_MAX),
        )

    data.topics.append(
        Topic(
            topic_id=topic_id,
            survey_code=survey_code,
            title=cell(row, columns, _TITLE),
            coach_ids=(coach_id,) if coach_id else (),
            department_id=department_id,
            profile=cell(row, columns, _PROFILE),
            capacity=capacity,
        )
    )
    data.survey_code_map.setdefault(survey_code, topic_id)


def _fold_coach(
    warnings: list[str],
    row_no: int,
    coach_acc: dict[str, _CoachAcc],
    coach_id: str,
    coach_name: str,
    capacity: int,
) -> None:
    seen = coach_acc.get(coach_id)
    if seen is None:
        coach_acc[coach_id] = _CoachAcc(name=coach_name, capacity=capacity, row=row_no)
        return
    if seen.capacity != capacity:
        warnings.append(
            f"row {row_no}: coach '{coach_id}': maximum students per coach {capacity} "
            f"differs from {seen.capacity} (row {seen.row}); keeping {seen.capacity}"
        )


def _fold_department(
    row_no: int,
    dept_acc: dict[str, _DeptAcc],
    department_id: str,
    desired_min_raw: str,
    desired_max_raw: str,
) -> None:
    acc = dept_acc.setdefault(department_id, _DeptAcc())
    acc.minimum.fold_cell(row_no, desired_min_raw, undetermined=_UNDETERMINED)
    acc.maximum.fold_cell(row_no, desired_max_raw, undetermined=_UNDETERMINED)
