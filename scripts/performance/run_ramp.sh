#!/usr/bin/env bash
set -euo pipefail
exec "$(dirname "$0")/run.sh" 25 5 90s
