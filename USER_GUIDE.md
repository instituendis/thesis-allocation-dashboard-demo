# Thesis Allocation: user guide (demo)

This guide covers the demo build. Every student, topic, coach and department
in it is invented, so the files can be shared, printed and tried freely.

The app assigns students to thesis topics from their ranked preferences. It
respects topic, coach and department capacities and solves the assignment as
an integer program. You can use it from the browser (the Streamlit dashboard)
or from the command line.

## Start the app

With the `DEMO_MODE` file at the repository root, the app runs in demo mode:

- a banner reads "🎈 Demo mode — the bundled sample data is fictional";
- a fresh session loads the 305-student sample set on its own;
- the Home page offers the four synthetic sample sets (see below).

Start it with:

```sh
uv sync
uv run streamlit run src/thesis_allocation/app/main.py
```

Then open <http://localhost:8501>. Setting `THESIS_ALLOCATION_DEMO=0` turns
demo mode off. The sample loader then looks in `samples/`, which this
repository does not ship, so use your own files.

## The sample sets

The sample files are in `samples/demo/` and were written by
`scripts/make_demo_samples.py`.

| Sample set (Home page) | Survey file | Topics file | Survey rows |
|---|---|---|---|
| Synthetic base set (with edge cases), 305 students | `survey-synthetic.ods` | `topics-master.ods` | 310 |
| Synthetic 100 | `survey-synthetic-100.ods` | `topics-master-100.ods` | 105 |
| Synthetic 200 | `survey-synthetic-200.ods` | `topics-master-200.ods` | 205 |
| Synthetic 300 | `survey-synthetic-300.ods` | `topics-master-300.ods` | 305 |

The survey rows include the responses the parser skips. In every set these
are one unfinished response and four students who are not writing a thesis
this year. All four sets have 27 topics, 21 coaches and 5 departments, and
little room: about 1.1 seats per student, a few topics far more popular than
the rest, and a small department (Orchard Mysteries) whose devotees rank all
four of its topics first. Not everyone can have their first choice, so the
review, analysis and fairness pages have trade-offs to show.

The other sample files are:

- `topic_coach_department_capacity-synthetic[-N].csv/.ods`: the same entities
  as a capacity file, with one row per topic and coach pair (28 rows).
  Cells marked `-` mean no constraint.
- `survey-export-synthetic[-N].csv/.ods`: an editable survey export, as the
  Survey responses download produces it.
- `overrides-synthetic.csv`: forced, banned and cost overrides. Its columns
  are `student_id,action,topic_id,value`.

## The pages, in menu order

The sidebar lists eleven pages. Start on Home and follow the workflow checklist
there.

1. **Home**: the workflow checklist, a sample-set selector and the
   "🧪 Load sample data" button.
2. **Upload & Validate**: the survey (required), the topics master or a
   capacity file, and optional overrides. Each slot has a "🧪 Use sample"
   button. Parsed inputs and validation warnings are shown here.
3. **Data Explorer**: filterable tables of the students, topics, coaches,
   departments and the active run's assignments, with CSV download of the rows
   shown.
4. **Configure**: all solver settings. "⬇️ Save config (JSON)" saves them and
   "↩️ Reset to defaults" restores them.
5. **Grid Search**: sweeps rank-cost combinations and scores every one on
   the same fixed rank scale, whatever costs it was solved with. A student
   scores 1.0 for their 1st choice, 0.8 for the 2nd, 0.6, 0.4 and 0.2 for
   the 3rd to 5th (a 6th or later choice also 0.2; with tied preferences the
   rank follows the tier-rank mode), 0.1 when placed off their list and
   0.05 when left unplaced; every student counts. The two lowest scores are
   above 0 on purpose: fairness raises each score to a negative power, which
   has no value at 0. The chart plots **first choices** (students on their
   1st choice) against **fairness**: the satisfaction every student would
   need to get for an allocation this good, counting the worse-off most
   (Atkinson, ε = 5). Fairness never exceeds the average satisfaction and
   equals it when everyone has the same outcome. The table also shows the
   average satisfaction, the top-3 share and **topic balance** (1 − Gini of
   each topic's share of seats filled). The Pareto front keeps the outcomes
   no other combination matches on both axes and beats on one, and lists
   combinations with the same outcome together. The recommendations are
   most first choices, fairest and balanced (the front's outcome whose
   worse score, normalised over the front, is highest). "✅ Adopt costs"
   copies a chosen combination into the configuration; it starts on the
   balanced one. "⬇️ Download results (CSV)" saves the table. A sweep
   restored from a snapshot made before version 0.0.6 keeps its old scores
   and says so. With the 300-student sample set loaded and the default
   settings, the page also offers "📦 Show the example sweep": a sweep of all
   five rank axes on the Coarse ladder (661 combinations) computed
   beforehand on a workstation and shipped with the sample data. It is
   labelled as precomputed wherever it shows; your own sweep replaces it.
   With other data or any changed setting it is not offered.
   The value ladders are Coarse, Fine and Quick; Quick with all five rank
   axes selected solves 22 combinations and suits a small server.
6. **Allocate**: "▶️ Run allocation" solves with the current inputs and
   configuration. The result becomes the active run and is kept in the run
   history.
7. **Analysis**: who the allocation serves (students, coaches, departments), how
   fair it is and how capacity-bound it is.
8. **Review & Adjust**: the assignment table with a student detail panel. Move
   or swap a student, then "✅ Apply change" or "✅ Apply swap". Use "↩️ Undo
   last edit" or "↩️ Revert all manual edits" to step back. An edited workbook
   from the Export page can be uploaded here again.
9. **Visualisations**: Sankey, chord, network, heatmap and distribution charts
   of the active run, with manual edits included.
10. **Compare Runs**: metrics of the selected runs side by side. With exactly
    two runs, it also shows the student-level topic differences.
11. **Export**: the downloads listed below.

The sidebar on every page has "⬇️ Download snapshot" (saved as
`thesis_allocation_session_<YYYYMMDD_HHMM>.json`) and "⬆️ Restore snapshot".
A snapshot holds the uploads, the parsed data, the configuration and the full
run history.

## A first run with the 305-student set

1. On Home, keep "Synthetic base set (with edge cases)" and check the checklist.
2. On Upload & Validate, review the warnings. This set contains the edge cases
   listed above on purpose, so warnings are expected.
3. On Allocate, click "▶️ Run allocation". The run is expected to be optimal,
   with all 305 students assigned: 130 to their first choice, 105 to their
   second, 60 to their third, 9 to their fourth and one to their fifth.
   Orchard Mysteries and Dragon Keeping end at their desired maximum, which
   the solver enforces by default (Configure: a soft maximum whose penalty
   is higher than any preference cost, or a hard cap).
4. On Review & Adjust, open a student to see their assignment and its
   explanation. Make a manual change if you want one.
5. On Export, download the files you need.

## Exports

Each download name has a time stamp (`YYYYMMDD-HHMMSS`) after the base name.

| Download (Export page) | File | Contents |
|---|---|---|
| Download survey responses (CSV) / (ODS) | `survey-responses-<stamp>.csv` / `.ods` | The survey in the editable export layout. |
| Download topic reference (CSV) | `topics-reference-<stamp>.csv` | Topics, coaches and departments, for joining files back. |
| Download allocation ODS | `allocation-<stamp>.ods` | The three-sheet workbook for review, manual adjustment and re-upload. |
| Download pseudonymised HTML report | `allocation-report-<stamp>.html` | A report with pseudonymised students. |
| Download pseudonym legend (CSV) | `pseudonym-legend-<stamp>.csv` | Maps pseudonyms back to students. Keep it apart from the report. |
| Download student explanations (CSV) | `allocation-explanations-<stamp>.csv` | For each student, what blocked every better-ranked choice. |
| Download assignments (CSV) | `assignments-<stamp>.csv` | One row per assigned student. |
| Download coach roster (CSV) | `coach-roster-<stamp>.csv` | One row per coach and student. |
| Download department summary (CSV) | `department-summary-<stamp>.csv` | Students per department against its target. |
| Coach supervision lists (CSV) | `coach-supervision-lists-<stamp>.csv` | Under "Mailing drafts". Contains personal data by design. |
| Student letters (TXT) | `student-letters-<stamp>.txt` | Under "Mailing drafts". Contains personal data by design. |
| Download config JSON | `allocation-config-<stamp>.json` | The configuration, for reuse. |
| Download session snapshot (JSON) | `ta-session-<stamp>.json` | The whole session, restorable from the sidebar. |

Spreadsheet and CSV exports neutralise text cells that begin with `=`, `+`,
`-` or `@`, so a cell is not run as a formula when the file is opened.

## Command line

The command is `thesis-allocation`. Run it through uv from the repository
root, for example `uv run thesis-allocation --help`. Every subcommand that
reads the inputs accepts these options:

- `--survey PATH` (required): the survey export, CSV or ODS;
- `--topics PATH`: the topics master, CSV or ODS. Leave it out when you give
  `--capacities`;
- `--capacities PATH`: the capacity file. When given with `--topics`, the
  entities come from the capacity file;
- `--overrides PATH`: forced, banned and cost rows;
- `--config PATH`: a configuration JSON file. The default is the built-in one.

The subcommands are:

| Subcommand | Does | Extra options |
|---|---|---|
| `allocate` | Solves the allocation and writes the workbook. | `--out PATH` (default `allocation.ods`), `--json` (metrics as JSON), `--explanations PATH` (per-student CSV) |
| `validate` | Checks the inputs and prints the report, without solving. | none |
| `evaluate` | Re-checks an edited allocation workbook against the survey and topics. Exits 1 when it finds constraint violations. | `--allocation PATH` (required), `--json` |
| `survey-export` | Writes the editable survey export, as CSV or ODS. | `--out PATH` (default `survey-export.csv`; the extension picks the format) |
| `grid-search` | Runs the rank-cost sweep of the Grid Search page. | `--out PATH` (default `grid-search-results.csv`), `--json PATH`, `--ladder coarse` or `fine`, `--cores N` |

Two global options exist: `--version`, and `--debug` (shows a traceback when an
unexpected error occurs).

Examples, using the sample files:

```sh
uv run thesis-allocation allocate \
    --survey samples/demo/survey-synthetic.csv \
    --topics samples/demo/topics-master.ods --out allocation.ods

uv run thesis-allocation allocate \
    --survey samples/demo/survey-synthetic.csv \
    --capacities samples/demo/topic_coach_department_capacity-synthetic.csv \
    --out allocation.ods

uv run thesis-allocation evaluate \
    --survey samples/demo/survey-synthetic.csv \
    --topics samples/demo/topics-master.ods --allocation allocation.ods
```

Exit codes: 0 for success, 1 for a failure (an infeasible allocation, a time
limit that passed before any allocation was found, or constraint violations
found by `evaluate`), and 2 for a usage or input error
(missing or unreadable files, unparseable data, validation errors).

## Tests

```sh
uv run pytest
```

The demo ships the engine, input/output, chart and page tests that run on the
demo data and small hand-built cases. Six checks in `tests/test_demo.py` skip
because they need files that only the private repository has: four search
the demo files, every rendered page and every export for a list of words
(real names that must never appear here), and two need the list of its
non-demo sample sets. They run in the private repository before every export.
