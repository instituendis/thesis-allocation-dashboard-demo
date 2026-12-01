from __future__ import annotations

from dataclasses import replace

from thesis_allocation.engine.config import CostConfig
from thesis_allocation.engine.costs import compute_costs
from thesis_allocation.engine.entities import Student, Topic
from thesis_allocation.engine.prefs import (
    RANK_BUCKETS,
    preference_ranks,
    rank_bucket,
    rank_of,
    tier_size,
)


def _student(tiers: tuple[int, ...] = ()) -> Student:
    return Student(
        student_id="s1",
        response_id="r1",
        first_name="A",
        last_name="B",
        email="",
        student_number="1",
        thesis_year="",
        wants_thesis_this_year=True,
        preferences=("a", "b", "c", "d", "e"),
        comment="",
        forced_topic=None,
        banned_topics=(),
        cost_overrides={},
        pref_tiers=tiers,
    )


def _topics() -> dict[str, Topic]:
    return {
        t: Topic(
            topic_id=t,
            survey_code=t.upper(),
            title=t,
            department_id="d",
            coach_ids=("c",),
            profile="",
            capacity=5,
        )
        for t in "abcdef"
    }


def test_strict_order_is_positional() -> None:
    assert preference_ranks(_student()) == (1, 2, 3, 4, 5)


def test_tied_pair_uses_competition_ranks() -> None:
    s = _student((1, 1, 2, 3, 4))
    assert preference_ranks(s) == (1, 1, 3, 4, 5)
    assert rank_of(s, "b") == 1 and rank_of(s, "c") == 3 and rank_of(s, "zz") is None


def test_tier_size_counts_tier_sharers() -> None:
    s = _student((1, 1, 2, 3, 4))
    assert tier_size(s, "a") == 2
    assert tier_size(s, "b") == 2
    assert tier_size(s, "c") == 1
    assert tier_size(s, "zz") == 1


def test_tier_size_strict_and_mismatched_tiers_are_one() -> None:
    assert tier_size(_student(), "a") == 1
    short = replace(_student((1, 1, 2, 3, 4)), preferences=("a", "b"))
    assert tier_size(short, "a") == 1


def test_rank_bucket_buckets_ranks_and_fallbacks() -> None:
    assert [rank_bucket(r) for r in (None, 0, 3, 6, 7)] == [
        "unranked",
        "unranked",
        "3",
        "unranked",
        "unranked",
    ]
    assert rank_bucket(1) == "1" and rank_bucket(5) == "5"
    assert RANK_BUCKETS == ("1", "2", "3", "4", "5", "unranked")


def test_tie_cost_policies() -> None:
    s = _student((1, 1, 2, 3, 4))
    topics = _topics()
    best = compute_costs(s, topics, CostConfig(tie_cost="best"))
    assert (best["a"], best["b"], best["c"]) == (0, 0, 100)
    worst = compute_costs(s, topics, CostConfig(tie_cost="worst"))
    assert (worst["a"], worst["b"], worst["c"]) == (1, 1, 100)
    avg = compute_costs(s, topics, CostConfig(tie_cost="average"))
    assert avg["a"] == avg["b"] == 0


def test_tie_free_costs_unchanged() -> None:
    costs = compute_costs(_student(), _topics(), CostConfig())
    assert [costs[t] for t in "abcde"] == [0, 1, 100, 1500, 2500] and costs["f"] == 5000
    assert replace(_student(), pref_tiers=(1, 2, 3, 4, 5)).pref_tiers == (1, 2, 3, 4, 5)


def test_tier_override_ties_ranked_topics() -> None:
    from thesis_allocation.io.ids import IdMatcher
    from thesis_allocation.io.overrides import OverridesData, apply_overrides

    ov = OverridesData(
        rows=[("s1", "tier", "a", "1"), ("s1", "tier", "b", "1"), ("s1", "tier", "f", "1")]
    )
    students, report = apply_overrides(
        [_student()], ov, IdMatcher(["s1"]), IdMatcher(list("abcdef"))
    )
    assert students[0].pref_tiers == (1, 1, 3, 4, 5)
    assert len(report.errors) == 1 and "not among" in report.errors[0]
