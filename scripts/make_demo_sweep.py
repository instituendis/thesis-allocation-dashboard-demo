#!/usr/bin/env python3
"""Precompute the example Grid Search sweep bundled with the demo samples.

Loads a demo sample set exactly as the Home page does (the survey and the
topics master through the upload ingestion, default configuration), sweeps
all five rank axes on the Coarse ladder with the app's own
``run_grid_search`` and writes the report in the snapshot's grid-report wire
format, wrapped with the inputs fingerprint
(``thesis_allocation.app.grid_examples``), to
``samples/demo/grid-example-<set>.json``. The Grid Search page offers it
when the loaded inputs and settings match.

Usage::

    nice -n 19 uv run python scripts/make_demo_sweep.py --cores 16 [--set "Synthetic 300"]

The inputs are deterministic; solve times in the file are not.
``tests/test_demo.py`` checks that the fingerprint still matches the
committed sample set, so regenerating the samples flags a stale sweep.
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

from thesis_allocation.app.grid_examples import example_bytes, inputs_fingerprint
from thesis_allocation.app.session_inputs import ingest_survey, ingest_topics
from thesis_allocation.app.session_samples import SAMPLE_SETS
from thesis_allocation.app.session_state import DashboardState
from thesis_allocation.engine.grid_search import GRANULARITY_PRESETS, run_grid_search

ROOT = Path(__file__).resolve().parents[1]
DEMO_DIR = ROOT / "samples" / "demo"
TIME_LIMIT_SEC = 30


def load_set(label: str, folder: Path = DEMO_DIR) -> DashboardState:
    survey_name, topics_name = SAMPLE_SETS[label]
    state = DashboardState()
    ingest_survey(state, survey_name, (folder / survey_name).read_bytes())
    ingest_topics(state, topics_name, (folder / topics_name).read_bytes())
    return state


def output_path(label: str, folder: Path = DEMO_DIR) -> Path:
    survey_stem = Path(SAMPLE_SETS[label][0]).stem.removeprefix("survey-")
    return folder / f"grid-example-{survey_stem}.json"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--cores", type=int, required=True, help="parallel solves")
    parser.add_argument("--set", default="Synthetic 300", choices=sorted(SAMPLE_SETS))
    parser.add_argument("--out", type=Path, default=None, help="output file")
    args = parser.parse_args()

    state = load_set(args.set)
    assert state.students is not None and state.topics_data is not None
    td = state.topics_data
    levels = dict(GRANULARITY_PRESETS[1])
    levels["unranked"] = (int(state.config.costs.unranked_cost),)
    started = time.perf_counter()
    report = run_grid_search(
        state.students,
        td.topics,
        td.coaches,
        td.departments,
        state.config,
        levels=levels,
        time_limit_sec=TIME_LIMIT_SEC,
        max_workers=args.cores,
    )
    wall = time.perf_counter() - started
    out = args.out or output_path(args.set)
    out.write_bytes(example_bytes(report, inputs_fingerprint(state), args.set, args.cores))
    outcomes = report.frontier_outcomes()
    firsts = [report.results[group[0]].first_choices for group in outcomes]
    fair = [report.results[group[0]].fairness_score for group in outcomes]
    statuses = sorted({result.status for result in report.results})
    print(
        f"{out.name}: {len(report.results)} settings in {wall:.0f}s on {args.cores} cores; "
        f"statuses {statuses}; {len(outcomes)} frontier outcomes, first choices "
        f"{min(firsts)}-{max(firsts)}, fairness {min(fair):.3f}-{max(fair):.3f}"
    )


if __name__ == "__main__":
    main()
