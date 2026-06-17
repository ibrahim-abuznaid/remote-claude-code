#!/usr/bin/env bash
# Launch the Pocket Claude backend on 127.0.0.1:7682 (Funnel maps :8443 -> here).
set -euo pipefail
cd "$(dirname "$0")"
exec ./.venv/bin/python -m uvicorn server.app:app --host 127.0.0.1 --port 7682 "$@"
