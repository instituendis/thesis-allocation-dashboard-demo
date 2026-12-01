from __future__ import annotations

import html
from datetime import datetime

from thesis_allocation.app.report_parts.css import _CSS
from thesis_allocation.app.report_parts.pseudonyms import pseudonym_csv, pseudonym_map
from thesis_allocation.app.report_parts.views import _dept_index, _kpis, _rank_rows, _topic_index
from thesis_allocation.engine.entities import Assignment, Coach, Department, Student, Topic
from thesis_allocation.engine.labels import rank_label, topic_label
from thesis_allocation.engine.results import AllocationMetrics
from thesis_allocation.vocabulary import natural_sort_key

__all__ = [
    "pseudonym_csv",
    "pseudonym_map",
    "render_report_html",
]


def _e(value: object) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _rank_label(rank: int | None) -> str:
    return rank_label(rank)


def render_report_html(
    students: list[Student],
    topics: list[Topic],
    coaches: list[Coach],
    departments: list[Department],
    assignments: list[Assignment],
    metrics: AllocationMetrics | None,
    salt: str,
) -> str:
    aliases = pseudonym_map((s.student_id for s in students), salt)
    by_student: dict[str, Assignment] = {}
    for a in assignments:
        by_student.setdefault(a.student_id, a)
    topic_by_id = {t.topic_id: t for t in topics}

    kpis, gini_note = _kpis(students, assignments, metrics)
    dept_rows = _dept_index(departments, topics, assignments, metrics)
    topic_rows = _topic_index(topics, coaches, assignments, metrics)

    parts: list[str] = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        "<title>Thesis allocation report</title>",
        f"<style>{_CSS}</style>",
        "</head>",
        "<body>",
        "<h1>Thesis allocation report</h1>",
        f'<div class="meta">Generated {_e(datetime.now().strftime("%Y-%m-%d %H:%M"))} · '
        "students pseudonymised (stable salted hash); "
        "identities only via the separate legend CSV</div>",
        '<div class="kpis">',
    ]
    for label, value, tone in kpis:
        tone_attr = f" {tone}" if tone else ""
        parts.append(
            f'<div class="kpi{tone_attr}"><div class="label">{_e(label)}</div>'
            f'<div class="value">{_e(value)}</div></div>'
        )
    parts.append("</div>")
    if gini_note:
        parts.append(f'<div class="note">{_e(gini_note)}</div>')

    parts.append("<h2>Departments</h2>")
    parts.append(
        '<table><thead><tr><th>Department</th><th class="num">Assigned</th>'
        '<th class="num">Desired min</th><th class="num">Desired max</th>'
        '<th class="num">Target</th>'
        "<th>Status</th></tr></thead><tbody>"
    )
    for row in dept_rows:
        status_bits: list[str] = []
        css = ""
        if not row["ok_min"]:
            status_bits.append(f"below min by {row['min'] - row['assigned']}")
            css = ' class="bad"'
        if not row["ok_max"]:
            status_bits.append(f"over max by {row['assigned'] - row['max']}")
            css = ' class="bad"'
        status = "; ".join(status_bits) if status_bits else "ok"
        max_text = "—" if row["max"] is None else str(row["max"])
        target_text = "—" if row["target"] is None else str(row["target"])
        parts.append(
            f'<tr{css}><td>{_e(row["id"])}</td><td class="num">{row["assigned"]}</td>'
            f'<td class="num">{row["min"]}</td><td class="num">{_e(max_text)}</td>'
            f'<td class="num">{_e(target_text)}</td>'
            f"<td>{_e(status)}</td></tr>"
        )
    parts.append("</tbody></table>")

    parts.append("<h2>Topic fill</h2>")
    parts.append(
        "<table><thead><tr><th>Topic</th><th>Dept</th><th>Coach</th>"
        '<th class="num">Assigned</th><th class="num">Capacity</th>'
        '<th class="num">Min</th><th class="num">Target</th>'
        "<th>Status</th></tr></thead><tbody>"
    )
    for row in topic_rows:
        css = (
            ' class="bad"'
            if row["overfilled"]
            else (' class="warn"' if row["assigned"] == 0 else "")
        )
        status = (
            '<span class="pill over">OVER</span>'
            if row["overfilled"]
            else ('<span class="pill">empty</span>' if row["assigned"] == 0 else "ok")
        )
        parts.append(
            f"<tr{css}><td>{_e(row['label'])}</td><td>{_e(row['dept'])}</td>"
            f'<td>{_e(row["coach"])}</td><td class="num">{row["assigned"]}</td>'
            f'<td class="num">{_e(row["capacity"])}</td>'
            f'<td class="num">{row["min"]}</td>'
            f'<td class="num">{_e(row["target"])}</td><td>{status}</td></tr>'
        )
    parts.append("</tbody></table>")

    parts.append("<h2>Preference ranks</h2>")
    parts.append(
        '<table><thead><tr><th>Rank</th><th class="num">Students</th>'
        '<th class="num">Tied</th></tr></thead><tbody>'
    )
    for label, count, tied in _rank_rows(students, assignments, metrics):
        parts.append(
            f'<tr><td>{_e(label)}</td><td class="num">{count}</td><td class="num">{tied}</td></tr>'
        )
    parts.append("</tbody></table>")
    parts.append(
        '<div class="note">Tied marks placements on an indifference tier: they '
        "keep their rank row, so a tied 1st choice still counts as a first choice, and are "
        "additionally counted as tied.</div>"
    )

    assigned_ids = set(by_student)
    parts.append("<h2>Students</h2>")
    parts.append(
        "<table><thead><tr><th>Student</th><th>Assigned topic</th>"
        '<th>Preference rank</th><th>Flag</th><th class="num">Cost</th>'
        "</tr></thead><tbody>"
    )
    listed: set[str] = set()
    for student in sorted(students, key=lambda s: aliases.get(s.student_id, s.student_id)):
        assignment = by_student.get(student.student_id)
        if assignment is None:
            continue
        listed.add(student.student_id)
        topic = topic_by_id.get(assignment.topic_id)
        topic_text = topic_label(topic) if topic is not None else assignment.topic_id
        flag = '<span class="pill forced">forced</span>' if assignment.forced else ""
        parts.append(
            f"<tr><td>{_e(aliases[student.student_id])}</td><td>{_e(topic_text)}</td>"
            f"<td>{_e(_rank_label(assignment.preference_rank))}</td><td>{flag}</td>"
            f'<td class="num">{assignment.effective_cost}</td></tr>'
        )
    for sid in sorted(set(assigned_ids) - listed, key=natural_sort_key):
        assignment = by_student[sid]
        topic = topic_by_id.get(assignment.topic_id)
        topic_text = topic_label(topic) if topic is not None else assignment.topic_id
        parts.append(
            f"<tr><td>{_e(aliases.get(sid, sid))}</td><td>{_e(topic_text)}</td>"
            f"<td>{_e(_rank_label(assignment.preference_rank))}</td><td></td>"
            f'<td class="num">{assignment.effective_cost}</td></tr>'
        )
    parts.append("</tbody></table>")

    unassigned = [s for s in students if s.student_id not in assigned_ids]
    if unassigned:
        parts.append("<h2>Unassigned</h2>")
        parts.append("<table><thead><tr><th>Student</th></tr></thead><tbody>")
        for student in sorted(unassigned, key=lambda s: aliases.get(s.student_id, s.student_id)):
            parts.append(f"<tr><td>{_e(aliases[student.student_id])}</td></tr>")
        parts.append("</tbody></table>")

    parts.append(
        "<footer>Self-contained report (inline CSS, no scripts). Student names and student "
        "numbers are replaced by salted pseudonyms; e-mails, response ids and free comments "
        "are dropped before rendering. The separate pseudonym legend CSV maps the pseudonyms "
        "back to students: store it apart from this report and secure it. Coach names and "
        "topics remain visible.</footer>"
    )
    parts.append("</body></html>\n")
    return "\n".join(parts)
