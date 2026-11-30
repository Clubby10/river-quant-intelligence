#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

PYTHON="$PROJECT_ROOT/.venv/bin/python"

if [[ ! -x "$PYTHON" ]]; then
    echo "Missing virtual-environment Python: $PYTHON" >&2
    exit 1
fi

exec "$PYTHON" -u "$PROJECT_ROOT/scripts/start_pipeline.py" "$@"