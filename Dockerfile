# syntax=docker/dockerfile:1

ARG UV_VERSION

FROM ghcr.io/astral-sh/uv:${UV_VERSION} AS uv-bin

FROM python:3.12-slim AS base

# =====================================
# Stage 1: Build
# =====================================

FROM base AS builder

COPY --from=uv-bin /uv /uvx /bin/

ENV UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy

WORKDIR /app

COPY pyproject.toml uv.lock ./

RUN uv sync \
    --locked \
    --no-dev \
    --no-install-project

COPY . .

RUN uv sync \
    --locked \
    --no-dev \
    --no-editable

# =====================================
# Stage 2: Runtime
# =====================================

FROM base AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/app/.venv/bin:$PATH" \
    APP_ENVIRONMENT=production \
    APP_DEBUG=false \
    APP_DOCS_ENABLED=false

WORKDIR /app

RUN groupadd --gid 10001 appuser \
    && useradd --uid 10001 \
       --gid 10001 \
       --create-home appuser

COPY --from=builder /app/.venv /app/.venv
COPY scripts/index_chunks.py /app/scripts/index_chunks.py

RUN mkdir -p /app/data && chown appuser:appuser /app/data
ENV INGESTION_DATA_DIR=/app/data

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s \
    --timeout=5s \
    --start-period=10s \
    --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=3)"]

CMD ["uvicorn", \
     "enterprise_agentic_ai_platform.api.app:create_app", \
     "--factory", \
     "--host", "0.0.0.0", \
     "--port", "8000"]