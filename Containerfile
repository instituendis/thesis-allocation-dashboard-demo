FROM ghcr.io/astral-sh/uv:0.9 AS uv

FROM docker.io/library/python:3.12-slim-trixie AS build
COPY --from=uv /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src/ ./src/
COPY samples/ ./samples/
COPY .streamlit/ ./.streamlit/
# WARNING: DEMO_MOD[E] is a glob on purpose. A checkout that has the DEMO_MODE
# marker file at its root (the demo repository does) copies it into the image.
# A checkout without one matches nothing here, and pyproject.toml anchors the
# COPY. Do not replace the glob with the literal name DEMO_MODE: a checkout
# without the marker would then fail to build. LICENSE and NOTICE are the
# package's license-files (pyproject.toml), so the project build needs them.
COPY pyproject.toml LICENSE NOTICE THIRD_PARTY_LICENSES.md DEMO_MOD[E] ./

RUN uv sync --frozen --no-dev

FROM docker.io/library/python:3.12-slim-trixie
RUN useradd --system --uid 10001 --create-home --shell /usr/sbin/nologin app
WORKDIR /app
COPY --from=build --chown=root:root /app /app
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 HOME=/home/app \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false
USER 10001
EXPOSE 8501
# SECURITY: 0.0.0.0 is for use inside the container only. Publish the port on
# 127.0.0.1 alone.
# SECURITY: XSRF protection stays ON (the Streamlit default). Do not switch it off
# to silence a proxy error; fix the proxy headers instead. If a proxy sits in
# front of the app, let it forward websockets; do not set
# --server.enableCORS=false either.
CMD ["streamlit", "run", "src/thesis_allocation/app/main.py", \
     "--server.address=0.0.0.0", "--server.port=8501", \
     "--server.headless=true", "--server.enableXsrfProtection=true"]
