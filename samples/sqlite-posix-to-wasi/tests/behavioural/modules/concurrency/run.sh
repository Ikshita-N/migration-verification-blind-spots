#!/bin/bash
# Separate processes on one database (lib/cases_concurrency.py).
set -uo pipefail
exec python3 "$SRB_SUITE_DIR/lib/run-concurrency.py"
