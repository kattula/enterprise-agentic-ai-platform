#!/usr/bin/env bash
set -euo pipefail
exec "$(dirname "$0")/run.sh" 5 1 30s
