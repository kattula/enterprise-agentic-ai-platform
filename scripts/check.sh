#!/usr/bin/env bash

set -euo pipefail

uv sync --locked

uv run --locked ruff check .

uv run --locked ruff format --check .

uv run --locked mypy

uv run --locked pytest \
  --cov=enterprise_agentic_ai_platform \
  --cov-report=term-missing \
  --cov-fail-under=80

echo "All quality checks passed."