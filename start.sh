#!/usr/bin/env bash
# Start the complete River Quant dashboard and its backend services.
set -eo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

if ! command -v node >/dev/null && [[ -s "$HOME/.nvm/nvm.sh" ]]; then
    source "$HOME/.nvm/nvm.sh"
fi
export PATH="$HOME/.kx/bin:$PATH"
exec bash scripts/start_pipeline.sh --dashboard "$@"
