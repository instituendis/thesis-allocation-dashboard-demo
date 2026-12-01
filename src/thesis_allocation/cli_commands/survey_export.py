from __future__ import annotations

import argparse
from pathlib import Path

from thesis_allocation.cli_commands.common import EXIT_OK, CliError, _say
from thesis_allocation.cli_commands.inputs import (
    _fail_on_errors,
    _load_inputs,
    _print_warnings,
)


def cmd_survey_export(args: argparse.Namespace) -> int:
    from thesis_allocation.io.survey_export import (
        survey_export_csv_bytes,
        survey_export_ods_bytes,
        topic_reference_csv_bytes,
    )

    out = Path(args.out)
    suffix = out.suffix.lower()
    if suffix not in (".csv", ".ods"):
        raise CliError(
            f"cannot write survey export {args.out!r}: unsupported extension"
            f" {suffix!r} (use .csv or .ods)"
        )

    inputs = _load_inputs(args, with_overrides=True)
    _fail_on_errors(inputs.errors)
    _print_warnings(inputs.warnings)

    payload = (
        survey_export_csv_bytes(inputs.students)
        if suffix == ".csv"
        else survey_export_ods_bytes(inputs.students, inputs.topics, inputs.coaches)
    )
    reference = out.with_name(f"{out.stem}-topics.csv")
    try:
        out.write_bytes(payload)
        if suffix == ".csv" and inputs.topics:
            reference.write_bytes(topic_reference_csv_bytes(inputs.topics, inputs.coaches))
    except OSError as exc:
        raise CliError(f"cannot write survey export {args.out!r}: {exc}") from None
    _say(f"survey export: {len(inputs.students)} student(s) written to {args.out}")
    if suffix == ".csv" and inputs.topics:
        _say(f"topic reference: {len(inputs.topics)} topic(s) written to {reference}")
    return EXIT_OK
