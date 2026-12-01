from __future__ import annotations

from dataclasses import dataclass

UNCONSTRAINED_CAPACITY = 10**9


def is_unconstrained(capacity: int | None) -> bool:
    return capacity is None or capacity >= UNCONSTRAINED_CAPACITY


NO_MINIMUM = 0


@dataclass(frozen=True)
class Student:
    student_id: str
    response_id: str
    first_name: str
    last_name: str
    email: str
    student_number: str
    thesis_year: str
    wants_thesis_this_year: bool
    preferences: tuple[str, ...]
    comment: str
    forced_topic: str | None
    banned_topics: tuple[str, ...]
    cost_overrides: dict[str, int]
    pref_tiers: tuple[int, ...] = ()
    max_rank: int | None = None

    @property
    def display_name(self) -> str:
        identifier = self.student_number or self.student_id
        return f"{self.last_name}, {self.first_name} ({identifier})"


@dataclass(frozen=True)
class Topic:
    topic_id: str
    survey_code: str
    title: str
    coach_ids: tuple[str, ...]
    department_id: str
    profile: str
    capacity: int
    short_id: str = ""
    min_capacity: int = 0
    target: int | None = None


@dataclass(frozen=True)
class Coach:
    coach_id: str
    name: str
    capacity: int
    short_id: str = ""
    min_capacity: int = 0
    target: int | None = None


@dataclass(frozen=True)
class Department:
    department_id: str
    desired_min: int
    desired_max: int | None
    target: int | None = None


@dataclass
class Assignment:
    student_id: str
    topic_id: str
    preference_rank: int | None
    effective_cost: int
    forced: bool = False
    via_topic_overflow: bool = False
    via_coach_overflow: bool = False
    coach_id: str | None = None
