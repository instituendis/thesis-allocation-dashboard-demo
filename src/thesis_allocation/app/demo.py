from __future__ import annotations

import os
from pathlib import Path

__all__ = [
    "BANNER_TEXT",
    "DEMO_DIR",
    "grid_search_note",
    "ENV_DEMO",
    "MARKER_FILE",
    "ROOT_DIR",
    "demo_dir",
    "demo_mode",
]

ROOT_DIR = Path(__file__).resolve().parents[3]

ENV_DEMO = "THESIS_ALLOCATION_DEMO"
MARKER_FILE = "DEMO_MODE"

_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}

DEMO_DIR = Path("samples") / "demo"

BANNER_TEXT = "🎈 Demo mode — the bundled sample data is fictional"


def grid_search_note(cores: int) -> str:
    return (
        f"🎈 Demo mode: this server has {cores} {'core' if cores == 1 else 'cores'} and "
        "little memory, so keep Pareto sweeps small: the Quick ladder with all five "
        "rank axes selected (22 solves, under a minute here) already shows the "
        "trade-off. With the default 305-student set or the 300-student set loaded at "
        "default settings, the page also offers a precomputed 661-setting sweep. A full "
        "installation on a "
        "workstation runs sweeps of thousands of combinations across many cores."
    )


def demo_mode() -> bool:
    raw = os.environ.get(ENV_DEMO, "").strip().lower()
    if raw in _TRUE:
        return True
    if raw in _FALSE:
        return False
    return (ROOT_DIR / MARKER_FILE).is_file()


def demo_dir() -> Path:
    return ROOT_DIR / DEMO_DIR
