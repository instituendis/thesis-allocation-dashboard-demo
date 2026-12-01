from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from thesis_allocation.io import capacity_columns, topic_columns
from thesis_allocation.io.capacities import parse_capacities
from thesis_allocation.io.topics import (
    HEADER_ALIASES,
    capacities_evidence,
    looks_like_topics_master,
    parse_topics,
    topics_master_evidence,
)

_SITE = importlib.util.find_spec("thesis_allocation.io.topic_columns_site") is not None

_ROWS = (
    "t01,T01,Title one,c01,Coach One,Track A,dep1,6,10,4,12\n"
    "t02,T02,Title two,c01,Coach One,Track A,dep1,4,10,4,12\n"
)
_MASTER = ",".join(topic_columns.CANONICAL_COLUMNS) + "\n" + _ROWS


def _write(tmp_path: Path, text: str, name: str = "topics.csv") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def _entities(path: Path) -> tuple[list, list, list, dict[str, str]]:
    data = parse_topics(path)
    assert data.errors == [] and data.warnings == []
    return (
        [
            (t.topic_id, t.survey_code, t.title, t.coach_ids, t.department_id, t.capacity)
            for t in data.topics
        ],
        [(c.coach_id, c.name, c.capacity) for c in data.coaches],
        [(d.department_id, d.desired_min, d.desired_max) for d in data.departments],
        data.survey_code_map,
    )


def test_the_canonical_header_is_pinned() -> None:
    assert topic_columns.CANONICAL_COLUMNS == (
        "topic_id",
        "survey_code",
        "title",
        "coach_id",
        "coach_name",
        "profile",
        "department_id",
        "topic_max",
        "coach_max",
        "department_min",
        "department_max",
    )


def test_shared_columns_carry_the_capacity_files_names() -> None:
    shared = (
        "SURVEY_CODE",
        "TITLE",
        "COACH_ID",
        "COACH_NAME",
        "DEPARTMENT_ID",
        "TOPIC_MAX",
        "COACH_MAX",
        "DEPARTMENT_MIN",
        "DEPARTMENT_MAX",
    )
    for name in shared:
        assert getattr(topic_columns, name) == getattr(capacity_columns, name)


def test_a_canonical_master_parses(tmp_path: Path) -> None:
    topics, coaches, departments, codes = _entities(_write(tmp_path, _MASTER))
    assert topics == [
        ("t01", "T01", "Title one", ("c01",), "dep1", 6),
        ("t02", "T02", "Title two", ("c01",), "dep1", 4),
    ]
    assert coaches == [("c01", "Coach One", 10)]
    assert departments == [("dep1", 4, 12)]
    assert codes == {"T01": "t01", "T02": "t02"}


def test_spacing_case_and_the_common_aliases_are_read(tmp_path: Path) -> None:
    header = (
        "Topic id,Survey Code,Topic,Coach Id,Coach,Profile,Department,"
        "Topic max,Coach max,Department min,Department max\n"
    )
    assert _entities(_write(tmp_path, header + _ROWS, "spaced.csv")) == _entities(
        _write(tmp_path, _MASTER)
    )


def test_every_canonical_name_is_its_own_alias() -> None:
    for name in topic_columns.CANONICAL_COLUMNS:
        assert HEADER_ALIASES[name] == name
    assert HEADER_ALIASES["topic"] == topic_columns.TITLE
    assert HEADER_ALIASES["coach"] == topic_columns.COACH_NAME
    assert HEADER_ALIASES["department"] == topic_columns.DEPARTMENT_ID
    assert set(HEADER_ALIASES.values()) == set(topic_columns.CANONICAL_COLUMNS)


def test_the_markers_tell_the_two_files_apart() -> None:
    master = list(topic_columns.CANONICAL_COLUMNS)
    capacity = list(capacity_columns.CANONICAL_COLUMNS)
    assert looks_like_topics_master(master)
    assert not looks_like_topics_master(capacity)
    shared = set(master) & set(capacity)
    assert not shared & topic_columns.topics_only_columns()
    assert not shared & capacity_columns.capacity_only_columns()
    assert len(set(capacity) & capacity_columns.capacity_only_columns()) >= 2
    assert not set(master) & capacity_columns.capacity_only_columns()


def _steered(errors: list[str], kind: str, evidence: str) -> bool:
    return (
        len(errors) == 1
        and f"this looks like a {kind}" in errors[0]
        and f"(its header carries {evidence})" in errors[0]
    )


def test_a_canonical_master_in_the_capacities_slot_is_steered(tmp_path: Path) -> None:
    data = parse_capacities(_write(tmp_path, _MASTER, "topics-master.csv"))
    assert _steered(data.errors, "topics master", "topic_id / profile master columns")
    assert data.errors[0].startswith("topics-master.csv: ")
    assert data.topics == [] and data.coaches == [] and data.departments == []


def test_a_canonical_capacity_file_in_the_topics_slot_is_steered(tmp_path: Path) -> None:
    header = ",".join(capacity_columns.CANONICAL_COLUMNS)
    row = "k01,k01_x,T01,Short,Title one,c01,Coach One,c01_x,dep1,1,-,6,1,-,10,4,-,12"
    assert len(row.split(",")) == len(capacity_columns.CANONICAL_COLUMNS)
    data = parse_topics(_write(tmp_path, f"{header}\n{row}\n", "capacities.csv"))
    key = capacity_columns.label(capacity_columns.TOPIC_KEY)
    assert _steered(data.errors, "capacities file", f"{key} / min-target-max capacity columns")
    assert data.errors[0].startswith("capacities.csv: ")
    assert data.topics == [] and data.coaches == []


def _without(text: str, column: str) -> str:
    rows = [line.split(",") for line in text.splitlines()]
    drop = rows[0].index(column)
    return "".join(",".join(c for i, c in enumerate(row) if i != drop) + "\n" for row in rows)


def test_a_master_without_its_optional_columns_is_still_steered(tmp_path: Path) -> None:
    key = capacity_columns.label(capacity_columns.TOPIC_KEY)
    for text in (_without(_MASTER, "profile"), "topic_id,title,topic_max\nt01,Title one,6\n"):
        data = parse_capacities(_write(tmp_path, text, "topics-master.csv"))
        assert _steered(data.errors, "topics master", f"topic_id and no {key} column")


def test_a_minimal_capacity_file_in_the_topics_slot_is_steered(tmp_path: Path) -> None:
    key = capacity_columns.label(capacity_columns.TOPIC_KEY)
    text = "topic_key,title,topic_max\nk01,Title one,6\nk02,Title two,4\n"
    data = parse_topics(_write(tmp_path, text, "capacities.csv"))
    assert _steered(data.errors, "capacities file", f"{key} and no topic_id column")


def test_a_header_with_both_keys_is_left_to_its_own_parser(tmp_path: Path) -> None:
    both = "topic_id,topic_key,title,topic_max\nt01,k01,Title one,6\n"
    assert not looks_like_topics_master(both.splitlines()[0].split(","))
    assert parse_topics(_write(tmp_path, both, "both.csv")).errors == []
    assert parse_capacities(_write(tmp_path, both, "both-c.csv")).errors == []


def test_the_key_column_is_known_under_every_spelling(monkeypatch: pytest.MonkeyPatch) -> None:
    respelled = ["subject_id", "title", "topic_max"]
    assert topics_master_evidence(respelled) is None
    assert capacities_evidence(["topic_key", "subject_id", "title"]) is not None
    monkeypatch.setitem(HEADER_ALIASES, "subject_id", topic_columns.TOPIC_ID)
    key = capacity_columns.label(capacity_columns.TOPIC_KEY)
    topic_id = topic_columns.label(topic_columns.TOPIC_ID)
    assert topics_master_evidence(respelled) == f"{topic_id} and no {key} column"
    assert capacities_evidence(["topic_key", "subject_id", "title"]) is None


def test_a_missing_required_column_is_one_error_not_one_per_row(tmp_path: Path) -> None:
    rows = "".join(f"t{i:02d},Title {i}\n" for i in range(1, 28))
    data = parse_topics(_write(tmp_path, "topic_id,title\n" + rows, "bare.csv"))
    maximum = topic_columns.label(topic_columns.TOPIC_MAX)
    assert data.errors == [f"bare.csv: missing required column(s): {maximum}"]
    assert data.topics == []

    data = parse_topics(_write(tmp_path, "topic_id,title,topic_max\n" + rows, "no-max.csv"))
    assert len(data.errors) == 28
    assert "bad or empty maximum students per topic" in data.errors[0]

    data = parse_capacities(_write(tmp_path, "topic_key,coach_id\nk01,c01\nk02,c01\n", "c.csv"))
    assert data.errors == ["c.csv: missing required column(s): title"]


def test_a_master_with_only_the_required_columns_loads(tmp_path: Path) -> None:
    text = "topic_id,title,topic_max\nt01,Title one,6\nt02,Title two,4\n"
    data = parse_topics(_write(tmp_path, text))
    assert data.errors == []
    assert [(t.topic_id, t.capacity, t.coach_ids, t.department_id) for t in data.topics] == [
        ("t01", 6, (), ""),
        ("t02", 4, (), ""),
    ]
    assert len(data.warnings) == 4


@pytest.mark.skipif(_SITE, reason="a site module names its own spellings")
def test_without_a_site_module_the_canonical_names_stand_alone() -> None:
    assert topic_columns.label(topic_columns.DEPARTMENT_MIN) == "department_min"
    assert topic_columns.label(topic_columns.TOPIC_MAX) == "topic_max"
    assert topic_columns.topics_only_columns() == frozenset({"topic_id", "profile"})
    assert set(HEADER_ALIASES) == set(topic_columns.CANONICAL_COLUMNS) | {
        "topic",
        "coach",
        "department",
    }
