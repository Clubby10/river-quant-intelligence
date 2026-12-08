#!/usr/bin/env bash
set -euo pipefail

project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_root"

model="${1:-data/models/calibrated_5s_v1.joblib}"
exec .venv/bin/python -u -m ml.live "$model"