from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from thesis_allocation.engine.entities import Student
from thesis_allocation.io.ids import IdMatcher
from thesis_allocation.io.overrides import (
    OverridesData,
    apply_overrides,
    normalize_student_ids,
    parse_overrides,
    parse_overrides_bytes,
)


def _matchers(small_world: dict[str, list]) -> tuple[IdMatcher, IdMatcher]:
    student_matcher = IdMatcher(s.student_id for s in small_world["students"])
    topic_matcher = IdMatcher(t.topic_id for t in small_world["topics"])
    return student_matcher, topic_matcher


def _student(students: list[Student], sid: str) -> Student:
    return next(s for s in students if s.student_id == sid)


def test_forced_banned_cost_applied_immutably(small_world: dict[str, list]) -> None:
    students: list[Student] = small_world["students"]
    student_matcher, topic_matcher = _matchers(small_world)
    ov = OverridesData(
        rows=[
            ("s1", "forced", "t2", None),
            ("s2", "banned", "t3", None),
            ("s1", "cost", "t1", "42"),
        ]
    )

    new_students, report = apply_overrides(students, ov, student_matcher, topic_matcher)

    assert report.errors == []
    s1, s2 = _student(new_students, "s1"), _student(new_students, "s2")
    assert s1.forced_topic == "t2"
    assert s1.cost_overrides == {"t1": 42}
    assert s2.banned_topics == ("t3",)

    assert new_students is not students
    assert s1 is not _student(students, "s1")
    assert s2 is not _student(students, "s2")
    assert _student(students, "s1").forced_topic is None
    assert _student(students, "s1").cost_overrides == {}
    assert _student(students, "s2").banned_topics == ()
    assert _student(students, "s3") is new_students[2]


def test_banned_rows_deduplicate_and_accumulate(small_world: dict[str, list]) -> None:
    students: list[Student] = small_world["students"]
    student_matcher, topic_matcher = _matchers(small_world)
    ov = OverridesData(
        rows=[
            ("s1", "banned", "t2", None),
            ("s1", "banned", "t2", None),
            ("s1", "banned", "t3", None),
        ]
    )

    new_students, report = apply_overrides(students, ov, student_matcher, topic_matcher)

    assert report.errors == []
    assert _student(new_students, "s1").banned_topics == ("t2", "t3")


def test_duplicate_forced_is_error_first_wins(small_world: dict[str, list]) -> None:
    students: list[Student] = small_world["students"]
    student_matcher, topic_matcher = _matchers(small_world)
    ov = OverridesData(
        rows=[
            ("s1", "forced", "t2", None),
            ("s1", "forced", "t3", None),
        ]
    )

    new_students, report = apply_overrides(students, ov, student_matcher, topic_matcher)

    assert len(report.errors) == 1
    assert _student(new_students, "s1").forced_topic == "t2"


def test_unresolvable_ids_error_names_both_raw_ids(small_world: dict[str, list]) -> None:
    students: list[Student] = small_world["students"]
    student_matcher, topic_matcher = _matchers(small_world)
    ov = OverridesData(
        rows=[
            ("ghost", "banned", "t1", None),
            ("s1", "banned", "t99", None),
        ]
    )

    new_students, report = apply_overrides(students, ov, student_matcher, topic_matcher)

    assert len(report.errors) == 2
    assert "'ghost'" in report.errors[0] and "'t1'" in report.errors[0]
    assert "'s1'" in report.errors[1] and "'t99'" in report.errors[1]
    assert all(s is o for s, o in zip(new_students, students, strict=True))


def test_cost_override_requires_int(small_world: dict[str, list]) -> None:
    students: list[Student] = small_world["students"]
    student_matcher, topic_matcher = _matchers(small_world)
    ov = OverridesData(rows=[("s1", "cost", "t1", "abc")])

    new_students, report = apply_overrides(students, ov, student_matcher, topic_matcher)

    assert len(report.errors) == 1
    assert _student(new_students, "s1").cost_overrides == {}
    assert _student(students, "s1").cost_overrides == {}


def test_apply_overrides_resolves_survey_codes_via_map(small_world: dict[str, list]) -> None:
    students: list[Student] = small_world["students"]
    student_matcher = IdMatcher(s.student_id for s in students)
    union_matcher = IdMatcher(["t1", "t2", "t3", "T1", "T2", "T3"])
    code_map = {"T1": "t1", "T2": "t2", "T3": "t3"}
    ov = OverridesData(
        rows=[
            ("s1", "forced", "T2", None),
            ("s2", "banned", "t3", None),
            ("s1", "cost", "T1", "7"),
        ]
    )

    new_students, report = apply_overrides(
        students, ov, student_matcher, union_matcher, survey_code_map=code_map
    )

    assert report.errors == []
    assert _student(new_students, "s1").forced_topic == "t2"
    assert _student(new_students, "s1").cost_overrides == {"t1": 7}
    assert _student(new_students, "s2").banned_topics == ("t3",)
    assert _student(students, "s1").forced_topic is None


def test_apply_overrides_without_map_keeps_union_matcher_behaviour(
    small_world: dict[str, list],
) -> None:
    students: list[Student] = small_world["students"]
    student_matcher = IdMatcher(s.student_id for s in students)
    union_matcher = IdMatcher(["t1", "t2", "t3", "T5"])
    ov = OverridesData(rows=[("s1", "forced", "T5", None)])

    new_students, report = apply_overrides(students, ov, student_matcher, union_matcher)

    assert report.errors == []
    assert _student(new_students, "s1").forced_topic == "T5"


def test_apply_max_rank_sets_the_personal_cap(small_world: dict[str, list]) -> None:
    students: list[Student] = small_world["students"]
    student_matcher, topic_matcher = _matchers(small_world)
    ov = OverridesData(rows=[("s1", "max_rank", "", "2"), ("s2", "max_rank", "t3", "5")])

    new_students, report = apply_overrides(students, ov, student_matcher, topic_matcher)

    assert report.errors == []
    s1, s2 = _student(new_students, "s1"), _student(new_students, "s2")
    assert s1.max_rank == 2
    assert s2.max_rank == 5
    assert s1 is not _student(students, "s1")
    assert _student(students, "s1").max_rank is None
    assert _student(students, "s2").max_rank is None
    assert _student(new_students, "s3") is students[2]


def test_apply_max_rank_duplicate_is_error_first_wins(small_world: dict[str, list]) -> None:
    students: list[Student] = small_world["students"]
    student_matcher, topic_matcher = _matchers(small_world)
    ov = OverridesData(rows=[("s1", "max_rank", "", "2"), ("s1", "max_rank", "", "4")])

    new_students, report = apply_overrides(students, ov, student_matcher, topic_matcher)

    assert len(report.errors) == 1
    assert "duplicate max_rank override" in report.errors[0]
    assert "keeping 2" in report.errors[0]
    assert _student(new_students, "s1").max_rank == 2


def test_apply_max_rank_unknown_student_and_out_of_range_cap(small_world: dict[str, list]) -> None:
    students: list[Student] = small_world["students"]
    student_matcher, topic_matcher = _matchers(small_world)
    ov = OverridesData(rows=[("ghost", "max_rank", "", "2"), ("s1", "max_rank", "", "9")])

    new_students, report = apply_overrides(students, ov, student_matcher, topic_matcher)

    assert len(report.errors) == 2
    assert "'ghost'" in report.errors[0]
    assert "must be in 1..5" in report.errors[1]
    assert all(s is o for s, o in zip(new_students, students, strict=True))


def test_pipeline_apply_student_overrides_sets_max_rank(
    small_world: dict[str, list],
) -> None:
    from types import SimpleNamespace

    from thesis_allocation.io.pipeline import apply_student_overrides

    source = SimpleNamespace(
        topics=small_world["topics"], survey_code_map={"T1": "t1", "T2": "t2", "T3": "t3"}
    )
    ov = OverridesData(rows=[("s1", "max_rank", "", "3")])

    new_students, report = apply_student_overrides(small_world["students"], ov, source)

    assert report.errors == []
    assert _student(new_students, "s1").max_rank == 3


def test_parse_overrides_aliases_case_and_unknown_action(tmp_path: Path) -> None:
    path = tmp_path / "overrides.csv"
    path.write_text(
        "student,action,topic,value\ns1,Forced,t2,\ns2,BANNED,t3,\ns1,cost,t1,42\ns1,ignore,t1,1\n",
        encoding="utf-8",
    )
    data = parse_overrides(path)

    assert len(data.rows) == 3
    assert [row[1] for row in data.rows] == ["forced", "banned", "cost"]
    assert data.rows[2] == ("s1", "cost", "t1", "42")
    assert len(data.errors) == 1
    assert "unknown action 'ignore'" in data.errors[0]


def test_parse_overrides_cost_without_int_is_skipped(tmp_path: Path) -> None:
    path = tmp_path / "overrides.csv"
    path.write_text(
        "student_id,action,topic_id,value\ns1,cost,t1,abc\ns1,cost,t1,\ns2,cost,t2,7\n",
        encoding="utf-8",
    )
    data = parse_overrides(path)

    assert data.rows == [("s2", "cost", "t2", "7")]
    assert len(data.errors) == 2


def test_parse_overrides_empty_and_header_only_are_fine(tmp_path: Path) -> None:
    empty = tmp_path / "empty.csv"
    empty.write_text("", encoding="utf-8")
    data = parse_overrides(empty)
    assert data.rows == [] and data.errors == []

    header_only = tmp_path / "header.csv"
    header_only.write_text("student_id,action,topic_id,value\n", encoding="utf-8")
    data = parse_overrides(header_only)
    assert data.rows == [] and data.errors == []


def test_parse_overrides_missing_required_columns_is_fatal(tmp_path: Path) -> None:
    path = tmp_path / "bad.csv"
    path.write_text("student_id,topic_id\ns1,t1\n", encoding="utf-8")
    data = parse_overrides(path)

    assert data.rows == []
    assert data.errors and "action" in data.errors[0]


def test_parse_overrides_bytes_matches_path_parsing(tmp_path: Path) -> None:
    path = tmp_path / "overrides.csv"
    path.write_text("student_id,action,topic_id,value\ns1,cost,t1,42\n", encoding="utf-8")
    from_bytes = parse_overrides_bytes(path.name, path.read_bytes())
    assert from_bytes.rows == parse_overrides(path).rows
    assert from_bytes.errors == []


def test_parse_overrides_max_rank_rows_with_empty_topic(tmp_path: Path) -> None:
    path = tmp_path / "overrides.csv"
    path.write_text(
        "student_id,action,topic_id,value\ns1,max_rank,,2\ns2,max_rank,t3,5\n", encoding="utf-8"
    )
    data = parse_overrides(path)

    assert data.rows == [("s1", "max_rank", "", "2"), ("s2", "max_rank", "t3", "5")]
    assert data.errors == []


def test_parse_overrides_rejects_bad_max_rank_values(tmp_path: Path) -> None:
    path = tmp_path / "overrides.csv"
    path.write_text(
        "student_id,action,topic_id,value\n"
        "s1,max_rank,,abc\n"
        "s1,max_rank,,\n"
        "s1,max_rank,,0\n"
        "s1,max_rank,,6\n"
        "s2,max_rank,,3\n",
        encoding="utf-8",
    )
    data = parse_overrides(path)

    assert data.rows == [("s2", "max_rank", "", "3")]
    assert len(data.errors) == 4
    assert all("max_rank" in e and "'s1'" in e for e in data.errors)
    assert any("requires an integer value" in e for e in data.errors)
    assert any("must be in 1..5" in e for e in data.errors)


def test_normalize_student_ids_maps_codes_in_all_fields(factories: SimpleNamespace) -> None:
    students = [
        factories.make_student(
            "s1",
            ("T02", "t1"),
            forced_topic="T03",
            banned_topics=("T01",),
            cost_overrides={"T02": 5},
        ),
        factories.make_student("s2", ("t2",)),
    ]
    matcher = IdMatcher(["t1", "t2", "t3", "T01", "T02", "T03"])
    code_map = {"T01": "t1", "T02": "t2", "T03": "t3"}

    new_students, report = normalize_student_ids(students, code_map, matcher)

    assert report.errors == [] and report.warnings == []
    s1, s2 = _student(new_students, "s1"), _student(new_students, "s2")
    assert s1.preferences == ("t2", "t1")
    assert s1.forced_topic == "t3"
    assert s1.banned_topics == ("t1",)
    assert s1.cost_overrides == {"t2": 5}
    assert s2 is students[1]
    assert students[0].preferences == ("T02", "t1")
    assert students[0].forced_topic == "T03"
    assert students[0].cost_overrides == {"T02": 5}
    assert new_students is not students and new_students[0] is not students[0]


def test_normalize_student_ids_case_insensitive_and_topic_only_matcher(
    factories: SimpleNamespace,
) -> None:
    students = [factories.make_student("s1", ("t02",))]
    matcher = IdMatcher(["t1", "t2", "t3"])

    new_students, report = normalize_student_ids(students, {"T02": "t2"}, matcher)

    assert report.warnings == []
    assert _student(new_students, "s1").preferences == ("t2",)


def test_normalize_student_ids_unknown_code_warns_and_stays(factories: SimpleNamespace) -> None:
    students = [factories.make_student("s1", ("T02", "T99"), forced_topic="T42")]
    matcher = IdMatcher(["t1", "t2", "t3"])

    new_students, report = normalize_student_ids(students, {"T02": "t2"}, matcher)

    assert report.errors == []
    assert len(report.warnings) == 1
    assert "'s1'" in report.warnings[0] and "'T99'" in report.warnings[0]
    s1 = _student(new_students, "s1")
    assert s1.preferences == ("t2", "T99")
    assert s1.forced_topic == "T42"
    assert students[0].preferences == ("T02", "T99")
