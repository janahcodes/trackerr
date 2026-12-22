#!/bin/bash
# Runs every test. Unit tests always; end-to-end tests too when Trackerr is running (./start.sh).
set -e
cd "$(dirname "$0")"
PY=${PYTHON:-python3}; [ -x "$PY" ] && PY="$(cd "$(dirname "$PY")" && pwd)/$(basename "$PY")"
export MODEL_CACHE=${MODEL_CACHE:-$HOME/.cache/fastembed}
echo "== Backend settings";     (cd backend && $PY -m pytest -q tests)
echo "== Mac helper";           $PY -m pytest -q desktop/tests
echo "== Context builder";      (cd context_builder && $PY -m pytest -q tests)
if curl -fs http://localhost:8000/health >/dev/null 2>&1; then
  echo "== End to end (Trackerr is running)"
  (cd tests && $PY smoke_test.py && $PY learning_test.py && $PY activity_test.py && $PY day_test.py && $PY privacy_test.py)
else
  echo "== End to end skipped: start Trackerr with ./start.sh to run them"
fi
echo "All tests passed."
