from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from thesis_allocation.engine.entities import (
    UNCONSTRAINED_CAPACITY,
    Coach,
    Department,
    Topic,
)
from thesis_allocation.io import capacity_columns as cc
from thesis_allocation.io.fold import Folded, department_errors, report_conflicts
from thesis_allocation.io.grid import cell, map_header, parse_int, read_grid, read_grid_bytes
from thesis_allocation.io.report import ParseReport
from thesis_allocation.io.topics import topics_master_evidence

__all__ = ["CapacitiesData", "HEADER_ALIASES", "parse_capacities", "parse_capacities_bytes"]


@dataclass
class CapacitiesData(ParseReport):
    topics: list[Topic] = field(default_factory=list)
    coaches: list[Coach] = field(default_factory=list)
    departments: list[Department] = field(default_factory=list)

    @property
    def survey_code_map(self) -> dict[str, str]:
        return {t.survey_code: t.topic_id for t in self.topics if t.survey_code}


_TOPIC_ID = cc.TOPIC_KEY
_TOPIC_SHORT = cc.TOPIC_TAG
_SURVEY_CODE = cc.SURVEY_CODE
_SHORT_DESCRIPTION = cc.SUMMARY
_TITLE = cc.TITLE
_COACH_ID = cc.COACH_ID
_COACH_NAME = cc.COACH_NAME
_COACH_SHORT = cc.COACH_TAG
_DEPARTMENT_ID = cc.DEPARTMENT_ID
_MIN_PER_TOPIC = cc.TOPIC_MIN
_TARGET_PER_TOPIC = cc.TOPIC_TARGET
_MAX_PER_TOPIC = cc.TOPIC_MAX
_MIN_PER_COACH = cc.COACH_MIN
_TARGET_PER_COACH = cc.COACH_TARGET
_MAX_PER_COACH = cc.COACH_MAX
_DEPT_MIN = cc.DEPARTMENT_MIN
_DEPT_TARGET = cc.DEPARTMENT_TARGET
_DEPT_MAX = cc.DEPARTMENT_MAX

_REQUIRED_COLUMNS = (_TOPIC_ID, _TITLE)

_UNDETERMINED: tuple[str, ...] = ("", "-")


HEADER_ALIASES: dict[str, str] = cc.header_aliases()


def parse_capacities(path: str | Path) -> CapacitiesData:
    file_path = Path(path)
    return _parse_grid(file_path.name, read_grid(file_path))


def parse_capacities_bytes(name: str, data: bytes) -> CapacitiesData:
    return _parse_grid(name, read_grid_bytes(name, data, "capacities.ods"))


@dataclass
class _TopicAcc:
    title: str
    short_id: str
    survey_code: str
    department_id: str
    minimum: Folded = field(default_factory=lambda: Folded(value=0))
    target: Folded = field(default_factory=lambda: Folded(value=None))
    maximum: Folded = field(default_factory=lambda: Folded(value=UNCONSTRAINED_CAPACITY))
    coach_ids: list[str] = field(default_factory=list)
    row: int = 0


@dataclass
class _CoachAcc:
    name: str
    short_id: str
    row: int
    minimum: Folded = field(default_factory=lambda: Folded(value=0))
    target: Folded = field(default_factory=lambda: Folded(value=None))
    maximum: Folded = field(default_factory=lambda: Folded(value=UNCONSTRAINED_CAPACITY))


@dataclass
class _DeptAcc:
    minimum: Folded = field(default_factory=lambda: Folded(value=None))
    target: Folded = field(default_factory=lambda: Folded(value=None))
    maximum: Folded = field(default_factory=lambda: Folded(value=None))


def _parse_grid(name: str, rows: list[list[str]]) -> CapacitiesData:
    data = CapacitiesData()
    topic_acc: dict[str, _TopicAcc] = {}
    coach_acc: dict[str, _CoachAcc] = {}
    dept_acc: dict[str, _DeptAcc] = {}

    columns: dict[str, int] = {}
    header_seen = False
    for row_no, row in enumerate(rows, start=1):
        if all(not cell.strip() for cell in row):
            continue
        if not header_seen:
            evidence = topics_master_evidence(row)
            if evidence is not None:
                data.errors.append(
                    f"{name}: this looks like a topics master (its header carries "
                    f"{evidence}) — load it in "
                    "the 'Topics master' slot (Upload page) or via CLI --topics, "
                    "not as the capacities file"
                )
                return data
            columns = map_header(row, HEADER_ALIASES)
            missing = [col for col in _REQUIRED_COLUMNS if col not in columns]
            if missing:
                data.errors.append(f"{name}: missing required column(s): {_labels(missing)}")
                return data
            header_seen = True
            continue
        _parse_row(name, row_no, row, columns, data, topic_acc, coach_acc, dept_acc)

    if not header_seen:
        data.errors.append(
            f"{name}: missing required column(s): {_labels(_REQUIRED_COLUMNS)}"
            " (no header row found)"
        )
        return data
    if not topic_acc:
        data.errors.append(f"{name}: no valid topic rows found")
        return data

    for topic_id, acc in topic_acc.items():
        report_conflicts(
            name,
            f"topic '{topic_id}'",
            (
                ("minimum students per topic", acc.minimum),
                ("target students per topic", acc.target),
                ("maximum students per topic", acc.maximum),
            ),
            data.errors,
            anchor_row=acc.row,
        )
        data.topics.append(
            Topic(
                topic_id=topic_id,
                survey_code=acc.survey_code,
                title=acc.title,
                coach_ids=tuple(acc.coach_ids),
                department_id=acc.department_id,
                profile="",
                capacity=acc.maximum.value,
                short_id=acc.short_id,
                min_capacity=acc.minimum.value,
                target=acc.target.value,
            )
        )
    for cid, acc in coach_acc.items():
        report_conflicts(
            name,
            f"coach '{cid}'",
            (
                ("minimum students per coach", acc.minimum),
                ("target students per coach", acc.target),
                ("maximum students per coach", acc.maximum),
            ),
            data.errors,
            anchor_row=acc.row,
        )
        data.coaches.append(
            Coach(
                coach_id=cid,
                name=acc.name,
                capacity=acc.maximum.value,
                short_id=acc.short_id,
                min_capacity=acc.minimum.value,
                target=acc.target.value,
            )
        )
    for did, acc in dept_acc.items():
        department_errors(
            name,
            did,
            (
                ("desired minimum", acc.minimum),
                ("target", acc.target),
                ("desired maximum", acc.maximum),
            ),
            data.errors,
        )
        data.departments.append(
            Department(
                department_id=did,
                desired_min=acc.minimum.value if acc.minimum.value is not None else 0,
                desired_max=acc.maximum.value,
                target=acc.target.value,
            )
        )
    return data


def _labels(names: tuple[str, ...] | list[str]) -> str:
    return ", ".join(cc.label(n) for n in names)


def _undetermined(raw: str) -> bool:
    return raw in _UNDETERMINED


def _parse_topic_int(raw: str) -> int | None | str:
    if _undetermined(raw):
        return None
    value = parse_int(raw)
    return "bad" if value is None else value


def _parse_coach_int(raw: str) -> int | None:
    return parse_int(raw) if not _undetermined(raw) else None


def _parse_row(
    name: str,
    row_no: int,
    row: list[str],
    columns: dict[str, int],
    data: CapacitiesData,
    topic_acc: dict[str, _TopicAcc],
    coach_acc: dict[str, _CoachAcc],
    dept_acc: dict[str, _DeptAcc],
) -> None:
    def error(msg: str) -> None:
        data.errors.append(f"{name}: row {row_no}: {msg}")

    def warn(msg: str) -> None:
        data.warnings.append(f"{name}: row {row_no}: {msg}")

    topic_id = cell(row, columns, _TOPIC_ID)
    if not topic_id:
        error(f"empty {cc.label(_TOPIC_ID)}; row skipped")
        return
    title = cell(row, columns, _TITLE)
    if not title:
        error(f"topic '{topic_id}': empty title; row skipped")
        return

    t_min_raw = cell(row, columns, _MIN_PER_TOPIC)
    t_target_raw = cell(row, columns, _TARGET_PER_TOPIC)
    t_max_raw = cell(row, columns, _MAX_PER_TOPIC)
    t_min = _parse_topic_int(t_min_raw)
    t_target = _parse_topic_int(t_target_raw)
    t_max = _parse_topic_int(t_max_raw)
    if "bad" in (t_min, t_target, t_max):
        for label, value in (
            ("minimum students per topic", t_min_raw),
            ("target students per topic", t_target_raw),
            ("maximum students per topic", t_max_raw),
        ):
            if _parse_topic_int(value) == "bad":
                error(f"topic '{topic_id}': bad {label} '{value}'; row skipped")
        return

    acc = topic_acc.get(topic_id)
    if acc is None:
        survey_code = cell(row, columns, _SURVEY_CODE) or topic_id.upper()
        previous_topic = next(
            (tid for tid, seen in topic_acc.items() if seen.survey_code == survey_code), None
        )
        if previous_topic is not None and previous_topic != topic_id:
            error(
                f"duplicate survey code '{survey_code}' "
                f"({previous_topic} vs {topic_id}); survey code keeps {previous_topic}"
            )
        acc = _TopicAcc(
            title=title,
            short_id=cell(row, columns, _TOPIC_SHORT),
            survey_code=survey_code,
            department_id=cell(row, columns, _DEPARTMENT_ID),
            row=row_no,
        )
        topic_acc[topic_id] = acc
    elif title != acc.title:
        warn(f"topic '{topic_id}': title differs from row {acc.row}; keeping first")
    acc.minimum.fold(row_no, t_min)
    acc.target.fold(row_no, t_target)
    acc.maximum.fold(row_no, t_max)

    coach_id = cell(row, columns, _COACH_ID)
    if not coach_id:
        warn(f"topic '{topic_id}': empty {cc.label(_COACH_ID)}; row kept without coach")
    else:
        if coach_id not in acc.coach_ids:
            acc.coach_ids.append(coach_id)
        c_min = _parse_coach_int(cell(row, columns, _MIN_PER_COACH))
        c_target = _parse_coach_int(cell(row, columns, _TARGET_PER_COACH))
        c_max = _parse_coach_int(cell(row, columns, _MAX_PER_COACH))
        for raw, parsed, label in (
            (cell(row, columns, _MIN_PER_COACH), c_min, "minimum students per coach"),
            (cell(row, columns, _TARGET_PER_COACH), c_target, "target students per coach"),
            (cell(row, columns, _MAX_PER_COACH), c_max, "maximum students per coach"),
        ):
            if not _undetermined(raw) and parsed is None:
                warn(f"coach '{coach_id}': bad {label} '{raw}'; coach value left undetermined")
        coach = coach_acc.get(coach_id)
        if coach is None:
            coach = _CoachAcc(
                name=cell(row, columns, _COACH_NAME),
                short_id=cell(row, columns, _COACH_SHORT),
                row=row_no,
            )
            coach_acc[coach_id] = coach
        coach.minimum.fold(row_no, c_min)
        coach.target.fold(row_no, c_target)
        coach.maximum.fold(row_no, c_max)

    department_id = cell(row, columns, _DEPARTMENT_ID)
    if not department_id:
        warn(f"topic '{topic_id}': empty {cc.label(_DEPARTMENT_ID)}; topic kept without department")
    else:
        _fold_department(
            row_no,
            dept_acc,
            department_id,
            cell(row, columns, _DEPT_MIN),
            cell(row, columns, _DEPT_TARGET),
            cell(row, columns, _DEPT_MAX),
        )


def _fold_department(
    row_no: int,
    dept_acc: dict[str, _DeptAcc],
    department_id: str,
    desired_min_raw: str,
    target_raw: str,
    desired_max_raw: str,
) -> None:
    acc = dept_acc.setdefault(department_id, _DeptAcc())
    acc.minimum.fold_cell(row_no, desired_min_raw, undetermined=_UNDETERMINED)
    acc.target.fold_cell(row_no, target_raw, undetermined=_UNDETERMINED)
    acc.maximum.fold_cell(row_no, desired_max_raw, undetermined=_UNDETERMINED)
