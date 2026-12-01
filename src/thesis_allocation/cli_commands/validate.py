from __future__ import annotations

import argparse

from thesis_allocation.cli_commands.common import EXIT_OK, EXIT_USAGE, _err, _say
from thesis_allocation.cli_commands.inputs import _load_inputs


def cmd_validate(args: argparse.Namespace) -> int:
    from thesis_allocation.engine.validate import validate_inputs

    inputs = _load_inputs(args, with_overrides=True)
    _say(f"survey:    {len(inputs.students)} student(s) parsed, {len(inputs.skipped)} skipped")
    _say(
        f"topics:    {len(inputs.topics)} topic(s), {len(inputs.coaches)} coach(es),"
        f" {len(inputs.departments)} department(s)"
    )
    if inputs.overrides_rows:
        _say(f"overrides: {inputs.overrides_rows} row(s) applied")

    errors = list(inputs.errors)
    warnings = list(inputs.warnings)
    if inputs.errors and not inputs.topics:
        _say("preferences: not checked against the topics (no topic was loaded)")
    else:
        report = validate_inputs(
            inputs.students, inputs.topics, inputs.coaches, inputs.departments, inputs.cfg
        )
        errors += report.errors
        warnings += report.warnings

    for error in errors:
        _err(f"error: {error}")
    for warning in warnings:
        _err(f"warning: {warning}")

    if errors:
        _say(f"validation failed: {len(errors)} error(s), {len(warnings)} warning(s)")
        return EXIT_USAGE
    _say(f"validation OK ({len(warnings)} warning(s))" if warnings else "validation OK")
    return EXIT_OK
