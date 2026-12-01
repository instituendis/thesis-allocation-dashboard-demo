#!/usr/bin/env python3
"""Generate the fictional demo sample sets in ``samples/demo/``.

Everything here is invented: the Lanternfall Academy of Improbable Arts,
its five departments, 21 coaches, 27 thesis topics and every student. Each
set has the file names the app loads, sizes 305/100/200/300 (the default set
first), the same warning-level edge cases and little room: about 1.1 seats
per student, preferences skewed towards a few popular topics and department
minimums that pull students into the quieter departments, so an optimal run
places some students on their third to fifth choice. Demo mode
(``thesis_allocation.app.demo``) only swaps the directory. It needs no other
input file.

Usage::

    uv run python scripts/make_demo_samples.py [--out samples/demo]

Output is byte-stable (seeded ``random.Random(7)``, fixed zip dates);
``tests/test_demo.py`` checks that it reproduces the committed files.
"""

from __future__ import annotations

import argparse
import csv
import zipfile
from pathlib import Path

from demo_sample_plan import (  # noqa: F401
    CAPACITY_HEADER,
    N_TOPICS,
    OVERRIDES,
    TOPIC_HEADER,
    capacity_rows,
    data_row,
    header_rows,
    make_students,
    topic_rows,
)
from odf.opendocument import OpenDocumentSpreadsheet
from odf.table import Table, TableCell, TableRow
from odf.text import P as TextP

from thesis_allocation.io.qualtrics import parse_survey
from thesis_allocation.io.survey_export import survey_export_csv_bytes, survey_export_ods_bytes

OUT = Path(__file__).resolve().parents[1] / "samples" / "demo"
BASE_SIZE = 305
SIZES = (BASE_SIZE, 100, 200, 300)


def _normalise_zip(path: Path) -> None:
    with zipfile.ZipFile(path) as src:
        entries = [(info.filename, src.read(info.filename)) for info in src.infolist()]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as dst:
        for name, data in entries:
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_STORED if name == "mimetype" else zipfile.ZIP_DEFLATED
            dst.writestr(info, data)


def write_ods(path: Path, rows: list[list[object]]) -> None:
    doc = OpenDocumentSpreadsheet()
    table = Table(name="Sheet1")
    for row in rows:
        tr = TableRow()
        for val in row:
            tc = TableCell(valuetype="string")
            tc.addElement(TextP(text=str(val)))
            tr.addElement(tc)
        table.addElement(tr)
    doc.spreadsheet.addElement(table)
    doc.save(str(path))
    _normalise_zip(path)


def write_csv(path: Path, rows: list[list[object]]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows(rows)


def generate(out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    var_row, labels, import_row, rank_cols = header_rows()
    written: list[Path] = []
    for size in SIZES:
        sfx = "" if size == BASE_SIZE else f"-{size}"
        students = make_students(size)
        survey = [var_row, labels, import_row] + [
            data_row(s, i, var_row, rank_cols) for i, s in enumerate(students, start=1)
        ]
        tables = {
            f"survey-synthetic{sfx}": survey,
            f"topics-master{sfx}": [TOPIC_HEADER] + topic_rows(size),
            f"topic_coach_department_capacity-synthetic{sfx}": [CAPACITY_HEADER]
            + capacity_rows(size),
        }
        for stem, rows in tables.items():
            write_csv(out / f"{stem}.csv", rows)
            write_ods(out / f"{stem}.ods", rows)
            written += [out / f"{stem}.csv", out / f"{stem}.ods"]
    for size in SIZES:
        sfx = "" if size == BASE_SIZE else f"-{size}"
        parsed = parse_survey(out / f"survey-synthetic{sfx}.csv").students
        csv_path = out / f"survey-export-synthetic{sfx}.csv"
        ods_path = out / f"survey-export-synthetic{sfx}.ods"
        csv_path.write_bytes(survey_export_csv_bytes(parsed))
        ods_path.write_bytes(survey_export_ods_bytes(parsed))
        _normalise_zip(ods_path)
        written += [csv_path, ods_path]
    overrides = out / "overrides-synthetic.csv"
    overrides.write_text(OVERRIDES, encoding="utf-8")
    written.append(overrides)
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=OUT, help="output directory")
    args = parser.parse_args()
    for path in generate(args.out):
        print(f"  {path.name:48s} {path.stat().st_size:8,d} B")


if __name__ == "__main__":
    main()
