from __future__ import annotations

from dataclasses import dataclass, replace

import streamlit as st

from thesis_allocation.app.session_state import (
    DashboardState,
)
from thesis_allocation.engine.entities import Assignment, Student

_UNDO_STACK_KEY = "_ta_undo_stack"


def lock_assignment(state: DashboardState, student_id: str, topic_id: str) -> None:
    state.locked_assignments[student_id] = topic_id


def unlock_assignment(state: DashboardState, student_id: str) -> None:
    state.locked_assignments.pop(student_id, None)


@dataclass(frozen=True)
class SkippedLock:
    student_id: str
    topic_id: str
    reason: str


@dataclass(frozen=True)
class LockedSolveInputs:
    students: list[Student]
    applied: dict[str, str]
    skipped: list[SkippedLock]


def locked_solve_inputs(state: DashboardState) -> LockedSolveInputs:
    td = state.topics_data
    assert state.students is not None and td is not None, "locks need parsed inputs"
    known_topics = {t.topic_id for t in td.topics}
    students: list[Student] = []
    applied: dict[str, str] = {}
    skipped: list[SkippedLock] = []
    for student in state.students:
        topic_id = state.locked_assignments.get(student.student_id)
        if topic_id is None:
            students.append(student)
        elif topic_id not in known_topics:
            skipped.append(SkippedLock(student.student_id, topic_id, "unknown"))
            students.append(student)
        elif topic_id in student.banned_topics:
            skipped.append(SkippedLock(student.student_id, topic_id, "banned"))
            students.append(student)
        else:
            applied[student.student_id] = topic_id
            students.append(replace(student, forced_topic=topic_id))
    return LockedSolveInputs(students, applied, skipped)


UNDO_STACK_LIMIT = 20


def undo_stack() -> list[list[Assignment] | None]:
    stack = st.session_state.get(_UNDO_STACK_KEY)
    if not isinstance(stack, list):
        stack = []
        st.session_state[_UNDO_STACK_KEY] = stack
    return stack


def push_undo(state: DashboardState) -> None:
    stack = undo_stack()
    stack.append(list(state.manual_edits) if state.manual_edits is not None else None)
    del stack[:-UNDO_STACK_LIMIT]


def clear_undo() -> None:
    st.session_state.pop(_UNDO_STACK_KEY, None)
