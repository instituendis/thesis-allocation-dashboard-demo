from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

from thesis_allocation.engine.entities import Coach, Topic
from thesis_allocation.engine.labels import capacity_display
from thesis_allocation.io.allocation_schema import COSUPERVISOR_COLUMN

Triplet = tuple[int, int, int | None]


def triplet(coach: Coach) -> Triplet:
    return (coach.capacity, coach.min_capacity, coach.target)


def triplet_display(value: Triplet) -> str:
    cap, low, target = value
    return f"max {capacity_display(cap)} / min {low} / target {capacity_display(target)}"


def has_cosupervisor_column(header: Sequence[str]) -> bool:
    return COSUPERVISOR_COLUMN in (cell.strip() for cell in header)


@dataclass(frozen=True)
class CapacityDifference:
    coach_id: str
    session: Triplet
    workbook: Triplet


@dataclass(frozen=True)
class MergedCoaches:
    coaches: list[Coach]
    differences: tuple[CapacityDifference, ...] = ()
    added: tuple[str, ...] = ()

    @property
    def changed(self) -> bool:
        return bool(self.differences or self.added)

    def capacities(self) -> dict[str, int]:
        return {c.coach_id: c.capacity for c in self.coaches}


def merge_workbook_coaches(
    session_coaches: Sequence[Coach],
    workbook_coaches: Sequence[Coach] | None,
    workbook_topics: Sequence[Topic] = (),
    *,
    cosupervisor_column: bool = True,
) -> MergedCoaches:
    if not workbook_coaches:
        return MergedCoaches(list(session_coaches))
    sole = {t.coach_ids[0] for t in workbook_topics if len(t.coach_ids) == 1}
    by_id = {c.coach_id: c for c in workbook_coaches}
    session_ids = {c.coach_id for c in session_coaches}

    def declared(coach_id: str) -> bool:
        return cosupervisor_column or coach_id in sole

    merged: list[Coach] = []
    differences: list[CapacityDifference] = []
    for coach in session_coaches:
        found = by_id.get(coach.coach_id)
        if found is None or not declared(coach.coach_id) or triplet(found) == triplet(coach):
            merged.append(coach)
            continue
        differences.append(CapacityDifference(coach.coach_id, triplet(coach), triplet(found)))
        merged.append(
            replace(
                coach,
                capacity=found.capacity,
                min_capacity=found.min_capacity,
                target=found.target,
            )
        )
    added = [c for c in workbook_coaches if c.coach_id not in session_ids]
    merged.extend(added)
    return MergedCoaches(merged, tuple(differences), tuple(c.coach_id for c in added))


def merge_note(merged: MergedCoaches, coach_names: dict[str, str]) -> str | None:
    if not merged.changed:
        return None
    parts: list[str] = []
    for diff in merged.differences:
        name = coach_names.get(diff.coach_id, diff.coach_id)
        parts.append(
            f"{name}: workbook {triplet_display(diff.workbook)} used "
            f"(session {triplet_display(diff.session)})"
        )
    by_id = {c.coach_id: c for c in merged.coaches}
    for cid in merged.added:
        coach = by_id[cid]
        parts.append(
            f"{coach.name or cid}: only in the workbook, {triplet_display(triplet(coach))} used"
        )
    return (
        "The workbook's coach capacities differ from the session's; this validation uses "
        "the workbook's values (the session's master data is unchanged). " + "; ".join(parts) + "."
    )
