#!/bin/bash
# Runs every test. Unit tests always; end-to-end tests too when Trackerr is running (./start.sh).
set -e
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
[ -z "$PYTHON" ] && [ -x .venv/bin/python ] && PY=.venv/bin/python
[ -x "$PY" ] && PY="$(cd "$(dirname "$PY")" && pwd)/$(basename "$PY")"
export MODEL_CACHE=${MODEL_CACHE:-$HOME/.cache/fastembed}
if ! "$PY" -c "import pytest, fastapi, fastembed, sqlalchemy" 2>/dev/null; then
  echo "The tests need a few packages. Run this once, then try again:"
  echo "  python3.12 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt -r context_builder/requirements.txt pytest"
  exit 1
fi
echo "== Backend settings";     (cd backend && $PY -m pytest -q tests)
echo "== Mac helper";           $PY -m pytest -q desktop/tests
echo "== Personal model files";  $PY -m pytest -q ml/tests
echo "== Context builder";      (cd context_builder && $PY -m pytest -q tests)
if curl -fs http://localhost:8000/health >/dev/null 2>&1; then
  echo "== End to end (Trackerr is running)"
  (cd tests && $PY smoke_test.py && $PY learning_test.py && $PY activity_test.py && $PY day_test.py && $PY session_time_test.py && $PY privacy_test.py)
else
  echo "== End to end skipped: start Trackerr with ./start.sh to run them"
fi
echo "All tests passed."
