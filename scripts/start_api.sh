#!/usr/bin/env bash
# Start the River Quant FastAPI server with Uvicorn.
set -euo pipefail

project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_root"

if [[ ! -x .venv/bin/python ]]; then
    echo "Missing virtual-environment Python: $project_root/.venv/bin/python" >&2
    exit 1
fi

exec .venv/bin/python -m uvicorn api.main:app "$@"
