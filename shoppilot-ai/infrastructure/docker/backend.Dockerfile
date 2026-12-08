# ---------------------------------------------------------------------------
# FastAPI backend — multi-stage, non-root, uv-managed
# ---------------------------------------------------------------------------
FROM python:3.12-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1

WORKDIR /srv/app

# System deps: none required for pure-Python wheels used here
RUN apt-get update && apt-get install -y --no-install-recommends \
        curl \
    && rm -rf /var/lib/apt/lists/*

# Stage 1: build wheels / install dependencies
FROM base AS builder
COPY --from=ghcr.io/astral-sh/uv:0.13.1 /uv /uvx /bin/
COPY backend/pyproject.toml backend/uv.lock* ./
RUN uv sync --frozen --no-install-project --extra ai || uv sync --no-install-project --extra ai

# Stage 2: runtime
FROM base AS runtime
RUN groupadd --system shoppilot && useradd --system --gid shoppilot --create-home shoppilot
COPY --from=builder --chown=shoppilot:shoppilot /srv/app /srv/app
COPY --chown=shoppilot:shoppilot backend /srv/app
# Repo-root configuration (evaluation regression thresholds, guardrail defaults).
COPY --chown=shoppilot:shoppilot config /srv/config
RUN chown -R shoppilot:shoppilot /srv/app /srv/config
# Writable media dir (tenant logos) — pre-created so the named volume
# mounted here inherits the non-root ownership.
RUN mkdir -p /srv/app/data/media && chown shoppilot:shoppilot /srv/app/data/media
USER shoppilot
ENV PATH="/srv/app/.venv/bin:$PATH"

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -f http://localhost:8000/api/health || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
