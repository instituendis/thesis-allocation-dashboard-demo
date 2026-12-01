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
| altair | 6.3.0 | BSD License | https://altair-viz.github.io |
| anyio | 4.15.1 | MIT | https://anyio.readthedocs.io/en/latest/ |
| attrs | 26.1.0 | MIT | https://www.attrs.org/ |
| certifi | 2026.10.23 | MPL-2.0 | https://github.com/certifi/python-certifi |
| charset-normalizer | 3.5.2 | MIT | https://github.com/jawah/charset_normalizer |
| click | 8.5.0 | BSD-3-Clause | https://click.palletsprojects.com/page/changes/ |
| defusedxml | 0.7.1 | PSFL | https://github.com/tiran/defusedxml |
| h11 | 0.16.0 | MIT | https://github.com/python-hyper/h11 |
| idna | 3.20 | BSD-3-Clause | https://github.com/kjd/idna |
| itsdangerous | 2.2.0 | BSD License | https://itsdangerous.palletsprojects.com/changes/ |
| jinja2 | 3.1.6 | BSD License | https://jinja.palletsprojects.com/changes/ |
| jsonschema | 4.26.0 | MIT | https://github.com/python-jsonschema/jsonschema |
| jsonschema-specifications | 2025.9.1 | MIT | https://jsonschema-specifications.readthedocs.io/ |
| markupsafe | 3.0.4 | BSD-3-Clause | https://palletsprojects.com/donate |
| narwhals | 2.28.0 | MIT | https://github.com/narwhals-dev/narwhals |
| networkx | 3.7 | BSD-3-Clause | https://networkx.org/ |
| numpy | 2.5.4 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | https://numpy.org |
| odfpy | 1.4.1 | Apache Software License; GNU General Public License (GPL); GNU Library or Lesser General Public License (LGPL) | https://github.com/eea/odfpy |
| packaging | 26.3 | Apache-2.0 OR BSD-2-Clause | https://packaging.pypa.io/ |
| pandas | 2.3.3 | BSD License | https://pandas.pydata.org |
| pillow | 13.0.0 | MIT-CMU | https://pillow.readthedocs.io/en/stable/releasenotes/index.html |
| plotly | 5.24.1 | MIT | https://plotly.com/python/ |
| protobuf | 7.36.2 | 3-Clause BSD License | https://developers.google.com/protocol-buffers/ |
| pulp | 2.9.0 | BSD License | https://github.com/coin-or/pulp |
| pyarrow | 26.0.0 | Apache-2.0 | https://arrow.apache.org/ |
| pydeck | 0.9.3 | Apache License 2.0 | https://github.com/visgl/deck.gl |
| python-dateutil | 3.0.0 | Dual License | https://github.com/dateutil/dateutil |
| python-multipart | 0.0.32 | Apache-2.0 | https://github.com/Kludex/python-multipart |
| pytz | 2026.5 | MIT | http://pythonhosted.org/pytz |
| referencing | 0.37.0 | MIT | https://referencing.readthedocs.io/ |
| requests | 2.34.2 | Apache-2.0 | https://requests.readthedocs.io |
| rpds-py | 2026.9.1 | MIT | https://rpds.readthedocs.io/ |
| six | 1.17.0 | MIT | https://github.com/benjaminp/six |
| starlette | 1.10.0 | BSD-3-Clause | https://github.com/Kludex/starlette |
| streamlit | 1.66.1 | Apache-2.0 | https://streamlit.io |
| tenacity | 9.2.1 | Apache-2.0 | https://github.com/jd/tenacity |
| typing-extensions | 4.16.0 | PSF-2.0 | https://github.com/python/typing_extensions |
| tzdata | 2026.5 | Apache-2.0 | https://github.com/python/tzdata |
| urllib3 | 2.8.0 | MIT | https://github.com/urllib3/urllib3 |
| uvicorn | 0.54.0 | BSD-3-Clause | https://uvicorn.dev/release-notes |
| watchdog | 6.0.0 | Apache-2.0 | https://github.com/gorakhargosh/watchdog |
| websockets | 17.3 | BSD-3-Clause | https://github.com/python-websockets/websockets |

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
