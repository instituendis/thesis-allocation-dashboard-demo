from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from thesis_allocation.app.session import DashboardState, RunRecord
from thesis_allocation.engine.attribution import (
    Supervision,
    resolve_supervision,
    supervising_coaches,
)
from thesis_allocation.engine.entities import Assignment, Student, Topic, is_unconstrained
from thesis_allocation.engine.labels import capacity_display
from thesis_allocation.io.topics import TopicsData


def effective_assignments(state: DashboardState, active: RunRecord) -> list[Assignment]:
    if state.manual_edits is not None:
        return state.manual_edits
    return list(active.assignments)


@dataclass(frozen=True)
class ReviewContext:
    state: DashboardState
    active: RunRecord
    td: TopicsData
    topics: dict[str, Topic]
    students: dict[str, Student]
    coach_names: dict[str, str]
    coach_capacities: dict[str, Any]
    effective_topic_of: dict[str, str]
    effective_supervision: Supervision
    edited_mode: bool
    unassigned_ids: list[str]

    def effective(self) -> list[Assignment]:
        return effective_assignments(self.state, self.active)

    def coach_fills(self, assignments: list[Assignment]) -> dict[str, int]:
        fills: dict[str, int] = {}
        supervision = resolve_supervision(assignments, self.topics, self.coach_capacities)
        for a in assignments:
            topic = self.topics.get(a.topic_id)
            if topic is not None:
                for coach_id in supervising_coaches(a, topic, supervision):
                    fills[coach_id] = fills.get(coach_id, 0) + 1
        return fills

    def student_label(self, sid: str) -> str:
        student = self.students.get(sid)
        name = student.display_name if student else sid
        return f"{name} — unassigned" if sid in self.unassigned_ids else name

    def coaches_label(self, coach_ids: tuple[str, ...]) -> str:
        return ", ".join(self.coach_names.get(c, c) for c in coach_ids)

    def coach_room(self, coach_id: str, fills: dict[str, int]) -> str:
        cap = self.coach_capacities.get(coach_id)
        if cap is None or is_unconstrained(cap):
            return capacity_display(cap)
        return str(max(0, cap - fills.get(coach_id, 0)))

    def rooms_note(self, coach_ids: tuple[str, ...], fills: dict[str, int]) -> str:
        if len(coach_ids) == 1:
            return self.coach_room(coach_ids[0], fills)
        return " · ".join(
            f"{self.coach_names.get(c, c)} {self.coach_room(c, fills)}" for c in coach_ids
        )

    def topic_code(self, topic_id: str) -> str:
        topic = self.topics.get(topic_id)
        return topic.survey_code if topic else topic_id

    def topic_label(self, topic_id: str) -> str:
        topic = self.topics.get(topic_id)
        return f"{topic.survey_code} — {topic.title}" if topic else topic_id

    def coach_cell(self, a: Assignment, topic: Topic) -> str:
        coach_id = self.effective_supervision.coach_of(a, topic)
        if coach_id is None:
            return "—"
        name = self.coach_names.get(coach_id, coach_id)
        return name if a.coach_id == coach_id else f"{name} (inferred)"
