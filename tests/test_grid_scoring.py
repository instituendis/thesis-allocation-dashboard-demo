from __future__ import annotations

import itertools
from types import SimpleNamespace

import pytest

from thesis_allocation.engine.entities import UNCONSTRAINED_CAPACITY, Assignment
from thesis_allocation.engine.grid_scoring import (
    ATKINSON_EPSILON,
    OFF_LIST_SATISFACTION,
    UNPLACED_SATISFACTION,
    atkinson_ede,
    balanced_index,
    pareto_outcomes,
    rank_satisfaction,
    student_satisfactions,
    topic_balance_score,
)

_INCOMES = [10.0, 20.0, 30.0, 40.0, 50.0]


def test_rank_scale_steps_down_by_a_fifth_and_floors_at_a_fifth() -> None:
    assert [rank_satisfaction(r) for r in (1, 2, 3, 4, 5)] == pytest.approx(
        [1.0, 0.8, 0.6, 0.4, 0.2]
    )
    assert rank_satisfaction(6) == pytest.approx(0.2)
    assert rank_satisfaction(12) == pytest.approx(0.2)
    assert rank_satisfaction(None) == OFF_LIST_SATISFACTION == 0.1


def test_unplaced_students_count_at_the_floor() -> None:
    values = student_satisfactions([1, None], n_students=4)
    assert values == pytest.approx([1.0, 0.1, 0.05, 0.05])
    assert UNPLACED_SATISFACTION == 0.05
    assert min(values) > 0


def test_atkinson_ede_matches_published_worked_values() -> None:
    assert atkinson_ede(_INCOMES, 0.5) == pytest.approx(28.1054, abs=5e-5)
    assert atkinson_ede(_INCOMES, 1) == pytest.approx(26.05171, abs=5e-6)
    assert 1 - atkinson_ede(_INCOMES, 0.5) / 30 == pytest.approx(0.06315, abs=5e-6)
    assert 1 - atkinson_ede(_INCOMES, 1) / 30 == pytest.approx(0.13161, abs=5e-6)


def test_atkinson_ede_closed_forms() -> None:
    assert atkinson_ede(_INCOMES, 0) == pytest.approx(30.0)
    assert atkinson_ede(_INCOMES, 2) == pytest.approx(5 / sum(1 / v for v in _INCOMES))


def test_atkinson_ede_rejects_non_positive_values_and_negative_epsilon() -> None:
    with pytest.raises(ValueError):
        atkinson_ede([1.0, 0.0])
    with pytest.raises(ValueError):
        atkinson_ede([1.0], -1)
    assert atkinson_ede([]) == 1.0


def test_fairness_never_exceeds_the_mean_and_equals_it_when_all_alike() -> None:
    scale = (1.0, 0.8, 0.6, 0.4, 0.2, 0.1, 0.05)
    for values in itertools.combinations_with_replacement(scale, 3):
        mean = sum(values) / len(values)
        assert atkinson_ede(values, ATKINSON_EPSILON) <= mean + 1e-12
    for value in scale:
        assert atkinson_ede([value] * 4, ATKINSON_EPSILON) == pytest.approx(value)


def test_making_one_student_better_off_never_lowers_fairness() -> None:
    ladder: list[int | None] = [None, 5, 4, 3, 2, 1]
    base: list[int | None] = [5, None, 3, 1]
    before = atkinson_ede(student_satisfactions(base, 5))
    for i, rank in enumerate(base):
        for better in ladder[ladder.index(rank) + 1 :]:
            improved = [*base[:i], better, *base[i + 1 :]]
            assert atkinson_ede(student_satisfactions(improved, 5)) >= before
    assert atkinson_ede(student_satisfactions([*base, None], 5)) > before


def test_levelling_down_does_not_win() -> None:
    mostly_first = student_satisfactions([1, 1, 1, 4], 4)
    all_off_list = student_satisfactions([None] * 4, 4)
    assert atkinson_ede(mostly_first) > atkinson_ede(all_off_list)


def test_topic_balance_is_one_when_every_topic_fills_the_same_share(
    factories: SimpleNamespace,
) -> None:
    topics = [
        factories.make_topic("t1", capacity=4),
        factories.make_topic("t2", capacity=8),
        factories.make_topic("t3", capacity=UNCONSTRAINED_CAPACITY),
    ]

    def placed(*topic_ids: str) -> list[Assignment]:
        return [
            Assignment(student_id=f"s{i}", topic_id=tid, preference_rank=1, effective_cost=0)
            for i, tid in enumerate(topic_ids)
        ]

    assert topic_balance_score(placed("t1", "t1", *["t2"] * 4, "t3"), topics) == pytest.approx(1.0)
    assert topic_balance_score(placed(*["t1"] * 4), topics) == pytest.approx(0.5)


def test_topic_balance_without_bounded_topics_is_one(factories: SimpleNamespace) -> None:
    topics = [factories.make_topic("t1", capacity=UNCONSTRAINED_CAPACITY)]
    assert topic_balance_score([], topics) == 1.0


def test_front_on_a_hand_built_set() -> None:
    points = [
        (150.0, 0.50),
        (150.0, 0.48),
        (140.0, 0.50),
        (130.0, 0.56),
        None,
        (150.0, 0.50),
        (120.0, 0.55),
        (161.0, 0.47),
    ]
    assert pareto_outcomes(points) == [[7], [0, 5], [3]]


def test_pareto_outcomes_empty_without_points() -> None:
    assert pareto_outcomes([None, None]) == []


def test_balanced_maximises_the_worse_normalised_score() -> None:
    points = [(161.0, 0.47), (150.0, 0.52), (140.0, 0.54), (127.0, 0.564)]
    groups = pareto_outcomes(points)
    assert balanced_index(groups, points) == 1


def test_balanced_on_a_single_outcome_front() -> None:
    points = [(70.0, 0.7), (70.0, 0.7)]
    assert balanced_index(pareto_outcomes(points), points) == 0
    assert balanced_index([], points) is None
