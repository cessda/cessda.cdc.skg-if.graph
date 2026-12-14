# SKG-IF API on top of QLever (FastAPI).
# Build context: the repository root.   docker build -f docker/api/Dockerfile -t cdc-skg-if-graph-api .
# Two dependencies (dartfx-rdf, kuha-common) come from git, so the build stage needs git and network access.
FROM python:3.12-slim AS build
RUN apt-get update && apt-get install -y --no-install-recommends git \
 && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.9.8 /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy
WORKDIR /app
COPY pyproject.toml uv.lock .python-version README.md ./
COPY src ./src
RUN uv sync --frozen --no-dev

FROM python:3.12-slim
RUN useradd --system --create-home api
COPY --from=build /app /app
ENV PATH=/app/.venv/bin:$PATH \
    QLEVER_URL=http://qlever:7019 \
    ROOT_PATH=""
USER api
WORKDIR /app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/').status == 200 else 1)"
CMD ["uvicorn", "cessda_cdc_skg_if_graph.qlever_api.api:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
