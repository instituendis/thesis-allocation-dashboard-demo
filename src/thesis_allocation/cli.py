from __future__ import annotations

import argparse
import os
import sys
import traceback
from collections.abc import Sequence
from typing import Any

from thesis_allocation import __version__ as _VERSION
from thesis_allocation.cli_commands.allocate import (
    _json_payload,
    _print_allocation_summary,
    cmd_allocate,
)
from thesis_allocation.cli_commands.common import (
    EXIT_FAILED,
    EXIT_INTERRUPTED,
    EXIT_OK,
    EXIT_USAGE,
    CliError,
    _err,
)
from thesis_allocation.cli_commands.evaluate import (
    _evaluate_json_payload,
    _verdicts,
    cmd_evaluate,
)
from thesis_allocation.cli_commands.grid import _GRID_CSV_FIELDS, cmd_grid_search
from thesis_allocation.cli_commands.inputs import _Inputs, _load_inputs
from thesis_allocation.cli_commands.survey_export import cmd_survey_export
from thesis_allocation.cli_commands.validate import cmd_validate

__all__ = [
    "EXIT_FAILED",
    "EXIT_INTERRUPTED",
    "EXIT_OK",
    "EXIT_USAGE",
    "_GRID_CSV_FIELDS",
    "_Inputs",
    "CliError",
    "_evaluate_json_payload",
    "_json_payload",
    "_load_inputs",
    "_print_allocation_summary",
    "_verdicts",
    "build_parser",
    "cmd_allocate",
    "cmd_evaluate",
    "cmd_grid_search",
    "cmd_survey_export",
    "cmd_validate",
    "main",
    "run",
]


def _devnull_stdout() -> None:
    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
        try:
            os.dup2(devnull, sys.stdout.fileno())
        finally:
            os.close(devnull)
    except (AttributeError, OSError, ValueError):
        pass


def _exit_code(code: Any) -> int:
    if code is None:
        return EXIT_OK
    if isinstance(code, int):
        return code
    return EXIT_USAGE


_EPILOG = """\
exit codes:
  0  success
  1  failure: infeasible allocation, constraint violations (evaluate), or an
     unexpected error
  2  usage or input error: missing/unreadable files, unparseable data,
     validation errors

examples:
  thesis-allocation allocate --survey survey.csv --topics topics.csv --out run.ods
  thesis-allocation allocate --survey survey.csv --capacities capacities.csv --out run.ods
  thesis-allocation allocate --survey survey.csv --topics topics.csv --json
  thesis-allocation allocate --survey survey.csv --topics topics.csv --out run.ods \\
      --explanations why.csv
  thesis-allocation validate --survey survey.csv --topics topics.csv --overrides extra.csv
  thesis-allocation evaluate --survey survey.csv --topics topics.csv --allocation run.ods
  thesis-allocation survey-export --survey survey.csv --topics topics.csv --out editable.csv
  thesis-allocation grid-search --survey survey.csv --topics topics.csv --out results.csv
"""


def _debug_parent() -> argparse.ArgumentParser:
    parent = argparse.ArgumentParser(add_help=False)
    parent.add_argument(
        "--debug", action="store_true", default=argparse.SUPPRESS, help=argparse.SUPPRESS
    )
    return parent


def _add_input_args(parser: argparse.ArgumentParser, *, overrides: bool) -> None:
    parser.add_argument(
        "--survey", required=True, metavar="PATH", help="Qualtrics survey export (CSV or ODS)"
    )
    parser.add_argument(
        "--topics",
        metavar="PATH",
        help="topics/coaches/departments master (CSV or ODS); omit when --capacities is given",
    )
    parser.add_argument(
        "--capacities",
        metavar="PATH",
        help="capacity triplet file (topics/coaches/departments; CSV or "
        "ODS). When given together with --topics it wins: the "
        "entities come from the capacity file.",
    )
    if overrides:
        parser.add_argument(
            "--overrides", metavar="PATH", help="optional overrides file (forced/banned/cost rows)"
        )
    parser.add_argument(
        "--config", metavar="PATH", help="allocation config JSON (default: built-in defaults)"
    )


def build_parser(prog: str = "thesis-allocation") -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=prog,
        description="Allocate students to thesis topics with an ILP solver "
        "(survey + topics master in, reviewed ODS workbook out).",
        epilog=_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {_VERSION}")
    parser.add_argument(
        "--debug", action="store_true", help="show a traceback when an unexpected error occurs"
    )

    sub = parser.add_subparsers(dest="command", metavar="COMMAND", required=True)

    p_allocate = sub.add_parser(
        "allocate",
        parents=[_debug_parent()],
        help="solve the allocation and write the ODS workbook",
        description="Parse the survey and topics master (plus optional overrides), "
        "validate the inputs, solve the ILP, write the 3-sheet ODS workbook "
        "and print a summary (or --json metrics).",
    )
    _add_input_args(p_allocate, overrides=True)
    p_allocate.add_argument(
        "--out",
        default="allocation.ods",
        metavar="PATH",
        help="output workbook path (default: %(default)s)",
    )
    p_allocate.add_argument(
        "--json",
        action="store_true",
        help="print a metrics JSON object instead of the human summary",
    )
    p_allocate.add_argument(
        "--explanations",
        metavar="PATH",
        help="also write a per-student CSV explaining each outcome "
        "(what blocked every better-ranked choice)",
    )
    p_allocate.set_defaults(handler=cmd_allocate)

    p_validate = sub.add_parser(
        "validate",
        parents=[_debug_parent()],
        help="validate inputs without solving",
        description="Run the full input validation (parsers + engine checks) and print "
        "the report. Warnings are printed to stderr but still exit 0.",
    )
    _add_input_args(p_validate, overrides=True)
    p_validate.set_defaults(handler=cmd_validate)

    p_evaluate = sub.add_parser(
        "evaluate",
        parents=[_debug_parent()],
        help="re-check an allocation workbook against survey and topics",
        description="Read a (possibly hand-edited) allocation ODS, recompute ranks, costs "
        "and metrics against the current survey and topics master (plus optional "
        "overrides), and print capacity/rank verdicts — or the verdicts and "
        "metrics as JSON (--json). Exits 1 when constraint violations are found.",
    )
    _add_input_args(p_evaluate, overrides=True)
    p_evaluate.add_argument(
        "--allocation", required=True, metavar="PATH", help="allocation workbook to check (ODS)"
    )
    p_evaluate.add_argument(
        "--json",
        action="store_true",
        help="print verdicts and recomputed metrics as JSON instead of the human report",
    )
    p_evaluate.set_defaults(handler=cmd_evaluate)

    p_survey_export = sub.add_parser(
        "survey-export",
        parents=[_debug_parent()],
        help="write the editable survey export (CSV or ODS)",
        description="Load the survey (plus optional entity master and overrides) and write "
        "the editable survey export — one row per accepted student with the "
        "tier/forced/banned coordinator columns — as CSV or ODS. The hand-edited "
        "file can be re-uploaded as the survey. --out's extension selects the "
        "format (.csv or .ods).",
    )
    _add_input_args(p_survey_export, overrides=True)
    p_survey_export.add_argument(
        "--out",
        default="survey-export.csv",
        metavar="PATH",
        help="output path; the extension (.csv or .ods) selects the format (default: %(default)s)",
    )
    p_survey_export.set_defaults(handler=cmd_survey_export)

    p_grid_search = sub.add_parser(
        "grid-search",
        parents=[_debug_parent()],
        help="run the rank-cost grid search headlessly",
        description="Sweep preference-rank cost combinations through the Grid Search "
        "page's engine: one ILP solve per admissible combo over the chosen value "
        "ladder, every combo scored as first choices vs fairness (Atkinson, epsilon 5, "
        "over a fixed rank scale: 1st 1.0 ... 5th 0.2, off-list 0.1, unplaced 0.05). Writes the "
        "results table as CSV (--out) and optionally the full structured report "
        "(including recommendations) as JSON (--json), and prints the top "
        "recommendations plus the Pareto-front outcomes.",
    )
    _add_input_args(p_grid_search, overrides=True)
    p_grid_search.add_argument(
        "--cores",
        type=int,
        metavar="N",
        help="solve this many combos in parallel, each driving its own CBC process "
        "(default: the engine's serial sweep)",
    )
    p_grid_search.add_argument(
        "--ladder",
        choices=("coarse", "fine"),
        default="coarse",
        help="value ladder swept on every cost axis: coarse (5-7 values) or fine "
        "(10-11 values, much bigger grids) (default: %(default)s)",
    )
    p_grid_search.add_argument(
        "--out",
        default="grid-search-results.csv",
        metavar="PATH",
        help="output CSV for the per-combo results table (default: %(default)s)",
    )
    p_grid_search.add_argument(
        "--json",
        metavar="PATH",
        help="also write the full structured results (per-combo payloads, Pareto "
        "outcomes, recommendations, scoring scale) as JSON to this path",
    )
    p_grid_search.set_defaults(handler=cmd_grid_search)

    return parser


def _dispatch(argv: Sequence[str] | None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        return _exit_code(exc.code)
    try:
        return int(args.handler(args) or EXIT_OK)
    except CliError as exc:
        _err(f"error: {exc}")
        return EXIT_USAGE
    except KeyboardInterrupt:
        _err("interrupted")
        return EXIT_INTERRUPTED
    except BrokenPipeError:
        raise
    except Exception as exc:
        if getattr(args, "debug", False):
            traceback.print_exc()
        else:
            _err(f"error: unexpected {type(exc).__name__}: {exc}")
            _err("(run with --debug for a traceback)")
        return EXIT_FAILED


def main(argv: Sequence[str] | None = None) -> int:
    try:
        return _dispatch(argv)
    except BrokenPipeError:
        _devnull_stdout()
        return EXIT_OK


def run(argv: Sequence[str] | None = None) -> None:
    try:
        sys.stdout.reconfigure(errors="replace")
        sys.stderr.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass
    code = main(argv)
    try:
        sys.stdout.flush()
    except BrokenPipeError:
        _devnull_stdout()
    sys.exit(code)


if __name__ == "__main__":
    run()
