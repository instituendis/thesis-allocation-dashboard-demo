from __future__ import annotations

import argparse
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from thesis_allocation.cli_commands.common import CliError, _err
from thesis_allocation.engine.config import AllocationConfig
from thesis_allocation.engine.entities import Coach, Department, Student, Topic


@dataclass
class _Inputs:
    cfg: AllocationConfig
    students: list[Student]
    topics: list[Topic]
    coaches: list[Coach]
    departments: list[Department]
    skipped: list[tuple[str, str]]
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    overrides_rows: int = 0


def _parse(
    label: str,
    parser_func: Callable[..., Any],
    path: str,
    **kwargs: Any,
) -> Any:
    try:
        return parser_func(path, **kwargs)
    except CliError:
        raise
    except Exception as exc:
        raise CliError(f"cannot parse {label} {path!r}: {type(exc).__name__}: {exc}") from None


def _read_upload(label: str, parser: Callable[[str], Any], path: str) -> tuple[str, bytes]:
    try:
        parser(path)
        data = Path(path).read_bytes()
    except CliError:
        raise
    except Exception as exc:
        raise CliError(f"cannot parse {label} {path!r}: {type(exc).__name__}: {exc}") from None
    return Path(path).name, data


def _load_config(path: str | None) -> AllocationConfig:
    if not path:
        return AllocationConfig.default()
    try:
        cfg = AllocationConfig.load_json(path)
    except OSError as exc:
        raise CliError(f"cannot read config {path!r}: {exc}") from None
    except (ValueError, KeyError, TypeError) as exc:
        raise CliError(f"invalid config {path!r}: {exc}") from None
    errors = cfg.validate()
    if errors:
        raise CliError("config errors:\n" + "\n".join(f"  - {e}" for e in errors))
    return cfg


def _load_inputs(args: argparse.Namespace, *, with_overrides: bool) -> _Inputs:
    from thesis_allocation.io.capacities import parse_capacities
    from thesis_allocation.io.overrides import parse_overrides
    from thesis_allocation.io.pipeline import EntityPrecedence, load_inputs
    from thesis_allocation.io.topics import parse_topics

    topics_arg = getattr(args, "topics", None)
    capacities_arg = getattr(args, "capacities", None)
    if not topics_arg and not capacities_arg:
        raise CliError("one of --topics or --capacities is required")

    cfg = _load_config(args.config)

    survey_upload: tuple[str, bytes] | None = None
    survey_read_error: str | None = None
    try:
        survey_upload = (Path(args.survey).name, Path(args.survey).read_bytes())
    except OSError as exc:
        survey_read_error = f"survey: cannot read survey file {args.survey}: {exc}"

    capacities_upload: tuple[str, bytes] | None = None
    topics_upload: tuple[str, bytes] | None = None
    if capacities_arg:
        if topics_arg:
            _err(
                f"note: --capacities given together with --topics;"
                f" using entities from {capacities_arg}"
            )
        capacities_upload = _read_upload("capacity file", parse_capacities, capacities_arg)
    else:
        topics_upload = _read_upload("topics master", parse_topics, topics_arg)

    overrides_upload: tuple[str, bytes] | None = None
    if with_overrides and getattr(args, "overrides", None):
        overrides_upload = _read_upload("overrides", parse_overrides, str(args.overrides))

    loaded = load_inputs(
        survey_upload,
        capacities_upload,
        topics_upload,
        overrides_upload,
        entity_precedence=EntityPrecedence.FLAG_WINS,
    )
    errors = list(loaded.errors)
    if survey_read_error is not None:
        errors.insert(0, survey_read_error)

    for identifier, reason in loaded.skipped:
        _err(f"note: skipped {identifier}: {reason}")

    td = loaded.topics_data
    assert td is not None, "one of --topics/--capacities was validated and pre-parsed above"
    return _Inputs(
        cfg=cfg,
        students=list(loaded.students),
        topics=td.topics,
        coaches=td.coaches,
        departments=td.departments,
        skipped=list(loaded.skipped),
        errors=errors,
        warnings=list(loaded.warnings),
        overrides_rows=loaded.overrides_rows,
    )


def _fail_on_errors(errors: Sequence[str]) -> None:
    if errors:
        raise CliError("input errors:\n" + "\n".join(f"  - {e}" for e in errors))


def _print_warnings(warnings: Iterable[str]) -> None:
    for warning in warnings:
        _err(f"warning: {warning}")
