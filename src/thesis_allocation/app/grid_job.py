import threading
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - typing only
    from thesis_allocation.engine.grid_search import GridSearchReport


class GridJob:
    def __init__(self, kind: str, total: int, time_limit: int) -> None:
        self.kind = kind
        self.total = total
        self.time_limit = time_limit
        self.done = 0
        self.last_text = ""
        self.stop = threading.Event()
        self.finished = False
        self.report: GridSearchReport | None = None
        self.bench_sec: float | None = None
        self.error: str | None = None
