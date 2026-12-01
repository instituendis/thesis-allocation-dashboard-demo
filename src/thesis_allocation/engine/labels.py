from __future__ import annotations

from thesis_allocation.engine.entities import Student, Topic, is_unconstrained
from thesis_allocation.engine.prefs import ranked_topics
from thesis_allocation.vocabulary import RANK_BUCKET_LABELS, RANK_LABELS

__all__ = [
    "MAX_TITLE",
    "RANK_BUCKET_LABELS",
    "RANK_LABELS",
    "capacity_display",
    "preference_string",
    "rank_label",
    "shorten",
    "topic_code",
    "topic_label",
]

MAX_TITLE = 40


def shorten(text: str, limit: int = MAX_TITLE) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def topic_code(topic: Topic) -> str:
    return topic.survey_code or topic.topic_id


def topic_label(topic: Topic, max_title: int | None = MAX_TITLE) -> str:
    title = topic.title if max_title is None else shorten(topic.title, max_title)
    return f"{topic_code(topic)} · {title}"


def rank_label(rank: int | None) -> str:
    if rank in RANK_LABELS:
        return RANK_LABELS[rank]
    return f"{rank}th choice"


def capacity_display(capacity: int | None) -> str:
    if capacity is None:
        return "—"
    if is_unconstrained(capacity):
        return "∞"
    return str(capacity)


def preference_string(student: Student) -> str:
    groups: dict[int, list[str]] = {}
    for rank, topic_id in ranked_topics(student):
        groups.setdefault(rank, []).append(topic_id)
    return ">".join("=".join(ids) for ids in groups.values())
