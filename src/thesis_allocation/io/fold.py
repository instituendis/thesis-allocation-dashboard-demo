from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field

from thesis_allocation.io.grid import parse_int

__all__ = ["Folded", "department_errors", "report_conflicts"]


@dataclass
class Folded:
    value: int | None
    row: int | None = None
    conflicts: list[tuple[int, int]] = field(default_factory=list)
    bad: list[tuple[int, str]] = field(default_factory=list)

    def fold(self, row_no: int, value: int | None) -> None:
        if value is None:
            return
        if self.row is None:
            self.value, self.row = value, row_no
        elif self.value != value:
            self.conflicts.append((row_no, value))

    def fold_cell(self, row_no: int, raw: str, *, undetermined: Collection[str]) -> None:
        if raw in undetermined:
            return
        value = parse_int(raw)
        if value is None:
            self.bad.append((row_no, raw))
            return
        self.fold(row_no, value)


def report_conflicts(
    name: str,
    subject: str,
    bounds: Sequence[tuple[str, Folded]],
    errors: list[str],
    *,
    anchor_row: int | None = None,
) -> None:
    for label, slot in bounds:
        if not slot.conflicts:
            continue
        anchor = slot.row if anchor_row is None else anchor_row
        seen = ", ".join(f"row {r} -> {v}" for r, v in [(anchor, slot.value), *slot.conflicts])
        errors.append(f"{name}: conflicting {label} for {subject}: {seen}; keeping {slot.value}")


def department_errors(
    name: str,
    department_id: str,
    bounds: Sequence[tuple[str, Folded]],
    errors: list[str],
) -> None:
    subject = f"department '{department_id}'"
    for label, slot in bounds:
        for row_no, raw in slot.bad:
            errors.append(f"{name}: row {row_no}: bad {label} for {subject}: '{raw}' (ignored)")
    report_conflicts(name, subject, bounds, errors)
