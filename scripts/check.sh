#!/usr/bin/env bash

set -euo pipefail

uv sync --locked --dev

uv run --locked ruff check .

uv run --locked ruff format --check .

uv run --locked mypy

uv run --locked pytest \
  --cov=enterprise_agentic_ai_platform \
  --cov-report=term-missing \
  --cov-fail-under=80

uv run --locked pytest tests/unit/ingestion tests/integration \
  --cov=enterprise_agentic_ai_platform.ingestion \
  --cov-report=term-missing \
  --cov-fail-under=85

echo "All quality checks passed."