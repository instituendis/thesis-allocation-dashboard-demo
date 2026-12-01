# Thesis Allocation (demo)

🎈 **Demo mode — the bundled sample data is fictional.** Every student, topic, coach and
department in this repository belongs to the imaginary Lanternfall Academy of
Improbable Arts.

Thesis Allocation assigns students to thesis topics from their ranked
preferences, within topic and coach capacities, with department minimums and
maximums as soft (penalised) or hard limits. A student whose ranked topics
are all full gets a topic outside their list or, when the rank limits rule
that out, stays unassigned; the result says which. An integer
program (PuLP/CBC) does the assignment; a Streamlit dashboard walks through
upload and validation, configuration, allocation, review and manual
adjustment, analysis and visualisations, run comparison and export (ODS
workbook, CSV, a pseudonymised HTML report).

This repository is a one-way export of a private repository. Changes made
here are overwritten by the next sync.

## Run it

```sh
uv sync
uv run streamlit run src/thesis_allocation/app/main.py
```

or with a container:

```sh
podman build -t thesis-allocation-demo -f Containerfile .
podman run --rm -p 127.0.0.1:8501:8501 --read-only --tmpfs /tmp thesis-allocation-demo
```

Then open <http://localhost:8501>. The `DEMO_MODE` file at the repository root
turns demo mode on: a fresh session starts with the 305-student set loaded,
and the Home page offers it and the 100, 200 and 300-student sets.
`THESIS_ALLOCATION_DEMO=0` turns demo mode off (the app then has no sample
data here).

## Data

`samples/demo/` holds the fictional sets, written by
`scripts/make_demo_samples.py` (fixed seed, byte-stable):

- `survey-synthetic[-N].csv/.ods`: survey exports with three header rows and a
  few warning-level edge cases (one unfinished response, four students not
  writing a thesis, one short preference list, one rank mismatch);
- `topics-master[-N].csv/.ods`: 27 topics, 21 coaches, 5 departments, with
  little room (about 1.1 seats per student, a few popular topics, the small
  Orchard Mysteries department and its devotees, department maxima at or
  just below the seat counts), so an optimal run places some students on their
  third, fourth and fifth choices;
- `topic_coach_department_capacity-synthetic[-N].csv/.ods`: the same entities
  as a capacity file (one row per topic and coach pair, with undetermined `-`
  cells);
- `survey-export-synthetic[-N].csv/.ods`: the app's own survey export;
- `overrides-synthetic.csv`: forced, banned and cost overrides;
- `grid-example-synthetic.json`, `grid-example-synthetic-300.json`:
  precomputed Grid Search sweeps of the default 305-student set and the
  300-student set (all five rank axes on the Coarse ladder, default
  settings), written by `scripts/make_demo_sweep.py --cores N`; the Grid
  Search page offers it when those inputs and settings are loaded.

## Your own column names

The parsers read the column names of the bundled samples. If your files spell
their headers differently, you can add the spellings instead of renaming the
columns: four modules in `src/thesis_allocation/io/` each load an optional
module of the same name with `_site` appended, when one is installed.

| Module | Optional module | It may define |
|---|---|---|
| `survey_columns.py` | `survey_columns_site.py` | `SURVEY_COLUMNS`: more `SurveyColumns` namings, tried after the default |
| `topic_columns.py` | `topic_columns_site.py` | `HEADER_ALIASES` (header spelling to canonical name) and `TOPICS_ONLY_COLUMNS` (spellings only a topics master has) |
| `capacity_columns.py` | `capacity_columns_site.py` | `HEADER_ALIASES` and `CAPACITY_ONLY_COLUMNS` (spellings only a capacity file has) |
| `allocation_schema.py` | `allocation_schema_site.py` | `SHEET_NAMES`, `COLUMN_NAMES` and `SUMMARY_LABELS`: the sheet names, headers and labels of the allocation workbook |

A header spelling is written in lower case, with every run of other
characters as one underscore (`Topic max` is `topic_max`). This repository
has no such module, so it reads and writes the names of the samples. The
tests expect those names: with a module of your own, two of them skip and
any other that quotes a name you respelled needs the new spelling.

## Tests

```sh
uv run pytest
```

A few checks in `tests/test_demo.py` skip here: they need files that only the
private repository has (a list of words no demo file may contain, and the
list of its non-demo sample sets), and they run there before every export.

## Licence

GNU Affero General Public License v3 or later (`LICENSE`, `NOTICE`).
`THIRD_PARTY_LICENSES.md` lists the licence each third-party package of the
app declares; the CBC solver binaries that PuLP bundles are under EPL-1.0.

The Home page names the licence. If you run the app as a service for others,
set `THESIS_ALLOCATION_SOURCE_URL` to the address of the source code you run
(an `https://` or `http://` address); the Home page then links to it as
"Source code".

## Contributing

This repository is a one-way export; pull requests are not merged here.
Report a problem as an issue.

## Security

Report a vulnerability privately, as described in [SECURITY.md](SECURITY.md).

## User guide

A step-by-step guide to the eleven pages and the CLI is in
[USER_GUIDE.md](USER_GUIDE.md).
