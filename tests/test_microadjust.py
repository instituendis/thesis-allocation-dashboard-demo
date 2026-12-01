from __future__ import annotations

from types import SimpleNamespace

from thesis_allocation.app.microadjust import preview_move, preview_swap
from thesis_allocation.engine.config import CostConfig
from thesis_allocation.engine.entities import (
    UNCONSTRAINED_CAPACITY,
    Assignment,
)


def test_move_to_topic_at_capacity_overflows(factories: SimpleNamespace) -> None:
    f = factories
    t2 = f.make_topic("t2", "c1", capacity=2)
    topics = {"t1": f.make_topic("t1"), "t2": t2}
    student = f.make_student("s1", ("t1", "t2"))
    assignments = [
        Assignment("s2", "t2", 1, 0),
        Assignment("s3", "t2", 2, 1),
    ]
    preview = preview_move(assignments, student, t2, topics, {"c1": 5}, CostConfig())
    assert preview.fill_before == 2
    assert preview.fill_after == 3 == t2.capacity + 1
    assert preview.topic_overflow is True
    assert preview.moving_away is False
    assert preview.new_rank == 2
    assert preview.new_cost == 1
    assert preview.chosen_coach == "c1"
    assert preview.all_coaches_full is False


def test_cosupervised_topic_picks_the_free_member(factories: SimpleNamespace) -> None:
    f = factories
    t2 = f.make_topic("t2", ("c1", "c2"), capacity=5)
    topics = {"t1": f.make_topic("t1", "c1"), "t2": t2}
    student = f.make_student("s1", ("t1", "t2"))
    assignments = [Assignment("s2", "t1", 1, 0, coach_id="c1")]
    preview = preview_move(assignments, student, t2, topics, {"c1": 1, "c2": 3}, CostConfig())
    assert preview.coach_after == {"c1": 2, "c2": 1}
    assert preview.full_members == ["c1"]
    assert preview.chosen_coach == "c2"
    assert preview.all_coaches_full is False


def test_every_member_full_falls_back_to_the_first(factories: SimpleNamespace) -> None:
    f = factories
    t2 = f.make_topic("t2", ("c1", "c2"), capacity=5)
    topics = {
        "t1": f.make_topic("t1", "c1"),
        "t2": t2,
        "t3": f.make_topic("t3", "c2"),
    }
    student = f.make_student("s1", ("t2",))
    assignments = [
        Assignment("s2", "t1", 1, 0, coach_id="c1"),
        Assignment("s3", "t3", 1, 0, coach_id="c2"),
    ]
    preview = preview_move(assignments, student, t2, topics, {"c1": 1, "c2": 1}, CostConfig())
    assert preview.coach_after == {"c1": 2, "c2": 2}
    assert preview.full_members == ["c1", "c2"]
    assert preview.all_coaches_full is True
    assert preview.chosen_coach == "c1"


def test_unconstrained_never_fills(factories: SimpleNamespace) -> None:
    f = factories
    t2 = f.make_topic("t2", "c1", capacity=UNCONSTRAINED_CAPACITY)
    topics = {"t2": t2}
    student = f.make_student("s1", ("t2",))
    assignments = [Assignment("s2", "t2", 1, 0), Assignment("s3", "t2", 1, 0)]
    preview = preview_move(
        assignments,
        student,
        t2,
        topics,
        {"c1": UNCONSTRAINED_CAPACITY},
        CostConfig(),
    )
    assert preview.fill_after == 3
    assert preview.topic_overflow is False
    assert preview.full_members == []
    assert preview.all_coaches_full is False
    assert preview.chosen_coach == "c1"

    unbounded_map = preview_move(assignments, student, t2, topics, {}, CostConfig())
    assert unbounded_map.full_members == []
    assert unbounded_map.chosen_coach == "c1"


def test_banned_topic_flags_the_preview(factories: SimpleNamespace) -> None:
    f = factories
    t2 = f.make_topic("t2", "c1")
    topics = {"t1": f.make_topic("t1", "c1"), "t2": t2}
    student = f.make_student("s1", ("t1",), banned_topics=("t2",))
    preview = preview_move([], student, t2, topics, {"c1": 3}, CostConfig())
    assert preview.banned is True
    assert preview.topic_overflow is False
    assert preview.new_cost == CostConfig().unranked_cost

    other = preview_move([], student, topics["t1"], topics, {"c1": 3}, CostConfig())
    assert other.banned is False


def test_moving_within_the_same_topic_changes_nothing(factories: SimpleNamespace) -> None:
    f = factories
    t2 = f.make_topic("t2", ("c1", "c2"), capacity=2)
    topics = {"t2": t2}
    student = f.make_student("s1", ("t2",))
    assignments = [
        Assignment("s1", "t2", 1, 0),
        Assignment("s2", "t2", 1, 0, coach_id="c1"),
    ]
    preview = preview_move(assignments, student, t2, topics, {"c1": 2, "c2": 3}, CostConfig())
    assert preview.moving_away is True
    assert preview.fill_before == preview.fill_after == 2
    assert preview.topic_overflow is False
    assert preview.coach_after == {"c1": 2, "c2": 0}


def test_unassigned_student_frees_no_coach_seat(factories: SimpleNamespace) -> None:
    f = factories
    t2 = f.make_topic("t2", ("c1", "c3"), capacity=3)
    topics = {"t1": f.make_topic("t1", "c1"), "t2": t2}
    student = f.make_student("s1", ("t1", "t2"))
    assignments = [Assignment("s2", "t1", 1, 0, coach_id="c1")]
    preview = preview_move(assignments, student, t2, topics, {"c1": 2, "c3": 3}, CostConfig())
    assert preview.moving_away is False
    assert preview.coach_after == {"c1": 2, "c3": 1}

    assigned = [
        Assignment("s1", "t1", 1, 0, coach_id="c1"),
        Assignment("s2", "t1", 1, 0, coach_id="c1"),
    ]
    moved = preview_move(assigned, student, t2, topics, {"c1": 2, "c3": 3}, CostConfig())
    assert moved.coach_after == {"c1": 2, "c3": 1}


def test_swap_between_capacity_one_topics_trades_occupants(factories: SimpleNamespace) -> None:
    f = factories
    topics = {
        "t1": f.make_topic("t1", "c1", capacity=1),
        "t2": f.make_topic("t2", "c1", capacity=1),
    }
    s1 = f.make_student("s1", ("t1", "t2"))
    s2 = f.make_student("s2", ("t2", "t1"))
    assignments = [Assignment("s1", "t1", 1, 0), Assignment("s2", "t2", 1, 0)]
    swap = preview_swap(assignments, s1, s2, topics, {"c1": 5}, CostConfig())
    assert swap is not None
    assert (swap.student_a_id, swap.student_b_id) == ("s1", "s2")
    assert (swap.topic_a_id, swap.topic_b_id) == ("t2", "t1")
    assert (swap.a_rank, swap.b_rank) == (2, 2)
    assert (swap.a_cost, swap.b_cost) == (1, 1)
    assert (swap.fill_a_before, swap.fill_a_after) == (1, 1)
    assert (swap.fill_b_before, swap.fill_b_after) == (1, 1)
    assert swap.a_topic_overflow is False
    assert swap.b_topic_overflow is False
    assert swap.a_banned is False and swap.b_banned is False
    assert swap.coach_after == {"c1": 2}
    assert swap.full_members == []
    assert (swap.chosen_coach_a, swap.chosen_coach_b) == ("c1", "c1")
    assert swap.a_all_coaches_full is False
    assert swap.b_all_coaches_full is False


def test_swap_preview_prices_before_rank_and_cost(factories: SimpleNamespace) -> None:
    f = factories
    topics = {
        "t1": f.make_topic("t1", "c1", capacity=2),
        "t2": f.make_topic("t2", "c1", capacity=2),
    }
    s1 = f.make_student("s1", ("t1", "t2"))
    s2 = f.make_student("s2", ("t3", "t1"))
    assignments = [Assignment("s1", "t1", 1, 0), Assignment("s2", "t2", 1, 0)]
    swap = preview_swap(assignments, s1, s2, topics, {"c1": 5}, CostConfig())
    assert swap is not None
    assert (swap.a_rank_before, swap.a_cost_before) == (1, 0)
    assert swap.b_rank_before is None
    assert swap.b_cost_before == CostConfig().unranked_cost
    assert (swap.a_rank, swap.a_cost) == (2, 1)
    assert (swap.b_rank, swap.b_cost) == (2, 1)


def test_swap_flags_overflow_only_when_the_target_is_already_over(
    factories: SimpleNamespace,
) -> None:
    f = factories
    topics = {
        "t1": f.make_topic("t1", "c1", capacity=2),
        "t2": f.make_topic("t2", "c1", capacity=1),
    }
    s1 = f.make_student("s1", ("t1", "t2"))
    s2 = f.make_student("s2", ("t2", "t1"))
    assignments = [
        Assignment("s1", "t1", 1, 0),
        Assignment("s2", "t2", 1, 0),
        Assignment("s3", "t2", 2, 1),
    ]
    swap = preview_swap(assignments, s1, s2, topics, {"c1": 5}, CostConfig())
    assert swap is not None
    assert swap.fill_a_before == swap.fill_a_after == 2
    assert swap.a_topic_overflow is True
    assert swap.fill_b_before == swap.fill_b_after == 1
    assert swap.b_topic_overflow is False


def test_swap_flags_a_banned_target(factories: SimpleNamespace) -> None:
    f = factories
    topics = {"t1": f.make_topic("t1", "c1"), "t2": f.make_topic("t2", "c1")}
    s1 = f.make_student("s1", ("t1",), banned_topics=("t2",))
    s2 = f.make_student("s2", ("t2", "t1"))
    assignments = [Assignment("s1", "t1", 1, 0), Assignment("s2", "t2", 1, 0)]
    swap = preview_swap(assignments, s1, s2, topics, {"c1": 5}, CostConfig())
    assert swap is not None
    assert swap.a_banned is True
    assert swap.b_banned is False
    assert swap.a_rank is None
    assert swap.a_cost == CostConfig().unranked_cost
    assert (swap.b_rank, swap.b_cost) == (2, 1)


def test_swap_coach_loads_count_both_moves(factories: SimpleNamespace) -> None:
    f = factories
    t1 = f.make_topic("t1", "c1", capacity=2)
    t2 = f.make_topic("t2", ("c1", "c2"), capacity=2)
    topics = {"t1": t1, "t2": t2}
    s1 = f.make_student("s1", ("t1", "t2"))
    s2 = f.make_student("s2", ("t2", "t1"))
    assignments = [
        Assignment("s1", "t1", 1, 0, coach_id="c1"),
        Assignment("s2", "t2", 1, 0, coach_id="c2"),
    ]
    swap = preview_swap(assignments, s1, s2, topics, {"c1": 1, "c2": 1}, CostConfig())
    assert swap is not None
    assert swap.coach_after == {"c1": 1, "c2": 1}
    assert swap.full_members == []
    assert swap.chosen_coach_a == "c2"
    assert swap.chosen_coach_b == "c1"
    assert swap.auto_coach_a == "c2" and swap.auto_coach_b == "c1"
    assert swap.a_all_coaches_full is False
    assert swap.b_all_coaches_full is False

    naive = preview_move(assignments, s1, t2, topics, {"c1": 1, "c2": 1}, CostConfig())
    assert naive.chosen_coach == "c1"


def test_swap_refuses_an_unassigned_participant(factories: SimpleNamespace) -> None:
    f = factories
    topics = {"t1": f.make_topic("t1", "c1"), "t2": f.make_topic("t2", "c1")}
    s1 = f.make_student("s1", ("t1", "t2"))
    s2 = f.make_student("s2", ("t2", "t1"))
    assignments = [Assignment("s1", "t1", 1, 0)]
    assert preview_swap(assignments, s1, s2, topics, {"c1": 3}, CostConfig()) is None
    assert preview_swap(assignments, s2, s1, topics, {"c1": 3}, CostConfig()) is None
    assert preview_swap([], s1, s2, topics, {"c1": 3}, CostConfig()) is None


def test_swap_refuses_the_same_student_twice(factories: SimpleNamespace) -> None:
    f = factories
    topics = {"t1": f.make_topic("t1", "c1")}
    s1 = f.make_student("s1", ("t1",))
    assignments = [Assignment("s1", "t1", 1, 0)]
    assert preview_swap(assignments, s1, s1, topics, {"c1": 3}, CostConfig()) is None


def test_move_blank_current_coach_frees_only_the_resolved_coach(
    factories: SimpleNamespace,
) -> None:
    f = factories
    t1 = f.make_topic("t1", ("c1", "c2"), capacity=5)
    t3 = f.make_topic("t3", ("c1", "c3"), capacity=5)
    topics = {"t1": t1, "t3": t3}
    student = f.make_student("s1", ("t1", "t3"))
    assignments = [
        Assignment("s1", "t1", 1, 0),
        Assignment("s9", "t1", 1, 0, coach_id="c1"),
    ]
    caps = {"c1": 1, "c2": 1, "c3": 1}
    preview = preview_move(assignments, student, t3, topics, caps, CostConfig())
    assert preview.coach_after == {"c1": 2, "c3": 1}
    assert preview.full_members == ["c1"]
    assert preview.chosen_coach == "c3"
    assert preview.auto_coach == "c3"


def test_move_coach_override_is_recorded_when_valid(factories: SimpleNamespace) -> None:
    f = factories
    t2 = f.make_topic("t2", ("c1", "c2"), capacity=5)
    topics = {"t2": t2}
    student = f.make_student("s1", ("t2",))
    caps = {"c1": 3, "c2": 3}
    auto = preview_move([], student, t2, topics, caps, CostConfig())
    assert (auto.chosen_coach, auto.auto_coach) == ("c1", "c1")
    picked = preview_move([], student, t2, topics, caps, CostConfig(), coach_id="c2")
    assert (picked.chosen_coach, picked.auto_coach) == ("c2", "c1")
    ignored = preview_move([], student, t2, topics, caps, CostConfig(), coach_id="c9")
    assert ignored.chosen_coach == "c1"


def test_swap_coach_overrides_are_recorded_and_counted(factories: SimpleNamespace) -> None:
    f = factories
    topics = {
        "t1": f.make_topic("t1", "c1", capacity=2),
        "t2": f.make_topic("t2", ("c1", "c2"), capacity=2),
    }
    s1 = f.make_student("s1", ("t1", "t2"))
    s2 = f.make_student("s2", ("t2", "t1"))
    assignments = [
        Assignment("s1", "t1", 1, 0, coach_id="c1"),
        Assignment("s2", "t2", 1, 0, coach_id="c2"),
    ]
    caps = {"c1": 5, "c2": 5}
    auto = preview_swap(assignments, s1, s2, topics, caps, CostConfig())
    assert auto is not None
    assert (auto.chosen_coach_a, auto.auto_coach_a) == ("c1", "c1")
    assert auto.coach_after == {"c1": 2, "c2": 0}
    picked = preview_swap(assignments, s1, s2, topics, caps, CostConfig(), coach_id_a="c2")
    assert picked is not None
    assert (picked.chosen_coach_a, picked.auto_coach_a) == ("c2", "c1")
    assert picked.coach_after == {"c1": 1, "c2": 1}
    bad = preview_swap(
        assignments, s1, s2, topics, caps, CostConfig(), coach_id_a="c9", coach_id_b="c2"
    )
    assert bad is not None
    assert bad.chosen_coach_a == "c1"
    assert bad.chosen_coach_b == "c1"


def test_swap_all_coaches_full_when_no_member_has_room(factories: SimpleNamespace) -> None:
    f = factories
    topics = {
        "t1": f.make_topic("t1", "c3", capacity=2),
        "t2": f.make_topic("t2", ("c1", "c2"), capacity=3),
    }
    s1 = f.make_student("s1", ("t1", "t2"))
    s2 = f.make_student("s2", ("t2", "t1"))
    assignments = [
        Assignment("s1", "t1", 1, 0),
        Assignment("s2", "t2", 1, 0, coach_id="c2"),
        Assignment("s8", "t2", 1, 0, coach_id="c1"),
        Assignment("s9", "t2", 1, 0, coach_id="c2"),
    ]
    swap = preview_swap(assignments, s1, s2, topics, {"c1": 1, "c2": 1, "c3": 5}, CostConfig())
    assert swap is not None
    assert swap.chosen_coach_a == "c1"
    assert swap.a_all_coaches_full is True
