from __future__ import annotations

import hashlib
import io
from collections.abc import Iterable
from csv import writer

from thesis_allocation.engine.entities import Student
from thesis_allocation.io.ods import neutralise_formula
from thesis_allocation.vocabulary import natural_sort_key

_PSEUDONYM_PREFIX = "Student-"


def pseudonym_map(student_ids: Iterable[str], salt: str = "") -> dict[str, str]:
    ids = sorted({str(s).strip() for s in student_ids if str(s).strip()})
    digests = {sid: hashlib.sha256(f"{salt}:{sid}".encode()).hexdigest() for sid in ids}
    length = 4
    while length < 64:
        codes = {sid: digest[:length] for sid, digest in digests.items()}
        if len(set(codes.values())) == len(codes):
            return {sid: f"{_PSEUDONYM_PREFIX}{code}" for sid, code in codes.items()}
        length += 2
    return {sid: f"{_PSEUDONYM_PREFIX}{digest}" for sid, digest in digests.items()}


def pseudonym_csv(students: Iterable[Student], salt: str = "") -> str:
    mapping = pseudonym_map((s.student_id for s in students), salt)
    buffer = io.StringIO()
    out = writer(buffer)
    out.writerow(["pseudonym", "student_id", "student_number", "last_name", "first_name", "email"])
    for student in sorted(students, key=lambda s: natural_sort_key(s.student_id)):
        out.writerow(
            [
                neutralise_formula(cell)
                for cell in (
                    mapping[student.student_id],
                    student.student_id,
                    student.student_number,
                    student.last_name,
                    student.first_name,
                    student.email,
                )
            ]
        )
    return buffer.getvalue()
