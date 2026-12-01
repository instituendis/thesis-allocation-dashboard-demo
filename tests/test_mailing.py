from __future__ import annotations

from types import SimpleNamespace

from thesis_allocation.app.mailing import (
    COACH_LIST_HEADER,
    LETTER_SEPARATOR,
    SWAP_CONTACT_LINE,
    coach_list_rows,
    letters_text,
    rank_label,
    student_letters,
)
from thesis_allocation.engine.entities import Assignment, Coach, Department, Student, Topic
from thesis_allocation.engine.explain import explain_allocation


def _assign(
    sid: str, tid: str, rank: int | None, cost: int = 0, coach_id: str | None = None
) -> Assignment:
    return Assignment(
        student_id=sid,
        topic_id=tid,
        preference_rank=rank,
        effective_cost=cost,
        coach_id=coach_id,
    )


def _world(
    factories: SimpleNamespace,
) -> tuple[list[Student], dict[str, Topic], dict[str, Coach], list[Department], list[Assignment]]:
    f = factories
    students = [
        f.make_student("s1", ("t1", "t2", "t3")),
        f.make_student("s2", ("t2", "t1", "t3"), pref_tiers=(1, 1, 2)),
        f.make_student("s3", ("t2", "t1", "t3"), pref_tiers=(1, 1, 2)),
        f.make_student("s4", ("t1", "t2")),
        f.make_student("s5", ("t1", "t2")),
    ]
    topics = [
        f.make_topic("t1", coach_ids=("c2",), title="Alpha topic"),
        f.make_topic("t2", coach_ids=("c2", "c1"), title="Beta topic"),
        f.make_topic("t3", coach_ids=("c10",), title="Gamma topic"),
        f.make_topic("t4", coach_ids=("c2",), title="Delta topic"),
    ]
    coaches = [f.make_coach("c1"), f.make_coach("c2"), f.make_coach("c10")]
    departments = [f.make_department("d1")]
    assignments = [
        _assign("s1", "t1", 1, coach_id="c2"),
        _assign("s2", "t2", 1, coach_id=None),
        _assign("s3", "t3", 2),
        _assign("s4", "t4", None),
    ]
    topics_by_id = {t.topic_id: t for t in topics}
    coaches_by_id = {c.coach_id: c for c in coaches}
    return students, topics_by_id, coaches_by_id, departments, assignments


def _rows(factories: SimpleNamespace) -> list[dict[str, object]]:
    students, topics_by_id, coaches_by_id, _departments, assignments = _world(factories)
    return coach_list_rows(students, topics_by_id, assignments, coaches_by_id)


def test_coach_rows_ordered_by_coach_naturally_then_student(
    factories: SimpleNamespace,
) -> None:
    rows = _rows(factories)
    assert [list(row) for row in rows] == [list(COACH_LIST_HEADER) for _ in rows]
    assert [(r["coach_id"], r["student_id"]) for r in rows] == [
        ("c2", "s1"),
        ("c2", "s2"),
        ("c2", "s4"),
        ("c10", "s3"),
    ]


def test_coach_rows_people_columns_and_supervising_flags(
    factories: SimpleNamespace,
) -> None:
    students, _topics_by_id, _coaches_by_id, _departments, _assignments = _world(factories)
    rows = _rows(factories)
    by_pair = {(r["coach_id"], r["student_id"]): r for r in rows}
    students_by_id = {s.student_id: s for s in students}

    recorded = by_pair[("c2", "s1")]
    assert recorded["coach_name"] == "Coach c2"
    assert recorded["supervising"] is True
    assert by_pair[("c2", "s2")]["supervising"] is False
    assert ("c1", "s2") not in by_pair

    for (coach_id, sid), row in by_pair.items():
        student = students_by_id[sid]
        assert row["coach_name"] == f"Coach {coach_id}"
        assert row["student_name"] == student.display_name
        assert row["student_email"] == student.email
    assert by_pair[("c2", "s1")]["topic_id"] == "t1"
    assert by_pair[("c2", "s1")]["topic_title"] == "Alpha topic"
    assert all(row["coach_email"] == "" for row in rows)


def test_coach_rows_rank_labels_cover_tier_tied_and_unranked(
    factories: SimpleNamespace,
) -> None:
    students, topics_by_id, coaches_by_id, _departments, assignments = _world(factories)
    by_pair = {(r["coach_id"], r["student_id"]): r for r in _rows(factories)}
    assert by_pair[("c2", "s1")]["rank_label"] == "1st choice"
    assert by_pair[("c2", "s2")]["rank_label"] == "1st choice"
    assert by_pair[("c10", "s3")]["rank_label"] == "3rd choice"
    assert by_pair[("c2", "s4")]["rank_label"] == "unranked"

    dense_rows = coach_list_rows(students, topics_by_id, assignments, coaches_by_id, mode="dense")
    dense_by_pair = {(r["coach_id"], r["student_id"]): r for r in dense_rows}
    assert dense_by_pair[("c10", "s3")]["rank_label"] == "2nd choice"


def test_coach_rows_coach_email_when_entities_carry_one(
    factories: SimpleNamespace,
) -> None:
    students, topics_by_id, _coaches, _departments, assignments = _world(factories)
    supervising = {
        "c2": SimpleNamespace(name="Dr Two", email="two@example.edu"),
        "c10": SimpleNamespace(name="Dr Ten", email=None),
    }
    extra = [_assign("s5", "t2", 1, coach_id="c1")]
    rows = coach_list_rows(students, topics_by_id, [*assignments, *extra], supervising)
    by_pair = {(r["coach_id"], r["student_id"]): r for r in rows}
    assert by_pair[("c2", "s1")]["coach_name"] == "Dr Two"
    assert by_pair[("c2", "s1")]["coach_email"] == "two@example.edu"
    assert by_pair[("c10", "s3")]["coach_email"] == ""
    assert by_pair[("c1", "s5")]["coach_name"] == "c1"


def test_rank_label_matches_tier_ranks(factories: SimpleNamespace) -> None:
    f = factories
    tied = f.make_student("s9", ("t1", "t2", "t3"), pref_tiers=(1, 1, 2))
    strict = f.make_student("s8", ("t1", "t2", "t3"))
    shifted = f.make_student("s7", ("t1", "t2", "t3"), pref_tiers=(1, 3, 3))
    assert rank_label(strict, "t2") == "2nd choice"
    assert rank_label(tied, "t2") == "1st choice"
    assert rank_label(tied, "t3") == "3rd choice"
    assert rank_label(shifted, "t3") == "2nd choice"
    assert rank_label(tied, "t3", mode="dense") == "2nd choice"
    assert rank_label(strict, "t9") == "unranked"


def _letters_for(factories: SimpleNamespace) -> dict[str, str]:
    students, topics_by_id, coaches_by_id, departments, assignments = _world(factories)
    topics = list(topics_by_id.values())
    coaches = list(coaches_by_id.values())
    explanations = explain_allocation(students, topics, coaches, departments, assignments)
    letters = student_letters(students, topics_by_id, assignments, coaches_by_id, explanations)
    ordered = sorted(students, key=lambda s: s.student_id)
    return {s.student_id: letter for s, letter in zip(ordered, letters, strict=True)}


def test_letters_ordered_by_student_id_and_addressed(factories: SimpleNamespace) -> None:
    f = factories
    by_student = _letters_for(factories)
    assert list(by_student) == ["s1", "s2", "s3", "s4", "s5"]
    for sid, letter in by_student.items():
        assert letter.startswith(f"Dear {f.make_student(sid).display_name},")
        assert letter.rstrip().endswith(SWAP_CONTACT_LINE)


def test_assigned_letter_names_topic_coach_rank_and_reason(
    factories: SimpleNamespace,
) -> None:
    by_student = _letters_for(factories)
    letter = by_student["s1"]
    assert 'thesis topic "Alpha topic" (t1)' in letter
    assert "supervised by Coach c2" in letter
    assert "The topic was your 1st choice." in letter
    assert "Got the 1st choice, T1." in letter


def test_letter_rank_sentences_mirror_tiers_and_off_list(
    factories: SimpleNamespace,
) -> None:
    by_student = _letters_for(factories)
    assert "The topic was a topic you ranked 3rd." in by_student["s3"]
    assert "The topic was a topic you had not ranked." in by_student["s4"]
    assert "The topic was your 1st choice." in by_student["s2"]

    students, topics_by_id, coaches_by_id, departments, assignments = _world(factories)
    explanations = explain_allocation(
        students,
        list(topics_by_id.values()),
        list(coaches_by_id.values()),
        departments,
        assignments,
    )
    dense_letters = student_letters(
        students, topics_by_id, assignments, coaches_by_id, explanations, mode="dense"
    )
    ordered = sorted(students, key=lambda s: s.student_id)
    dense_by_student = {
        s.student_id: letter for s, letter in zip(ordered, dense_letters, strict=True)
    }
    assert "The topic was a topic you ranked 2nd." in dense_by_student["s3"]


def test_co_supervised_letter_names_the_one_inferred_coach(factories: SimpleNamespace) -> None:
    by_student = _letters_for(factories)
    assert "supervised by Coach c2." in by_student["s2"]
    assert "Coach c1" not in by_student["s2"]


def test_unassigned_letter_says_not_yet_allocated(factories: SimpleNamespace) -> None:
    by_student = _letters_for(factories)
    letter = by_student["s5"]
    assert "You are not yet allocated a thesis topic." in letter
    assert 'thesis topic "' not in letter
    assert SWAP_CONTACT_LINE in letter
    assert "Not assigned." in letter


def test_letters_text_separator_per_letter(factories: SimpleNamespace) -> None:
    by_student = _letters_for(factories)
    letters = list(by_student.values())
    text = letters_text(letters)
    assert text.count(LETTER_SEPARATOR) == len(letters)
    assert text.startswith(LETTER_SEPARATOR)
    chunks = text.split(f"{LETTER_SEPARATOR}\n")[1:]
    assert [chunk.splitlines()[0] for chunk in chunks] == [
        letter.splitlines()[0] for letter in letters
    ]
