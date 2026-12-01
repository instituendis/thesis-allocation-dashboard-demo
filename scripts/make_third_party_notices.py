#!/usr/bin/env python3
"""Write ``THIRD_PARTY_LICENSES.md`` from the installed package metadata.

The table lists every package the app needs at run time: the closure of
``uv export --frozen --no-dev`` over ``uv.lock``, the set the container image
installs. Version and licence are read from the metadata of the interpreter
that runs this script, so run it in the project environment that holds exactly
the locked versions (``uv run python scripts/make_third_party_notices.py`` after
``uv sync --frozen``). A licence the metadata does not declare is listed as
"not determined"; it is never guessed.

Usage::

    uv run python scripts/make_third_party_notices.py            # rewrite the file
    uv run python scripts/make_third_party_notices.py --check    # fail if it is stale
"""

from __future__ import annotations

import argparse
import importlib.metadata as md
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NOTICE = ROOT / "THIRD_PARTY_LICENSES.md"
UNDETERMINED = "not determined"
PIN_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s\\;]+)")

HEADER = """\
# Third-party licences

The thesis allocation dashboard is AGPL-3.0-or-later (see `LICENSE` and
`NOTICE`). It uses the packages below at run time; they are installed
separately and keep their own licences. The list is every package that
`uv.lock` resolves for a run-time install (`uv export --frozen --no-dev`), with
the version the lock pins and the licence each package declares in its
installed metadata. The table is generated from that metadata by
`scripts/make_third_party_notices.py`, not written by hand.

A licence that the metadata does not declare is listed as "not determined".
Check that package's own project before relying on its licence.

| Package | Version | Declared licence | Project |
|---|---|---|---|
"""

FOOTER = """
## Solver binaries bundled with PuLP

The PuLP wheel ships prebuilt CBC solver executables
(`pulp/solverdir/cbc/<platform>/<arch>/cbc`) from the COIN-OR project. They are
under the Eclipse Public License 1.0 (EPL-1.0), whose full text PuLP ships next
to each binary as `coin-license.txt`. The app runs CBC as a separate process
and does not link with it, so the EPL-1.0 covers the solver only. A container
image or other redistribution that contains these binaries passes on that
`coin-license.txt` with them (installing the PuLP wheel does).

## Packages offered under several licences

odfpy declares Apache-2.0, GPL and LGPL (its files say Apache-2.0 OR
GPL-2.0-or-later OR LGPL-2.1-or-later); this project uses it under Apache-2.0.

## Not listed

The development group adds pytest and ruff. They are not installed at run time
and are not listed.
"""


def pins() -> list[tuple[str, str]]:
    out = subprocess.run(
        ["uv", "export", "--frozen", "--no-dev", "--no-emit-project", "--no-hashes"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    found = []
    for line in out.splitlines():
        m = PIN_RE.match(line)
        if m:
            found.append((m.group(1), m.group(2)))
    return found


def declared_licence(meta) -> str:
    expr = (meta.get("License-Expression") or "").strip()
    if expr:
        return expr
    lic = (meta.get("License") or "").strip()
    if lic and len(lic) < 120 and "\n" not in lic:
        return lic
    classifiers = sorted(
        {
            c.split("::")[-1].strip()
            for c in meta.get_all("Classifier") or []
            if c.startswith("License ::")
        }
    )
    return "; ".join(classifiers) or UNDETERMINED


def _repo_root(url: str) -> str:
    parts = url.split("/")
    if url.startswith("https://github.com/") and len(parts) > 5:
        return "/".join(parts[:5])
    return url


def project_url(meta) -> str:
    home = (meta.get("Home-page") or "").strip()
    if home:
        return _repo_root(home)
    for value in meta.get_all("Project-URL") or []:
        return _repo_root(value.split(",", 1)[-1].strip())
    return ""


def cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def render() -> str:
    rows = []
    problems = []
    for name, version in pins():
        try:
            dist = md.distribution(name)
        except md.PackageNotFoundError:
            problems.append(f"not installed: {name}=={version}")
            continue
        if dist.version != version:
            problems.append(f"{name} is {dist.version} here, the lock pins {version}")
            continue
        meta = dist.metadata
        rows.append((name, version, declared_licence(meta), project_url(meta)))
    if problems:
        raise SystemExit(
            "make_third_party_notices: run it in the project environment that holds "
            "the locked versions; " + "; ".join(problems)
        )
    rows.sort(key=lambda r: r[0].lower())
    table = "".join(
        f"| {cell(n)} | {cell(v)} | {cell(lic)} | {cell(url)} |\n" for n, v, lic, url in rows
    )
    return HEADER + table + FOOTER


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="fail if THIRD_PARTY_LICENSES.md differs from what would be written",
    )
    args = parser.parse_args(argv)
    text = render()
    if args.check:
        current = NOTICE.read_text(encoding="utf-8") if NOTICE.exists() else ""
        if current != text:
            print(
                f"{NOTICE.name} is stale: run scripts/make_third_party_notices.py",
                file=sys.stderr,
            )
            return 1
        print(f"{NOTICE.name} is up to date")
        return 0
    NOTICE.write_text(text, encoding="utf-8")
    print(f"wrote {NOTICE.name}: {text.count(chr(10) + '| ') - 1} packages")
    return 0


if __name__ == "__main__":
    sys.exit(main())
