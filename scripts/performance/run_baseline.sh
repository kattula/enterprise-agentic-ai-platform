#!/usr/bin/env bash
set -euo pipefail
exec "$(dirname "$0")/run.sh" 10 2 60s
