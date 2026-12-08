# ---------------------------------------------------------------------------
# Background worker — Celery (Redis broker)
# ---------------------------------------------------------------------------
FROM python:3.12-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1

WORKDIR /srv/app

RUN apt-get update && apt-get install -y --no-install-recommends \
        curl \
    && rm -rf /var/lib/apt/lists/*

FROM base AS builder
COPY --from=ghcr.io/astral-sh/uv:0.13.1 /uv /uvx /bin/
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --extra ai --no-install-project

FROM base AS runtime
RUN groupadd --system shoppilot && useradd --system --gid shoppilot --create-home shoppilot
COPY --from=builder --chown=shoppilot:shoppilot /srv/app/.venv /srv/app/.venv
COPY --chown=shoppilot:shoppilot backend /srv/app
USER shoppilot
ENV PATH="/srv/app/.venv/bin:$PATH"

HEALTHCHECK --interval=60s --timeout=5s --start-period=15s --retries=2 \
    CMD celery -A app.worker inspect ping -d celery@$(hostname) || exit 1

CMD ["celery", "-A", "app.worker", "worker", "--loglevel=info"]
