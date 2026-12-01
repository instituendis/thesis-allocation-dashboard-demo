from __future__ import annotations

import math
import sys
from collections.abc import Iterable, Sequence

from thesis_allocation.vocabulary import RANK_BUCKETS, natural_sort_key

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
EXIT_INTERRUPTED = 130

_LIST_LIMIT = 10

_SOLVER_OK_STATUSES = ("optimal", "time_limit")


class CliError(ValueError): ...


def _say(text: str = "") -> None:
    print(text, file=sys.stdout)


def _err(text: str) -> None:
    print(text, file=sys.stderr)


def _fmt(value: float | None, digits: int = 2) -> str:
    if value is None or (isinstance(value, float) and not math.isfinite(value)):
        return "n/a"
    return f"{value:.{digits}f}"


def _id_list(ids: Sequence[str], limit: int = _LIST_LIMIT) -> str:
    shown = sorted(ids, key=natural_sort_key)
    listed = ", ".join(shown[:limit])
    if len(shown) > limit:
        listed += f" … (+{len(shown) - limit} more)"
    return listed


def _table(
    headers: Sequence[str], rows: Sequence[Sequence[object]], right: Iterable[int] = ()
) -> str:
    right_set = set(right)
    cells = [[str(cell) for cell in row] for row in rows]
    widths = [len(header) for header in headers]
    for row in cells:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))

    def fmt_row(row: Sequence[str]) -> str:
        parts = [
            cell.rjust(widths[i]) if i in right_set else cell.ljust(widths[i])
            for i, cell in enumerate(row)
        ]
        return "  ".join(parts).rstrip()

    lines = [fmt_row(headers), "  ".join("-" * width for width in widths)]
    lines.extend(fmt_row(row) for row in cells)
    return "\n".join(lines)


def _rank_line(rank_distribution: dict[str, int]) -> str:
    return "  ".join(f"{key}:{rank_distribution.get(key, 0)}" for key in RANK_BUCKETS)
