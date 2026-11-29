#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

if [[ ! -f data/hdb/sym ]]; then
    printf '%s\n' "Export a day before starting the HDB." >&2
    exit 1
fi

exec q data/hdb -p 5012