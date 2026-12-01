from __future__ import annotations

import re

_DIGIT_RUN = re.compile(r"(\d+)")


def natural_sort_key(s: str) -> list[tuple[int, str | int]]:
    parts = _DIGIT_RUN.split(s)
    return [(0, int(part)) if part.isdigit() else (1, part.lower()) for part in parts if part != ""]


RANKED: tuple[int, ...] = (1, 2, 3, 4, 5)

RANK_ORDER: tuple[int | None, ...] = (*RANKED, None)

UNRANKED_BUCKET = "unranked"

RANK_BUCKETS: tuple[str, ...] = (*(str(r) for r in RANKED), UNRANKED_BUCKET)

RankCounts = dict[str, int]


def rank_bucket(rank: int | None) -> str:
    return str(rank) if rank is not None and RANKED[0] <= rank <= RANKED[-1] else UNRANKED_BUCKET


def bucket_rank(bucket: str) -> int | None:
    return None if bucket == UNRANKED_BUCKET else int(bucket)


def _ordinal(n: int) -> str:
    if 10 <= n % 100 <= 20:
        return f"{n}th"
    return f"{n}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th') }"


RANK_LABELS: dict[int | None, str] = {r: f"{_ordinal(r)} choice" for r in RANKED} | {
    None: "Unranked"
}

RANK_BUCKET_LABELS: dict[str, str] = {b: RANK_LABELS[bucket_rank(b)] for b in RANK_BUCKETS}
