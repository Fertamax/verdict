#!/usr/bin/env bash
# Start the Verdict web app (Python stdlib only, no install step).
# Usage: ./web/run.sh            -> http://127.0.0.1:8765
#        PORT=9000 ./web/run.sh  -> custom port
set -euo pipefail
cd "$(dirname "$0")/.."
exec python3 web/server.py
